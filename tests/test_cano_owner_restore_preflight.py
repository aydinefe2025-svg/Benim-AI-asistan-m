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
if __name__=="__main__": unittest.main()
