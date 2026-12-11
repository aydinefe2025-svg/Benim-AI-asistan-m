import tempfile
import unittest
from pathlib import Path
from core.agent_colony import AgentColony

class FeedbackWithdrawalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.colony = AgentColony(Path(folder.name) / "colony.sqlite")
        self.parent = self.colony.create_founder("research", "Research carefully.")
        self.child = self.colony.spawn(self.parent,"specialist","Verify evidence.",approved=True)
        self.item = self.colony.feedback(self.parent,"spectral calibration","Use original calibration evidence","fixture:1",accepted=True)
        self.other = self.colony.feedback(self.child,"spectral calibration","Check sensor records","fixture:2",accepted=True)

    def test_withdraw_preserves_record_and_removes_inherited_memory(self):
        self.assertIn("Use original calibration evidence",repr(self.colony.lessons(self.child,task="spectral calibration")))
        with self.colony._db() as db:
            original=dict(db.execute("SELECT * FROM colony_feedback WHERE id=?",(self.item,)).fetchone())
        self.assertEqual([r["id"] for r in self.colony.list_accepted_feedback(self.parent)],[self.item])
        self.assertEqual(self.colony.withdraw_feedback(self.parent,self.item,approved=True)["status"],"returned_to_review")
        reopened=AgentColony(self.colony.path)
        self.assertEqual(reopened.list_accepted_feedback(self.parent),[])
        self.assertNotIn("Use original calibration evidence",repr(reopened.lessons(self.child,task="spectral calibration")))
        self.assertIn("Check sensor records",repr(reopened.lessons(self.child,task="spectral calibration")))
        with reopened._db() as db:
            saved=dict(db.execute("SELECT * FROM colony_feedback WHERE id=?",(self.item,)).fetchone())
        self.assertEqual(saved,{**original,"accepted":0})
        self.assertEqual(reopened.withdraw_feedback(self.parent,self.item,approved=True)["status"],"already_pending")
        reopened.approve_feedback(self.item,approved=True)
        self.assertEqual(len(reopened.list_accepted_feedback(self.parent)),1)

    def test_withdraw_rejects_wrong_agent_and_missing_confirmation(self):
        for approval in (False,1,"true"):
            with self.assertRaises(PermissionError):
                self.colony.withdraw_feedback(self.parent,self.item,approved=approval)
        with self.assertRaises(KeyError):
            self.colony.withdraw_feedback(self.child,self.item,approved=True)
        self.assertEqual(len(self.colony.list_accepted_feedback(self.parent)),1)
        self.assertEqual(len(self.colony.list_accepted_feedback(self.child)),1)

    def test_review_queue_survives_reopen_and_approval_is_agent_scoped(self):
        self.colony.withdraw_feedback(self.parent,self.item,approved=True)
        pending=self.colony.feedback(self.parent,"new topic","Check original records","fixture:3",accepted=False)
        child_pending=self.colony.feedback(self.child,"new topic","Check sensor records","fixture:4",accepted=False)
        reopened=AgentColony(self.colony.path)
        self.assertTrue(callable(getattr(reopened,"list_pending_feedback",None)), "Durable pending review queue missing")
        self.assertEqual([r["id"] for r in reopened.list_pending_feedback(self.parent,limit=1)],[pending])
        self.assertEqual([r["id"] for r in reopened.list_pending_feedback(self.parent,limit=1,offset=1)],[self.item])
        self.assertEqual([r["id"] for r in reopened.list_pending_feedback(self.child)],[child_pending])
        with self.assertRaises(KeyError):
            reopened.approve_feedback(child_pending,approved=True,agent_id=self.parent)
        self.assertEqual(reopened.list_pending_feedback(self.parent)[0]["evidence"],"fixture:3")
        reopened.approve_feedback(self.item,approved=True,agent_id=self.parent)
        self.assertEqual([r["id"] for r in reopened.list_pending_feedback(self.parent)],[pending])
        self.assertEqual([r["id"] for r in reopened.list_pending_feedback(self.child)],[child_pending])
        self.assertIn("Use original calibration evidence",repr(reopened.lessons(self.child,task="spectral calibration")))

if __name__=="__main__":unittest.main()
