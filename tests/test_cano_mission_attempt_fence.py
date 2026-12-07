import tempfile
import unittest
import threading
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from core.agent_colony import AgentColony
from core.collaborative_mission import CollaborativeMission

class MissionFenceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.colony=AgentColony(Path(tmp.name)/"colony.sqlite")
        self.colony.create_founder("research","Research carefully.")
        self.colony.grow_specialists(approved=True)
        self.manager=CollaborativeMission(self.colony)

    def test_stale_attempt_cannot_overwrite_resumed_attempt(self):
        key=str(uuid.uuid4())
        entered=threading.Event()
        release=threading.Event()
        new_results=[]
        old_calls=[]
        new_calls=[]
        manager=self.manager
        other=CollaborativeMission(self.colony)
        class NewClient:
            def chat(self,*args):
                new_calls.append(1)
                if len(new_calls)==1:
                    entered.set()
                    if not release.wait(10): raise RuntimeError("test wait expired")
                return "New draft."
        def resume():
            try: new_results.append(other.resume(key,client=NewClient(),model="fixture"))
            except Exception as exc: new_results.append(exc)
        worker=threading.Thread(target=resume,daemon=True)
        class OldClient:
            def chat(self,*args):
                old_calls.append(1)
                if len(old_calls)==1:
                    assert manager.recover_stale(current_time=datetime.now(timezone.utc)+timedelta(hours=2))==[key]
                    worker.start()
                    assert entered.wait(10)
                return "Stale draft."
        try:
            with self.assertRaises(RuntimeError):
                manager.execute("Investigate a synthetic result",client=OldClient(),model="fixture",mission_id=key)
        finally:
            release.set()
            if worker.ident is not None:worker.join(15)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(old_calls),1)
        self.assertEqual(len(new_calls),4)
        self.assertEqual(len(new_results),1)
        self.assertIsInstance(new_results[0],dict)
        self.assertEqual(new_results[0]["status"],"review_pending")
        self.assertEqual([s["output"] for s in manager.get(key)["stages"]],["New draft."]*4)

    def test_recent_resume_uses_attempt_activity_not_original_creation(self):
        key=str(uuid.uuid4())
        with self.colony._db() as db:
            db.execute("INSERT INTO colony_missions VALUES (?,?,?,?,?)",
                (key,"Synthetic task","[]","blocked",(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()))
        other=CollaborativeMission(self.colony)
        recovered=[]
        class Client:
            def chat(self,*args):
                recovered.extend(other.recover_stale())
                return "New draft."
        result=self.manager.resume(key,client=Client(),model="fixture")
        self.assertEqual(recovered,[])
        self.assertEqual(result["status"],"review_pending")

if __name__=="__main__":unittest.main()
