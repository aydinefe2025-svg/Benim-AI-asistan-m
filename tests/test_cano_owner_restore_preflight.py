import tempfile
import unittest
from pathlib import Path
from core.agent_colony import AgentColony
from core.colony_restore import restore_owner_backup

def snapshot(agent, incomplete=False):
    return {"agents":[{"id":agent,"parent_id":None,"generation":0,"role":"research",
            "instructions":"Safe","state":"active","created_at":"2026-01-01"}],
            "feedback":[],"reviews":[],"missions":[{"id":"old","status":"review_pending"}] if incomplete else []}

class Store:
    def __init__(self, incomplete=False):
        self.current=snapshot("current", incomplete)
        self.historical=snapshot("historic")
        self.writes=0
    def load(self, owner): return self.current
    def load_archived(self, owner, revision): return self.historical
    def save_versioned_verified(self, owner, payload, *, expected_prior, archive_prior):
        self.writes+=1
        self.current=payload

class RestorePreflightTests(unittest.TestCase):
    def test_nonempty_target_never_changes_current_owner_backup(self):
        for options in ({"revision":7},{"archive_incomplete_missions":True}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as d:
                colony=AgentColony(Path(d)/"occupied.sqlite")
                agent=colony.create_founder("existing","Preserve existing data.")
                store=Store(incomplete=bool(options.get("archive_incomplete_missions")))
                original=store.current
                with self.assertRaisesRegex(RuntimeError,"Restore requires empty colony"):
                    restore_owner_backup(colony,store,"synthetic-owner",approved=True,**options)
                self.assertEqual(store.writes,0)
                self.assertEqual(store.current,original)
                self.assertEqual(colony.get(agent)["role"],"existing")
    def test_late_local_writer_never_promotes_remote_backup(self):
        for options in ({"revision":7},{"archive_incomplete_missions":True}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as d:
                colony=AgentColony(Path(d)/"race.sqlite")
                class RacingStore(Store):
                    def load(self, owner):
                        AgentColony(colony.path).create_founder("concurrent","Preserve me.")
                        return self.current
                store=RacingStore(incomplete=bool(options.get("archive_incomplete_missions")))
                original=store.current
                with self.assertRaisesRegex(RuntimeError,"Restore requires empty colony"):
                    restore_owner_backup(colony,store,"synthetic-owner",approved=True,**options)
                self.assertEqual(store.writes,0)
                self.assertEqual(store.current,original)

    def test_failed_actual_target_readback_never_promotes_remote_backup(self):
        for options in ({"revision":7},{"archive_incomplete_missions":True}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as d:
                colony=AgentColony(Path(d)/"trigger.sqlite")
                with colony._db() as db:
                    db.execute("CREATE TRIGGER corrupt AFTER INSERT ON colony_agents BEGIN UPDATE colony_agents SET role='bad' WHERE id=NEW.id; END")
                store=Store(incomplete=bool(options.get("archive_incomplete_missions")))
                original=store.current
                with self.assertRaisesRegex(RuntimeError,"readback mismatch"):
                    restore_owner_backup(colony,store,"synthetic-owner",approved=True,**options)
                self.assertEqual(store.writes,0)
                self.assertEqual(store.current,original)
                with colony._db() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0],0)

    def test_remote_write_failure_rolls_back_local_restore(self):
        with tempfile.TemporaryDirectory() as d:
            colony=AgentColony(Path(d)/"remote_failure.sqlite")
            class FailingStore(Store):
                def save_versioned_verified(self,*args,**kwargs):
                    raise RuntimeError("remote CAS rejected")
            store=FailingStore()
            with self.assertRaisesRegex(RuntimeError,"remote CAS rejected"):
                restore_owner_backup(colony,store,"synthetic-owner",approved=True,revision=7)
            with colony._db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0],0)
    def test_archived_missions_restore_promotes_against_current_revision(self):
        for incomplete in (False, True):
            with self.subTest(incomplete=incomplete), tempfile.TemporaryDirectory() as d:
                colony=AgentColony(Path(d)/"historic.sqlite")
                class StrictStore(Store):
                    def save_versioned_verified(self, owner, payload, *, expected_prior, archive_prior):
                        if expected_prior != self.current or not archive_prior:
                            raise RuntimeError("remote CAS rejected")
                        self.archived_current = self.current
                        super().save_versioned_verified(owner, payload,
                            expected_prior=expected_prior, archive_prior=archive_prior)
                store=StrictStore()
                store.historical=snapshot("historic", incomplete)
                original=store.current
                historical=store.historical
                result=restore_owner_backup(colony,store,"synthetic-owner",
                    approved=True,revision=7,archive_incomplete_missions=True)
                self.assertEqual(result, {"agent_count":1,"archived_incomplete_missions":int(incomplete)})
                self.assertEqual(store.writes,1)
                self.assertEqual(store.archived_current,original)
                self.assertEqual(store.historical,historical)
                self.assertEqual(store.current["agents"],historical["agents"])
                self.assertEqual(store.current["missions"],[])
                self.assertEqual(colony.get("historic")["role"],"research")

    def test_historical_recovery_without_current_backup_does_not_write(self):
        with tempfile.TemporaryDirectory() as d:
            colony=AgentColony(Path(d)/"missing.sqlite")
            store=Store()
            store.current=None
            with self.assertRaisesRegex(RuntimeError,"Current owner snapshot is missing"):
                restore_owner_backup(colony,store,"synthetic-owner",approved=True,
                    revision=7,archive_incomplete_missions=True)
            self.assertEqual(store.writes,0)
            with colony._db() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM colony_agents").fetchone()[0],0)

if __name__=="__main__": unittest.main()
