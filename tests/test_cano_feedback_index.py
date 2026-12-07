import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from core.agent_colony import AgentColony


class FeedbackIndexTests(unittest.TestCase):
    def test_existing_database_upgrade_preserves_scoped_pages_and_uses_index(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "colony.sqlite3"
            colony = AgentColony(path)
            a = colony.create_founder("researcher", "Verify sources")
            b = colony.spawn(a, "reviewer", "Check records", approved=True)
            with colony._db() as db:
                db.execute("DROP INDEX IF EXISTS colony_feedback_agent_state_id")
                db.executemany(
                    "INSERT INTO colony_feedback(agent_id,task,lesson,evidence,accepted,created_at) "
                    "VALUES (?,?,?,?,?,?)",
                    [(a if i % 23 == 0 else b, "task", f"lesson {i}", f"fixture:{i}",
                      (i // 23) % 2, "2026-12-03T00:00:00+00:00")
                     for i in range(6000)])
            queries = [(agent, state, limit, offset)
                       for agent in (a, b) for state in (0, 1)
                       for limit, offset in ((1, 0), (50, 0), (50, 50), (100, 10000))]
            def pages(c):
                return [(c.list_accepted_feedback if state else c.list_pending_feedback)(
                    agent, limit=limit, offset=offset)
                    for agent, state, limit, offset in queries]
            def raw():
                with closing(sqlite3.connect(path)) as db:
                    return db.execute("SELECT * FROM colony_feedback ORDER BY id").fetchall()
            expected = pages(colony)
            original_rows = raw()
            reopened = AgentColony(path)
            self.assertEqual(pages(reopened), expected)
            self.assertEqual(raw(), original_rows)
            with self.assertRaises(KeyError):
                reopened.list_pending_feedback("unknown-agent")
            sql = ("SELECT id,agent_id,task,lesson,evidence,created_at FROM colony_feedback "
                   "WHERE agent_id=? AND accepted=? ORDER BY id DESC LIMIT ? OFFSET ?")
            with closing(sqlite3.connect(path)) as db:
                for state in (0, 1):
                    plan = " ".join(row[3] for row in db.execute(
                        "EXPLAIN QUERY PLAN " + sql, (a, state, 50, 0)))
                    self.assertIn("SEARCH", plan)
                    self.assertIn("colony_feedback_agent_state_id", plan)
                    self.assertNotIn("TEMP B-TREE", plan)
            target = expected[4][0]["id"]
            reopened.withdraw_feedback(a, target, approved=True)
            self.assertNotIn(target, [r["id"] for r in reopened.list_accepted_feedback(a, limit=100)])
            self.assertIn(target, [r["id"] for r in reopened.list_pending_feedback(a, limit=100)])
            self.assertEqual(pages(AgentColony(path)), pages(reopened))


if __name__ == "__main__":
    unittest.main()
