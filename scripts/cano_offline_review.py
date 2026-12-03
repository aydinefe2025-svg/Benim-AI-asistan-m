"""Opt-in, provider-free review audit of an authorized local CANO SQLite copy."""
import argparse
from contextlib import contextmanager, closing
import json
from pathlib import Path
import sqlite3

from core.agent_colony import AgentColony
from core.cano_offline_motor import OfflineMotor

class ReviewOnlyColony(AgentColony):
    def __init__(self,path):
        source=Path(path).resolve(strict=True)
        if not source.is_file():
            raise ValueError("An existing database copy is required.")
        self.path=str(source)
        self.uri=source.as_uri()+"?mode=ro"

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.uri,uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.row_factory=sqlite3.Row
            yield db

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("source-db","journal","scope","job"):
        p.add_argument("--"+name,required=True)
    p.add_argument("--agent",required=True,action="append",help="Explicitly authorized agent; repeat up to 16 times.")
    p.add_argument("--max-steps",type=int,choices=range(1,33))
    a=p.parse_args()
    try:
        if not 1<=len(a.agent)<=16 or len(set(a.agent))!=len(a.agent):
            raise ValueError("Select distinct agents within the plan limit.")
        source=ReviewOnlyColony(a.source_db)
        for agent in a.agent:
            source.get(agent)
        work=OfflineMotor(source,a.journal,scope=a.scope,approved_agents=a.agent)
        plan=[{"action":status,"agent_id":agent} for agent in a.agent for status in ("pending","accepted")]
        receipt=work.run(a.job,plan,max_steps=a.max_steps if a.max_steps is not None else len(plan))
    except (OSError,ValueError,KeyError,sqlite3.Error):
        p.exit(2,"CANO audit stopped: verify the explicit local source, scope, agent, job and separate journal.\n")
    print(json.dumps(receipt,ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
