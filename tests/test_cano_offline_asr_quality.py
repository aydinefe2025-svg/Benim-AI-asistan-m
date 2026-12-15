"""Quality acceptance is separate from mere successful inference."""
import importlib.util
import unittest
from unittest.mock import patch

class SpeechQualityTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec("core.cano_asr_quality"),"ASR quality gate missing")
        from core import cano_asr_quality
        return cano_asr_quality

    def test_turkish_normalization_and_insertions(self):
        m=self.module()
        self.assertEqual(m.word_error_counts("İstanbul, IŞIK!", "istanbul ışık"),(0,2))
        self.assertEqual(m.word_error_counts("The weather is nice.", "the weather is really quite nice today"),(3,4))
        self.assertEqual(m.word_error_counts("Bugün hava güzel", ""), (3,3))
        with self.assertRaises(ValueError):
            m.word_error_counts("", "invented answer")

    def test_gate_requires_both_languages_and_no_regression(self):
        m=self.module()
        rows=[{"language":"tr","reference":"bugün hava güzel","baseline":"bugün hava kötü","candidate":"bugün hava güzel"},
              {"language":"en","reference":"the weather is nice","baseline":"the weather is bad","candidate":"the weather is nice"}]
        result=m.evaluate_pairs(rows)
        self.assertTrue(result["quality_gate"])
        self.assertEqual(result["candidate_errors"],0)
        self.assertEqual(result["reference_words"],7)
        self.assertFalse(m.evaluate_pairs(rows[:1])["quality_gate"])
        changed=[dict(rows[0]),dict(rows[1],candidate="unrelated")]
        self.assertFalse(m.evaluate_pairs(changed)["quality_gate"])
        self.assertFalse(m.evaluate_pairs([dict(v,candidate=v["baseline"]) for v in rows])["quality_gate"])
        with self.assertRaises(ValueError):
            m.evaluate_pairs([rows[0],rows[0]])
