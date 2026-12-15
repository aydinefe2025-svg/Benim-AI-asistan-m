"""Output contract regression: formatting never changes the model's verdict."""
import tempfile
import unittest
from pathlib import Path

from core.agent_colony import AgentColony


class FixedClient:
    def __init__(self, answer):
        self.answer = answer
    def chat(self, model, system, prompt):
        return self.answer


class BinaryOutputContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.colony = AgentColony(Path(tmp.name) / "colony.sqlite")
        self.agent = self.colony.create_founder("research", "Check evidence.")

    def response(self, task, answer):
        return self.colony.run(self.agent, task, client=FixedClient(answer),
                               model="fixture")["output"]

    def test_explicit_binary_contract_formats_only_single_verdict(self):
        for task, raw, expected in (
            ("Is this verified? Return only yes or no.", "No", "no"),
            ("Is this verified? Return only yes or no.", "Yes.", "yes"),
            ("Doğrulandı mı? Yalnızca evet veya hayır yaz.", "Hayır", "hayır"),
            ("Doğrulandı mı? Yalnızca evet veya hayır yaz.", "HAYIR.", "hayır"),
            ("Doğrulandı mı? Yalnızca evet veya hayır yaz.", "Evet", "evet"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.response(task, raw), expected)

    def test_never_extract_or_translate_or_replace_verdict(self):
        for raw in ("Yes, but unverified.", "No or yes", "Unknown", "Hayır", "Yes?"):
            with self.subTest(raw=raw):
                self.assertEqual(self.response("Return only yes or no.", raw), raw)
        self.assertEqual(self.response("Explain the evidence.", "Yes."), "Yes.")
        self.assertEqual(self.response("Return only yes or no. Then explain.", "Yes."), "Yes.")
        self.assertEqual(self.response("Return only YES or NO.", "No"), "No")


if __name__ == "__main__":
    unittest.main()
