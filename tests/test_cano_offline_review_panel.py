from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core.agent_colony import AgentColony
from core.cano_offline_review_panel import render_offline_review

class Panel:
    def __init__(self):
        self.session_state={}
        self.clicked=False
        self.labels=[]
        self.successes=[]
        self.errors=[]
    def caption(self,x): pass
    def button(self,label,*,key):
        self.labels.append(label)
        return self.clicked
    def success(self,x): self.successes.append(x)
    def error(self,x): self.errors.append(x)

class ReviewPanelTest(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/"local.fixture.sqlite"
        self.colony=AgentColony(self.path)
        self.a=self.colony.create_founder("A","synthetic")
        self.colony.feedback(self.a,"pending","test lesson","some evidence")
        self.colony.feedback(self.a,"approved","accepted lesson","some evidence",accepted=True)
        self.st=Panel()

    def test_explicit_click_fully_offline_and_does_not_modify_source(self):
        before=self.path.read_bytes()
        render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.assertFalse(list(self.path.parent.glob("*.offline-review.sqlite3")))
        self.st.clicked=True
        with patch.object(socket,"socket",side_effect=AssertionError("network")), patch.object(
                self.colony,"run",side_effect=AssertionError("provider")):
            render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(len(self.st.successes),1)
        self.assertIn("1 bekleyen",self.st.successes[0])
        self.assertIn("1 kabul",self.st.successes[0])
        self.assertNotIn("test lesson",self.st.successes[0])
        self.assertIn("0 model",self.st.successes[0])
        with self.colony._db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM colony_feedback").fetchone()[0],2)

    def test_results_not_carried_to_other_owner_or_no_owner(self):
        self.st.clicked=True
        render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.st.clicked=False
        self.st.successes.clear()
        render_offline_review(self.st,self.colony,self.a,owner_key="scope2")
        self.assertFalse(self.st.successes)
        self.st.labels.clear()
        render_offline_review(self.st,self.colony,self.a,owner_key=None)
        self.assertFalse(self.st.labels)

    def test_retry_completes_pending_job_without_repeating_first_page(self):
        self.st.clicked=True
        with patch.object(self.colony,"list_accepted_feedback",side_effect=RuntimeError("temporary")):
            render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.assertEqual(len(self.st.errors),1)
        with patch.object(self.colony,"list_pending_feedback",side_effect=AssertionError("already stored")):
            render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.assertEqual(len(self.st.successes),1)

    def test_reports_overflow_without_claiming_sample_is_entire_queue(self):
        with self.colony._db() as db:
            db.executemany(
                "INSERT INTO colony_feedback(agent_id,task,lesson,evidence,accepted,created_at) VALUES(?,?,?,?,?,?)",
                [(self.a,"task",f"extra {i}",f"fixture:{i}",state,"2026-12-03")
                 for state, count in ((0,50),(1,49)) for i in range(count)])
        before=self.path.read_bytes()
        self.st.clicked=True
        with patch.object(socket,"socket",side_effect=AssertionError("network")), patch.object(
                self.colony,"run",side_effect=AssertionError("provider")):
            render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(len(self.st.successes),1)
        self.assertIn("50+ bekleyen, 50 kabul",self.st.successes[0])
        self.assertIn("0 model",self.st.successes[0])
        self.assertNotIn("fixture:",self.st.successes[0])

    def test_interrupted_job_resumes_after_session_loss_only_for_same_owner(self):
        import sqlite3
        from contextlib import closing
        self.st.clicked=True
        source_before=self.path.read_bytes()
        with patch.object(self.colony,"list_accepted_feedback",side_effect=RuntimeError("temporary")):
            render_offline_review(self.st,self.colony,self.a,owner_key="scope1")
        self.assertEqual(len(self.st.errors),1)
        journal=self.path.with_name(self.path.name+".offline-review.sqlite3")
        def counts():
            with closing(sqlite3.connect(journal)) as db:
                return tuple(db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
                             for table in ("offline_jobs","offline_steps"))
        self.assertEqual(counts(),(1,1))
        other=Panel()
        other.clicked=True
        render_offline_review(other,self.colony,self.a,owner_key="scope2")
        self.assertEqual(len(other.successes),1)
        self.assertEqual(counts(),(2,3))
        fresh=Panel()
        render_offline_review(fresh,self.colony,self.a,owner_key="scope1")
        self.assertFalse(fresh.successes)
        fresh.clicked=True
        with patch.object(self.colony,"list_pending_feedback",side_effect=AssertionError("completed step repeated")):
            render_offline_review(fresh,self.colony,self.a,owner_key="scope1")
        self.assertEqual(len(fresh.successes),1)
        self.assertEqual(counts(),(2,4))
        render_offline_review(fresh,self.colony,self.a,owner_key="scope1")
        self.assertEqual(counts(),(3,6))
        self.assertEqual(self.path.read_bytes(),source_before)
