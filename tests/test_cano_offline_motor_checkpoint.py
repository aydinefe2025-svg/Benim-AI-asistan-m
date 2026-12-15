"""Exercise the actual SQLite checkpoint transaction at a faulty reader boundary."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core.cano_offline_motor import OfflineMotor


class FixtureReader:
    def __init__(self, path):
        self.path = path

    def list_pending_feedback(self, agent, *, limit, offset):
        return [{"agent_id": agent, "id": 1}]

    def list_accepted_feedback(self, agent, *, limit, offset):
        return [{"agent_id": agent, "id": 2}]


class OfflineCheckpointTest(unittest.TestCase):
    def test_invalid_reader_ids_do_not_poison_resumable_job(self):
        for ids in ([True], [0], [-1], [2, 2], [2, 3, 4], ["2"]):
            with self.subTest(ids=ids), TemporaryDirectory() as tmp:
                root = Path(tmp)
                source, journal = root / "source.sqlite", root / "journal.sqlite"
                with closing(sqlite3.connect(source)) as db, db:
                    db.execute("CREATE TABLE fixture (id INTEGER)")
                before = source.read_bytes()
                reader = FixtureReader(source)
                motor = OfflineMotor(reader, journal, scope="fixture", approved_agents=["a"])
                plan = [{"action": action, "agent_id": "a", "limit": 2}
                        for action in ("pending", "accepted")]
                job = motor.resume_or_start(plan)
                motor.run(job, plan, max_steps=1)
                with patch.object(reader, "list_accepted_feedback", return_value=[
                        {"agent_id": "a", "id": i} for i in ids]):
                    with self.assertRaises(ValueError):
                        motor.run(job, plan)
                with closing(sqlite3.connect(journal)) as db:
                    self.assertEqual(db.execute("SELECT pos FROM offline_steps ORDER BY pos").fetchall(), [(0,)])
                self.assertEqual(motor.resume_or_start(plan), job)
                with patch.object(reader, "list_pending_feedback", side_effect=AssertionError("prior step repeated")):
                    recovered = motor.run(job, plan)
                self.assertEqual((recovered["status"], recovered["executed"], recovered["provider_calls"]), ("complete", 1, 0))
                self.assertEqual([r["ids"] for r in recovered["results"]], [[1], [2]])
                self.assertEqual(source.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
