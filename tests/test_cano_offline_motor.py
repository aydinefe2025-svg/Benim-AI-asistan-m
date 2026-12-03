import socket
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.agent_colony import AgentColony
from core.cano_offline_motor import OfflineMotor

def seed(root):
    app=AgentColony(root/"colony.sqlite")
    owner=app.create_founder("Founder","fixture")
    # Direct fixture seed keeps this test focused on existing exact queue readers.
    with app._db() as db:
        db.execute("INSERT INTO colony_agents VALUES (?,?,?,?,?,?,?)",
                   ("blocked-agent",owner,1,"Other","fixture","active","2026-12-03"))
    app.feedback(owner,"queued","fixture pending","evidence fixture 1")
    app.feedback(owner,"accepted","fixture accepted","evidence fixture 2",accepted=True)
    return app, owner

def tasks(agent):
    return [{"action":"pending","agent_id":agent},{"action":"accepted","agent_id":agent}]

class OfflineMotorTest(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.app,self.agent=seed(self.root)
        self.store=self.root/"journal.sqlite"

    def motor(self, scope="Owner A", agents=None):
        return OfflineMotor(self.app,self.store,scope=scope,approved_agents=[self.agent] if agents is None else agents)

    def test_offline_resume_preserves_prior_result(self):
        with patch.object(socket,"socket",side_effect=AssertionError("network use")),              patch.object(self.app,"run",side_effect=AssertionError("model use")):
            x=self.motor().run("case",tasks(self.agent),max_steps=1)
            self.assertEqual((x["status"],x["executed"]),("paused",1))
            pending=self.app.list_pending_feedback(self.agent)
            self.assertEqual(x["results"][0]["ids"],[r["id"] for r in pending])
            with patch.object(self.app,"list_pending_feedback",side_effect=AssertionError("repeated prior step")):
                y=self.motor().run("case",tasks(self.agent))
                z=self.motor().run("case",tasks(self.agent))
            self.assertEqual((y["status"],y["executed"],z["executed"]),("complete",1,0))
            self.assertEqual(y["results"],z["results"])
            self.assertEqual([r["action"] for r in y["results"]],["pending","accepted"])
            self.assertEqual(y["results"][1]["ids"],[r["id"] for r in self.app.list_accepted_feedback(self.agent)])

    def test_deny_cross_scope_and_changed_plan(self):
        self.motor().run("case",tasks(self.agent),max_steps=1)
        with self.assertRaises(PermissionError): self.motor("Owner B").run("case",tasks(self.agent))
        with self.assertRaises(ValueError): self.motor().run("case",list(reversed(tasks(self.agent))))
        with self.assertRaises(PermissionError): self.motor().run("case2",tasks("blocked-agent"))

    def test_unknown_and_extra_fields_never_execute(self):
        with patch.object(self.app,"list_pending_feedback",side_effect=AssertionError("called")):
            for task in ({"action":"shell","agent_id":self.agent},
                         {"action":"pending","agent_id":self.agent,"command":"x"}):
                with self.assertRaises(ValueError): self.motor().run("invalid",[task])

    def test_failed_step_retries_without_erasing_checkpoint(self):
        with patch.object(self.app,"list_accepted_feedback",side_effect=RuntimeError("temporary")):
            with self.assertRaises(RuntimeError): self.motor().run("retry",tasks(self.agent))
        y=self.motor().run("retry",tasks(self.agent))
        self.assertEqual((y["status"],y["executed"],len(y["results"])),("complete",1,2))

    def test_memo_only_records_identifiers_and_denies_source_db_as_journal(self):
        r=self.motor().run("case",tasks(self.agent))
        self.assertNotIn("fixture",str(r))
        with self.assertRaises(ValueError): OfflineMotor(self.app,self.app.path,scope="Owner A",approved_agents=[self.agent])

    def test_invalid_saved_receipt_is_rejected_before_any_remaining_read(self):
        import json
        import sqlite3
        from contextlib import closing
        cases=(
            {"action":"pending","agent_id":"blocked-agent","ids":[1],"site":"local"},
            {"action":"accepted","agent_id":self.agent,"ids":[1],"site":"local"},
            {"action":"pending","agent_id":self.agent,"ids":[True],"site":"local"},
            {"action":"pending","agent_id":self.agent,"ids":[1,1],"site":"local"},
            {"action":"pending","agent_id":self.agent,"ids":[1],"site":"local","lesson":"private"},
        )
        for i,value in enumerate(cases):
            with self.subTest(i=i):
                job=f"bad-{i}"
                self.motor().run(job,tasks(self.agent),max_steps=1)
                with closing(sqlite3.connect(self.store)) as db, db:
                    db.execute("UPDATE offline_steps SET value=? WHERE job=? AND pos=0",
                               (json.dumps(value),job))
                with patch.object(self.app,"list_accepted_feedback",side_effect=AssertionError("remaining read")):
                    with self.assertRaises(ValueError):
                        self.motor().run(job,tasks(self.agent))
                with closing(sqlite3.connect(self.store)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM offline_steps WHERE job=?",(job,)).fetchone()[0],1)

    def test_noncontiguous_saved_steps_are_not_completed_receipts(self):
        import json
        import sqlite3
        from contextlib import closing
        job="gap"
        self.motor().run(job,tasks(self.agent),max_steps=1)
        with closing(sqlite3.connect(self.store)) as db, db:
            db.execute("UPDATE offline_steps SET pos=2 WHERE job=?",(job,))
        with patch.object(self.app,"list_pending_feedback",side_effect=AssertionError("unexpected read")):
            with self.assertRaises(ValueError):
                self.motor().run(job,tasks(self.agent))

if __name__ == "__main__": unittest.main()
