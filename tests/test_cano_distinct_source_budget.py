import tempfile
import unittest
from pathlib import Path
from core.agent_colony import AgentColony
from core.collaborative_mission import CollaborativeMission

class Client:
    def chat(self, model, system, prompt):
        return "Unverified synthetic draft."

class DistinctSourceBudgetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        colony = AgentColony(Path(folder.name) / "mission.sqlite")
        colony.create_founder("research", "Research carefully.")
        colony.grow_specialists(approved=True)
        self.mission = CollaborativeMission(colony)
        self.calls = []

    def reader(self, doi):
        self.calls.append(doi)
        return {"status": "abstract_excerpt", "excerpt": "Synthetic evidence."}

    def test_requested_and_discovered_duplicate_do_not_consume_second_read(self):
        record = self.mission.execute("Inspect DOI 10.1234/alpha", client=Client(), model="fixture",
            source_lookup=lambda *a, **k: [
                {"title":"Duplicate", "url":"https://doi.org/10.1234/ALPHA"},
                {"title":"Distinct", "url":"https://doi.org/10.1234/beta"}])
        docs = self.mission.inspect_source_documents(record["id"], reader=self.reader)
        self.assertEqual(self.calls, ["10.1234/alpha", "10.1234/beta"])
        self.assertEqual([d["doi"] for d in docs], self.calls)
        self.assertTrue(all(d["claim_verified"] is False for d in docs))
        self.assertEqual(self.mission.inspect_source_documents(record["id"], reader=self.reader), docs)
        self.assertEqual(len(self.calls), 2)
        self.calls.clear()
        refreshed = self.mission.inspect_source_documents(record["id"], reader=self.reader, refresh_missing=True)
        self.assertEqual(self.calls, ["10.1234/alpha", "10.1234/beta"])
        self.assertEqual(len(refreshed), 2)

    def test_refresh_preserves_unique_priority_and_does_not_reread_duplicate(self):
        record = self.mission.execute("Inspect DOI 10.1234/alpha", client=Client(), model="fixture",
            source_lookup=lambda *a, **k: [
                {"title":"Distinct", "url":"https://doi.org/10.1234/beta"},
                {"title":"Extra", "url":"https://doi.org/10.1234/gamma"}])
        docs = self.mission.inspect_source_documents(record["id"], reader=self.reader)
        self.assertEqual(len(docs), 2)
        self.calls.clear()
        refreshed = self.mission.inspect_source_documents(record["id"], reader=self.reader, refresh_missing=True)
        self.assertEqual(self.calls, ["10.1234/alpha","10.1234/beta"])
        self.assertEqual([d["doi"] for d in refreshed], self.calls)

if __name__ == "__main__":
    unittest.main()
