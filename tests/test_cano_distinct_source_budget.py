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

    def test_mismatched_reader_identity_and_empty_excerpt_are_not_evidence(self):
        record = self.mission.execute("Inspect DOI 10.1234/alpha",client=Client(),model="fixture",
            source_lookup=lambda *a,**k:[{"title":"Second","url":"https://doi.org/10.1234/beta"}])
        def reader(doi):
            if doi.endswith("alpha"):
                return {"doi":"10.1234/wrong","status":"full_text_excerpt","excerpt":"Wrong paper"}
            return {"doi":doi,"status":"abstract_excerpt","excerpt":"   "}
        docs=self.mission.inspect_source_documents(record["id"],reader=reader)
        self.assertEqual([d["status"] for d in docs],["unavailable","unavailable"])
        self.assertEqual([d["excerpt"] for d in docs],["",""])
        self.assertTrue(all(d["claim_verified"] is False for d in docs))
        self.assertEqual(self.mission.get(record["id"])["stages"][0]["source_documents"],docs)

    def test_full_text_with_conflicting_doi_falls_back_to_matching_abstract(self):
        import json
        from core.europepmc_evidence import read_publication_evidence
        def fetch(url):
            if "/search?" in url:
                return json.dumps({"resultList":{"result":[{
                    "doi":"10.1234/alpha","pmcid":"PMC1234567","isOpenAccess":"Y",
                    "inEPMC":"Y","abstractText":"Matching abstract."
                }]}}).encode()
            return b'<article><front><article-meta><article-id pub-id-type="doi">10.1234/wrong</article-id></article-meta></front><body><p>Wrong paper results.</p></body></article>'
        result=read_publication_evidence("10.1234/alpha",fetch=fetch)
        self.assertEqual(result["status"],"abstract_excerpt")
        self.assertEqual(result["excerpt"],"Matching abstract.")
        self.assertFalse(result["claim_verified"])
        self.assertEqual(result["url"],"https://doi.org/10.1234/alpha")

if __name__ == "__main__":
    unittest.main()
