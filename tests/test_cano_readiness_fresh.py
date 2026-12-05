import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from core.cano_readiness_receipt import render_readiness_audit, read_readiness_receipt

class SQLiteLearningFixture:
    """Real persisted evidence, minimal substitute for the AgentColony reader."""
    def __init__(self,path):
        self.path=path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE feedback(id INTEGER PRIMARY KEY, evidence TEXT, accepted INTEGER)')
            db.executemany('INSERT INTO feedback VALUES (?,?,?)',[(1,'a',1),(2,'b',1)])
        self.calls=0
    def evaluate_learning(self,selected,*,min_evidence):
        self.calls+=1
        with closing(sqlite3.connect(self.path)) as db:
            rows=db.execute('SELECT evidence FROM feedback WHERE accepted=1').fetchall()
        evidence=len({r[0].strip() for r in rows if r[0].strip()})
        return dict(agent_id=selected,accepted_lessons=len(rows),inherited_lessons=0,distinct_evidence=evidence,retrieval_ready=evidence>=min_evidence,model_weights_updated=False)
    def withdraw(self):
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('UPDATE feedback SET accepted=0 WHERE id=2')

class Widgets:
    def __init__(self):
        self.session_state={};self.clicked=False;self.downloads=[];self.errors=[];self.captions=[]
    def caption(self,text):self.captions.append(text)
    def error(self,text):self.errors.append(text)
    def button(self,*a,**kw):return self.clicked
    def download_button(self,*a,**kw):self.downloads.append(kw)

class FreshnessTest(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.source=SQLiteLearningFixture(Path(d.name)/'fixture.sqlite')
        self.ui=Widgets()
    def render(self,owner='owner'):
        render_readiness_audit(self.ui,self.source,'agent',owner_key=owner)
    def measured(self):
        self.ui.clicked=True;self.render();self.ui.clicked=False
        self.assertTrue(read_readiness_receipt(self.ui.downloads[-1]['data'])['retrieval_ready'])
        self.ui.downloads.clear()
    def test_withdrawal_invalidates_old_receipt_on_next_render(self):
        self.measured();self.source.withdraw();before=self.source.path.read_bytes()
        self.render()
        self.assertFalse(self.ui.downloads)
        self.assertFalse(self.ui.session_state)
        self.ui.clicked=True;self.render()
        self.assertFalse(read_readiness_receipt(self.ui.downloads[-1]['data'])['retrieval_ready'])
        self.assertEqual(self.source.path.read_bytes(),before)
    def test_failed_recheck_hides_previous_receipt(self):
        self.measured()
        with patch.object(self.source,'evaluate_learning',side_effect=sqlite3.OperationalError('fixture unavailable')):
            self.render()
        self.assertFalse(self.ui.downloads)
        self.assertFalse(self.ui.session_state)
        self.assertTrue(self.ui.errors)
    def test_unchanged_result_and_explicit_scope(self):
        self.render();self.render(owner=None);self.assertEqual(self.source.calls,0)
        self.measured();self.assertEqual(self.source.calls,1)
        self.render(owner='other');self.assertEqual(self.source.calls,1)
        self.render();self.assertEqual(len(self.ui.downloads),1)
        self.assertEqual(self.source.calls,2)

if __name__=='__main__':unittest.main()
