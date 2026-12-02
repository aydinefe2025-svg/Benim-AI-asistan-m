"""Authenticated owner-scoped development request queue for CANO web chat.

This module only persists a bounded request. It NEVER edits a repository,
runs shell commands, deploys or handles GitHub credentials.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from core.cano_solution_dispatch import SELF_DEVELOPMENT_GOAL, OWNER_REPAIR_REQUEST
from core.postgres_owner_proof import set_owner_context


MAX_ACTIVE_JOBS = 3
ALLOWED_PREFIXES = frozenset(("cano kod", "cano gelistir", "cano yazilim"))
_SELF_DEVELOPMENT_COOLDOWN = timedelta(minutes=30)
_CYCLE_SUFFIX = (
    ": Önceki tamamlanan düzeltmeyi tekrarlama; "
    "yeni doğrulanabilir hata ve bağımsız test seç."
)
_CYCLE_MATCH = re.compile(
    re.escape(SELF_DEVELOPMENT_GOAL) + r"\nDöngü ([1-9][0-9]*)" +
    re.escape(_CYCLE_SUFFIX) + r"(\nOnarım denemesi: 1)?"
)
_REPAIR_SUFFIX = "\nOnarım denemesi: 1"
_REPAIRABLE_REASONS = frozenset({"unsafe_candidate", "source_or_model_unavailable"})


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).replace("ı", "i")


def parse_code_request(message):
    """Opt-in code execution request; ordinary chat and research remain unchanged."""
    if not isinstance(message, str):
        return None
    head, sep, goal = message.strip().partition(":")
    if not sep or _normalize(head).strip() not in ALLOWED_PREFIXES:
        return None
    goal = goal.strip()
    if not 8 <= len(goal) <= 1200 or "\x00" in goal:
        raise ValueError("Development goal must be 8–1200 characters")
    if re.search(r"(?:gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{16,}|postgres(?:ql)?://|-----BEGIN [A-Z ]+PRIVATE KEY)", goal, re.I):
        raise ValueError("Do not submit credentials in CANO development requests")
    return goal


class CodeJobStore:
    """Restricted agent_task_app SELECT/INSERT via per-transaction owner RLS."""

    def __init__(self, database_url, owner_key, *, connect=None):
        if not isinstance(database_url, str) or not database_url.startswith(("postgresql://", "postgres://")):
            raise ValueError("AGENT_TASK_DATABASE_URL must be PostgreSQL")
        if not isinstance(owner_key, str) or not re.fullmatch(r"oidc_[0-9a-f]{64}", owner_key):
            raise PermissionError("Verified OIDC owner key required")
        self.database_url = database_url
        self.owner_key = owner_key
        self._connect = connect

    def _db(self):
        if self._connect is not None:
            return self._connect(self.database_url)
        import psycopg
        return psycopg.connect(self.database_url, connect_timeout=8)

    def _scope(self, cursor):
        set_owner_context(cursor, self.owner_key)

    def verify_schema(self):
        with self._db() as conn, conn.cursor() as cur:
            self._scope(cur)
            cur.execute(
                "SELECT id,owner_key,goal_hash,goal,status,pr_url,deploy_id,reason_code "
                "FROM public.cano_code_jobs LIMIT 0"
            )

    def enqueue(self, goal):
        if not isinstance(goal, str) or not 8 <= len(goal.strip()) <= 1200:
            raise ValueError("Invalid development goal")
        goal = goal.strip()
        if parse_code_request("CANO kod: " + goal) is None:
            raise ValueError("Invalid development request")
        submitted_cycle = _CYCLE_MATCH.fullmatch(goal)
        if submitted_cycle and submitted_cycle.group(2):
            raise ValueError("Use the explicit owner repair request")
        with self._db() as conn, conn.cursor() as cur:
            self._scope(cur)
            # Serialize an owner's submissions across web sessions and workers.
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
                        ("cano-code:" + self.owner_key,))
            if goal == OWNER_REPAIR_REQUEST:
                cur.execute(
                    "SELECT id::text,status,goal,created_at,finished_at,reason_code,"
                    "attempts,branch_name,pr_url,ci_run_url,deploy_id "
                    "FROM public.cano_code_jobs WHERE owner_key=%s AND goal LIKE %s "
                    "ORDER BY created_at DESC,id DESC LIMIT 1",
                    (self.owner_key, SELF_DEVELOPMENT_GOAL + "%"),
                )
                latest = cur.fetchone()
                if not latest:
                    raise ValueError("No prior development cycle to repair")
                last_id, state, last_goal, created, finished, reason, attempts, branch, pr, ci, deploy = latest
                match = _CYCLE_MATCH.fullmatch(last_goal) if isinstance(last_goal, str) else None
                eligible = (
                    state == "blocked" and reason in _REPAIRABLE_REASONS
                    and type(attempts) is int and attempts == 1
                    and all(value is None for value in (branch, pr, ci, deploy))
                    and (last_goal == SELF_DEVELOPMENT_GOAL
                         or (match is not None and not match.group(2)))
                    and isinstance(created, datetime) and created.tzinfo is not None
                    and isinstance(finished, datetime) and finished.tzinfo is not None
                    and finished >= created
                    and datetime.now(timezone.utc) - finished >= _SELF_DEVELOPMENT_COOLDOWN
                )
                if not eligible:
                    return {"id": last_id, "status": state, "duplicate": True}
                base_goal = (SELF_DEVELOPMENT_GOAL + "\nDöngü 1" + _CYCLE_SUFFIX
                             if last_goal == SELF_DEVELOPMENT_GOAL else last_goal)
                goal = base_goal + _REPAIR_SUFFIX
                if len(goal) > 1200:
                    raise ValueError("Repair goal exceeds bound")
            elif goal == SELF_DEVELOPMENT_GOAL:
                # Preserve all prior immutable receipts. A completed cycle may
                # advance once; running/blocked/recent cycles never auto-retry.
                cur.execute(
                    "SELECT id::text,status,goal,created_at,finished_at "
                    "FROM public.cano_code_jobs "
                    "WHERE owner_key=%s AND goal LIKE %s "
                    "ORDER BY created_at DESC,id DESC LIMIT 1",
                    (self.owner_key, SELF_DEVELOPMENT_GOAL + "%"),
                )
                latest = cur.fetchone()
                if latest:
                    last_id, last_status, last_goal, created_at, finished_at = latest
                    blocked_by_status = last_status != "deployed"
                    recent = (not isinstance(created_at, datetime)
                              or not isinstance(finished_at, datetime)
                              or created_at.tzinfo is None
                              or finished_at.tzinfo is None
                              or finished_at < created_at
                              or datetime.now(timezone.utc) - finished_at
                              < _SELF_DEVELOPMENT_COOLDOWN)
                    if blocked_by_status or recent:
                        return {"id": last_id, "status": last_status,
                                "duplicate": True}
                    if last_goal == SELF_DEVELOPMENT_GOAL:
                        cycle = 2
                    else:
                        match = _CYCLE_MATCH.fullmatch(last_goal)
                        if not match:
                            return {"id": last_id, "status": last_status,
                                    "duplicate": True}
                        cycle = int(match.group(1)) + 1
                    goal = (SELF_DEVELOPMENT_GOAL + "\nDöngü " + str(cycle)
                            + _CYCLE_SUFFIX)
                    if len(goal) > 1200:
                        raise ValueError("Self-development goal exceeds bound")
            digest = hashlib.sha256(_normalize(goal).encode("utf-8")).hexdigest()
            cur.execute(
                "SELECT id::text,status FROM public.cano_code_jobs "
                "WHERE owner_key=%s AND goal_hash=%s",
                (self.owner_key, digest),
            )
            prior = cur.fetchone()
            if prior:
                return {"id": prior[0], "status": prior[1], "duplicate": True}
            cur.execute(
                "SELECT COUNT(*) FROM public.cano_code_jobs WHERE owner_key=%s "
                "AND status IN ('queued','running','pr_open','ci_verified')",
                (self.owner_key,),
            )
            if cur.fetchone()[0] >= MAX_ACTIVE_JOBS:
                raise RuntimeError("CANO development queue is at its active-job limit")
            cur.execute(
                "INSERT INTO public.cano_code_jobs(owner_key,goal_hash,goal) "
                "VALUES(%s,%s,%s) ON CONFLICT (owner_key,goal_hash) DO NOTHING "
                "RETURNING id::text,status",
                (self.owner_key, digest, goal),
            )
            result = cur.fetchone()
            created = result is not None
            if not created:
                cur.execute(
                    "SELECT id::text,status FROM public.cano_code_jobs "
                    "WHERE owner_key=%s AND goal_hash=%s",
                    (self.owner_key, digest),
                )
                result = cur.fetchone()
            if not result:
                raise RuntimeError("No committed CANO development queue receipt")
        return {"id": result[0], "status": result[1], "duplicate": not created}

    def recent(self, limit=8):
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("Invalid queue listing limit")
        with self._db() as conn, conn.cursor() as cur:
            self._scope(cur)
            cur.execute(
                "SELECT id::text,status,left(goal,100),COALESCE(pr_url,''),"
                "COALESCE(deploy_id,''),COALESCE(reason_code,''),"
                "COALESCE(ci_run_url,'') "
                "FROM public.cano_code_jobs WHERE owner_key=%s "
                "ORDER BY created_at DESC,id DESC LIMIT %s",
                (self.owner_key, limit),
            )
            result = cur.fetchall()
        return [
            {"id": row[0], "status": row[1], "goal": row[2], "pr_url": row[3],
             "deploy_id": row[4], "reason_code": row[5], "ci_run_url": row[6]}
            for row in result
        ]
