import copy
import importlib.util
import tempfile
import unittest
from pathlib import Path

from core.authorized_queue import AuthorizedQueue

class LocalHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"queue.sqlite3"
        self.ledger=Path(self.tmp.name)/"worker.sqlite3"
        self.queue=AuthorizedQueue(self.db,owner_key="owner-a")
        self.job=self.queue.enqueue("single","12 x 7?",approved=True)
        self.assertIsNotNone(importlib.util.find_spec("core.local_task_handoff"),
                             "Local handoff feature is not available")
        from core import local_task_handoff
        self.bridge=local_task_handoff

    def test_approved_one_call_and_replay_without_second_call(self):
        with self.assertRaises(PermissionError):
            self.bridge.claim_ticket(self.queue)
        self.assertEqual(self.queue.get(self.job["id"])["state"],"queued")
        private=self.bridge.claim_ticket(self.queue,approved=True)
        ticket=private["ticket"]
        self.assertNotIn("lease_token",ticket)
        self.assertNotIn("owner_key",ticket)
        calls=[]
        answer=lambda goal:calls.append(goal) or "12 x 7 = 84."
        with self.assertRaises(PermissionError):
            self.bridge.run_ticket(ticket,self.ledger,answer)
        result=self.bridge.run_ticket(ticket,self.ledger,answer,approved=True)
        self.assertEqual(self.bridge.run_ticket(ticket,self.ledger,answer,approved=True),result)
        self.assertEqual(calls,["12 x 7?"])
        with self.assertRaises(PermissionError):
            self.bridge.accept_result(self.queue,private,result)
        receipt=self.bridge.accept_result(self.queue,private,result,approved=True)
        self.assertEqual(receipt["status"],"review_pending")
        self.assertFalse(receipt["verified"])
        self.assertEqual(self.queue.get(self.job["id"])["draft"],"12 x 7 = 84.")
        self.assertEqual(self.queue.get(self.job["id"])["attempts"],1)
        self.assertEqual(self.bridge.accept_result(self.queue,private,result,approved=True),receipt)
        self.assertEqual(len(self.queue.events(self.job["id"])),3)

    def test_wrong_owner_and_tamper_rejected_before_commit(self):
        private=self.bridge.claim_ticket(self.queue,approved=True)
        result=self.bridge.run_ticket(private["ticket"],self.ledger,lambda _:"Valid draft.",approved=True)
        other=AuthorizedQueue(self.db,owner_key="owner-b")
        with self.assertRaises(PermissionError):
            self.bridge.accept_result(other,private,result,approved=True)
        broken=copy.deepcopy(result)
        broken["draft"]="Changed"
        with self.assertRaises(ValueError):
            self.bridge.accept_result(self.queue,private,broken,approved=True)
        broken=copy.deepcopy(private["ticket"])
        broken["goal"]="Different task"
        with self.assertRaises(ValueError):
            self.bridge.run_ticket(broken,self.ledger,lambda _:"Not called",approved=True)
        self.assertEqual(self.queue.get(self.job["id"])["state"],"running")

    def test_failed_call_is_not_replayed(self):
        private=self.bridge.claim_ticket(self.queue,approved=True)
        calls=[]
        def fail(goal):
            calls.append(goal)
            raise RuntimeError("provider failed")
        with self.assertRaises(RuntimeError):
            self.bridge.run_ticket(private["ticket"],self.ledger,fail,approved=True)
        with self.assertRaises(RuntimeError):
            self.bridge.run_ticket(private["ticket"],self.ledger,fail,approved=True)
        self.assertEqual(len(calls),1)

    def test_expired_server_lease_does_not_accept_draft(self):
        private=self.bridge.claim_ticket(self.queue,approved=True)
        result=self.bridge.run_ticket(private["ticket"],self.ledger,lambda _:"Valid draft.",approved=True)
        self.queue.recover_expired(now=private["ticket"]["expires_at"]+1)
        with self.assertRaises(PermissionError):
            self.bridge.accept_result(self.queue,private,result,approved=True)
        self.assertEqual(self.queue.get(self.job["id"])["state"],"blocked")

    def test_expiry_during_local_reservation_never_invokes_provider(self):
        from unittest.mock import patch
        import sqlite3
        from contextlib import closing
        private=self.bridge.claim_ticket(self.queue,approved=True)
        ticket=private["ticket"]
        expiry=ticket["expires_at"]
        calls=[]
        # Deterministic clock at entry and after the committed reservation,
        # representing time spent waiting for the SQLite write lock.
        with patch("core.local_task_handoff.time.time",side_effect=[expiry-1,expiry]):
            with self.assertRaises(PermissionError):
                self.bridge.run_ticket(ticket,self.ledger,lambda goal:calls.append(goal) or "Draft",approved=True)
        self.assertEqual(calls,[])
        with closing(sqlite3.connect(self.ledger)) as db:
            row=db.execute("SELECT result FROM handoff_attempts WHERE nonce=?",(ticket["nonce"],)).fetchone()
        self.assertEqual(row,(None,))
        # No replay even if the local clock later moves backwards.
        with patch("core.local_task_handoff.time.time",return_value=expiry-1):
            with self.assertRaises(RuntimeError):
                self.bridge.run_ticket(ticket,self.ledger,lambda goal:calls.append(goal) or "Draft",approved=True)
        self.assertEqual(calls,[])
        self.assertEqual(self.queue.get(self.job["id"])["state"],"running")

    def test_transfer_rejects_ambiguous_or_nonfinite_json_before_store(self):
        import io
        from core.local_grant_http import make_app
        class Store:
            def __init__(self): self.calls=0
            def finish(self,*args): self.calls+=1; return {"ok":True}
        store=Store()
        app=make_app(store)
        bad=(b'{"draft":"a","draft":"b"}',
             b'{"nested":{"x":1,"x":2}}',
             b'{"x":NaN}',b'{"x":Infinity}',b'{"x":-Infinity}',
             b'{"x":1e999}',b'["not an object"]',b'null',
             b'{"x":'+b'['*1200+b'0'+b']'*1200+b'}')
        for raw in bad:
            with self.subTest(raw=raw[:80]):
                with self.assertRaises(ValueError):
                    self.bridge.parse_file(raw)
                statuses=[]
                response=app({"PATH_INFO":"/v1/local-task/finish","REQUEST_METHOD":"POST",
                    "HTTP_AUTHORIZATION":"Bearer fixture","CONTENT_LENGTH":str(len(raw)),
                    "CONTENT_TYPE":"application/json","wsgi.input":io.BytesIO(raw)},
                    lambda status,headers:statuses.append(status))
                self.assertEqual(statuses,["400 Bad Request"])
                self.assertEqual(store.calls,0)
        valid={"draft":"Türkçe","meta":{"n":1,"values":[True,None,0.5]}}
        self.assertEqual(self.bridge.parse_file(self.bridge.encode_file(valid)),valid)

if __name__=="__main__":unittest.main()
