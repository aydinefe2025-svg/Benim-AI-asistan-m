"""Provider-free, resumable owner-scoped reads of the CANO lesson review queue.

Trusted server code binds the database, account scope and permitted agent IDs.
A job payload supplies only a fixed action, a previously authorized agent ID and pagination.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

ACTIONS={"pending":"list_pending_feedback","accepted":"list_accepted_feedback"}
ID=re.compile(r"[a-zA-Z0-9_.:-]{1,128}")

def _fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()

class OfflineMotor:
    def __init__(self,colony,journal,*,scope,approved_agents):
        if type(scope) is not str or not 1 <= len(scope) <= 128 or not scope.strip():
            raise ValueError("trusted scope required")
        if not isinstance(approved_agents,(tuple,list,set,frozenset)) or not approved_agents or any(
            type(a) is not str or not ID.fullmatch(a) for a in approved_agents):
            raise ValueError("trusted approved agent IDs required")
        if not colony.path or colony.path==":memory:":
            raise ValueError("persistent trusted source required")
        self._colony=colony
        self._agents=frozenset(approved_agents)
        self._journal=Path(journal).resolve()
        source=Path(colony.path).resolve(strict=True)
        if self._journal==source or self._journal.exists() and os.path.samefile(self._journal,source):
            raise ValueError("journal must be separate from source database")
        self._scope_id=_fingerprint([scope,str(source)])
        with closing(sqlite3.connect(self._journal,timeout=8)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS offline_jobs (
                    job TEXT PRIMARY KEY, scope TEXT NOT NULL, plan TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS offline_steps (
                    job TEXT NOT NULL, pos INTEGER NOT NULL, value TEXT NOT NULL,
                    PRIMARY KEY(job,pos), FOREIGN KEY(job) REFERENCES offline_jobs(job)
                );
            """)

    def _plan(self,plan):
        if type(plan) is not list or not 1 <= len(plan) <= 32:
            raise ValueError("invalid plan length")
        normalized=[]
        for s in plan:
            if type(s) is not dict or not {"agent_id","action"} <= s.keys() or s.keys()-{"agent_id","action","limit","offset"}:
                raise ValueError("unexpected step fields")
            a,who=s["action"],s["agent_id"]
            if type(a) is not str or a not in ACTIONS:
                raise ValueError("unknown action")
            if type(who) is not str or who not in self._agents:
                raise PermissionError("agent not authorized for this worker")
            limit,offset=s.get("limit",50),s.get("offset",0)
            if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 1_000_000:
                raise ValueError("invalid pagination")
            normalized.append((a,who,limit,offset))
        return normalized

    def run(self,job,plan,*,max_steps=32):
        if type(job) is not str or not ID.fullmatch(job):
            raise ValueError("invalid job ID")
        if type(max_steps) is not int or not 1 <= max_steps <= 32:
            raise ValueError("invalid step budget")
        steps=self._plan(plan)
        digest=_fingerprint(["v1",steps])
        executed=0
        with closing(sqlite3.connect(self._journal,timeout=8)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE")
                k=db.execute("SELECT scope,plan FROM offline_jobs WHERE job=?",(job,)).fetchone()
                if k is None:
                    db.execute("INSERT INTO offline_jobs VALUES(?,?,?)",(job,self._scope_id,digest))
                elif k[0]!=self._scope_id:
                    raise PermissionError("job belongs to another scope")
                elif k[1]!=digest:
                    raise ValueError("job ID already bound to another plan")
            for pos,(action,agent,limit,offset) in enumerate(steps):
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("SELECT 1 FROM offline_steps WHERE job=? AND pos=?",(job,pos)).fetchone():
                        continue
                    if executed>=max_steps:
                        break
                    rows=getattr(self._colony,ACTIONS[action])(agent,limit=limit,offset=offset)
                    if any(r["agent_id"]!=agent for r in rows):
                        raise RuntimeError("source violated authorized agent filter")
                    value={"action":action,"agent_id":agent,"ids":[r["id"] for r in rows],"site":"local"}
                    db.execute("INSERT INTO offline_steps VALUES(?,?,?)",(job,pos,json.dumps(value)))
                    executed+=1
            rows=db.execute("SELECT value FROM offline_steps WHERE job=? ORDER BY pos",(job,)).fetchall()
        return {"status":"complete" if len(rows)==len(steps) else "paused",
                "executed":executed,"results":[json.loads(row[0]) for row in rows],"provider_calls":0}
