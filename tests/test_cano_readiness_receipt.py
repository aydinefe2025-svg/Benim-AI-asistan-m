import hashlib
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core.agent_colony import AgentColony
from core.cano_readiness_receipt import (export_readiness_receipt,
    read_readiness_receipt, render_readiness_audit)

class Widgets:
    def __init__(self):
        self.session_state={}
        self.clicked=False
        self.downloads=[]
        self.labels=[]
        self.errors=[]
    def caption(self,x): pass
    def button(self,label,*,key):
        self.labels.append(label)
        return self.clicked
    def download_button(self,label,**kwargs): self.downloads.append(kwargs)
    def error(self,x): self.errors.append(x)

class ReadinessTest(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.colony=AgentColony(self.root/"test.sqlite3")
        self.agent=self.colony.create_founder("Fixture","nothing private")
        self.colony.feedback(self.agent,"queued","not yet included","fake-queued")
        self.colony.feedback(self.agent,"first","fake lesson 1","first evidence",accepted=True)
        self.colony.feedback(self.agent,"duplicate","fake lesson 2","first evidence",accepted=True)

    def export(self):
        return export_readiness_receipt(self.colony,self.agent)

    def test_only_distinct_approved_evidence_counts_without_model(self):
        original=Path(self.colony.path).read_bytes()
        with patch.object(socket,"socket",side_effect=AssertionError("network")), patch.object(
                self.colony,"run",side_effect=AssertionError("model called")):
            payload=self.export()
        body=read_readiness_receipt(payload)
        self.assertEqual((body["accepted_lessons"],body["distinct_evidence"],body["retrieval_ready"]),(2,1,False))
        self.assertEqual(body["provider_calls"],0)
        self.assertNotIn(self.agent.encode(),payload)
        self.assertNotIn(b"fake lesson",payload)
        self.assertEqual(Path(self.colony.path).read_bytes(),original)

    def test_malformed_stored_evidence_never_certifies_readiness(self):
        added=self.colony.feedback(self.agent,"second","valid fixture lesson","second evidence",accepted=True)
        self.assertTrue(read_readiness_receipt(self.export())["retrieval_ready"])
        for lesson,evidence in (("valid fixture lesson",b"second evidence"),
                                ("   ","second evidence"),
                                (b"invalid lesson","second evidence"),
                                ("valid fixture lesson","   ")):
            with self.subTest(lesson=lesson,evidence=evidence):
                with self.colony._db() as db:
                    db.execute("UPDATE colony_feedback SET lesson=?,evidence=? WHERE id=?",
                               (lesson,evidence,added))
                before=Path(self.colony.path).read_bytes()
                with self.assertRaises(ValueError):
                    self.export()
                self.assertEqual(Path(self.colony.path).read_bytes(),before)
        with self.colony._db() as db:
            db.execute("UPDATE colony_feedback SET lesson=?,evidence=? WHERE id=?",
                       ("valid fixture lesson","second evidence",added))
        self.assertTrue(read_readiness_receipt(self.export())["retrieval_ready"])

    def test_withdrawal_and_new_evidence_change_the_result(self):
        added=self.colony.feedback(self.agent,"second","fake lesson 3","second evidence",accepted=True)
        self.assertTrue(read_readiness_receipt(self.export())["retrieval_ready"])
        self.colony.withdraw_feedback(self.agent,added,approved=True)
        self.assertFalse(read_readiness_receipt(self.export())["retrieval_ready"])

    def test_tamper_and_structurally_false_ready_rejected(self):
        env=json.loads(self.export())
        env["receipt"]["retrieval_ready"]=True
        with self.assertRaises(ValueError):read_readiness_receipt(json.dumps(env).encode())
        env["sha256"]=hashlib.sha256(json.dumps(env["receipt"],sort_keys=True,separators=(",",":")).encode()).hexdigest()
        with self.assertRaises(ValueError):read_readiness_receipt(json.dumps(env).encode())

    def test_owner_only_download_and_cached_view_isolation(self):
        ui=Widgets()
        render_readiness_audit(ui,self.colony,self.agent,owner_key=None)
        self.assertFalse(ui.labels)
        ui.clicked=True
        render_readiness_audit(ui,self.colony,self.agent,owner_key="fixture-owner")
        self.assertEqual(len(ui.downloads),1)
        self.assertEqual(read_readiness_receipt(ui.downloads[0]["data"])["distinct_evidence"],1)
        ui.clicked=False
        ui.downloads.clear()
        render_readiness_audit(ui,self.colony,self.agent,owner_key="other-fixture-owner")
        self.assertFalse(ui.downloads)

    def test_streamlit_download_and_signout(self):
        from importlib.util import find_spec
        if not find_spec("streamlit"):
            self.skipTest("Streamlit not installed")
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_readiness_receipt import render_readiness_audit
c=AgentColony({self.colony.path!r})
def no_model(*a, **kw):
    raise AssertionError("provider called")
c.run=no_model
render_readiness_audit(st,c,{self.agent!r},owner_key="fixture" if st.session_state.get("signed_in",True) else None)
""").run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.button),1)
        self.assertFalse(app.get("download_button"))
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get("download_button")),1)
        self.assertIn("1/2",app.caption[0].value)
        app.session_state["signed_in"]=False
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.button)
        self.assertFalse(app.get("download_button"))

    def test_streamlit_inherited_withdrawal_invalidates_download(self):
        from importlib.util import find_spec
        if not find_spec("streamlit"):
            self.skipTest("Streamlit not installed")
        from streamlit.testing.v1 import AppTest
        child=self.colony.spawn(self.agent,"reviewer","fixture only",approved=True)
        added=self.colony.feedback(self.agent,"second","fixture lesson three","second evidence",accepted=True)
        app=AppTest.from_string(f"""
import streamlit as st
from core.agent_colony import AgentColony
from core.cano_readiness_receipt import render_readiness_audit
c=AgentColony({self.colony.path!r})
render_readiness_audit(st,c,{child!r},owner_key="fixture")
""").run()
        self.assertFalse(app.exception)
        with patch.object(AgentColony,"run",side_effect=AssertionError("model called")):
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.get("download_button"))
            self.assertTrue(any("2/2" in c.value for c in app.caption))
            self.colony.withdraw_feedback(self.agent,added,approved=True)
            before=Path(self.colony.path).read_bytes()
            app.run()
            self.assertFalse(app.exception)
            self.assertFalse(app.get("download_button"))
            self.assertTrue(any("güncel değil" in c.value for c in app.caption))
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.get("download_button"))
            self.assertTrue(any("1/2" in c.value for c in app.caption))
            self.assertEqual(Path(self.colony.path).read_bytes(),before)
