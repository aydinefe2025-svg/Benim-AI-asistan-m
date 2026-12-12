import unittest
from core.cano_asr_quality import evaluate_pairs, word_error_counts

class LanguageMetrics(unittest.TestCase):
    def test_turkish_ascii_uppercase_uses_declared_language(self):
        rows=[dict(language='tr',reference='IŞIK VAR',baseline='yanlış cevap',candidate='ışık var'),dict(language='en',reference='I SEE CAFÉ',baseline='I see tea',candidate='i see café')]
        result=evaluate_pairs(rows)
        self.assertEqual(result['candidate_errors'],0)
        self.assertTrue(result['quality_gate'])
        # No accented Turkish letters in the uppercase reference.
        rows[0]=dict(language='tr',reference='KIRK',baseline='elli',candidate='kırk')
        self.assertEqual(evaluate_pairs(rows)['by_language']['tr']['candidate_errors'],0)
    def test_english_name_does_not_trigger_turkish_casefold(self):
        result=evaluate_pairs([dict(language='en',reference='I MET ÖMER',baseline='I met John',candidate='i met Ömer')])
        self.assertEqual(result['candidate_errors'],0)
    def test_duplicate_references_share_declared_normalization(self):
        rows=[dict(language='tr',reference='KIRK',baseline='elli',candidate='kırk'),dict(language='tr',reference='kırk',baseline='elli',candidate='kırk')]
        with self.assertRaisesRegex(ValueError,'Duplicate reference'):
            evaluate_pairs(rows)
