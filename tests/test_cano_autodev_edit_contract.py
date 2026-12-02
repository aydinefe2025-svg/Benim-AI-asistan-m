import json
import unittest
from types import SimpleNamespace
from scripts.cano_autodev_worker import GroqRewriteModel, validate_candidate

SOURCE = 'import re\n\nA = 1\nB = 2\n\ndef view():\n    return A + B\n'


class EditContractTests(unittest.TestCase):
    def model(self, payload):
        model = GroqRewriteModel.__new__(GroqRewriteModel)
        model.model = 'fixture'
        model.calls = []
        def create(**kw):
            model.calls.append(kw)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))])
        model.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        return model

    def test_exact_edits_preserve_unrelated_source_and_call_once(self):
        m = self.model({'edits': [{'before': 'A = 1\n', 'after': 'A = 3\n'}, {'before': 'B = 2\n', 'after': 'B = 4\n'}]})
        result = m.rewrite('adjust counts', 'core/example.py', SOURCE)
        self.assertEqual(result, SOURCE.replace('A = 1', 'A = 3').replace('B = 2', 'B = 4'))
        self.assertEqual(validate_candidate(SOURCE, result), result)
        self.assertEqual(len(m.calls), 1)

    def test_invalid_edits_fail_closed(self):
        for edits in [[], [{'before': 'missing\n', 'after':'A = 3\n'}], [{'before':'A = 1', 'after':'A = 3'}], [{'before':'A = 1\n', 'after':'A = 1\n'}], [{'before':'A = 1\nB = 2\n','after':'A = 3\n'}, {'before':'B = 2\n','after':'B = 4\n'}], [{'before':'A = 1\n','after':'A = 3'}], [{'before':'A = 1\n','after':'A = 3\n','extra':'unexpected'}]]:
            with self.subTest(edits=edits):
                with self.assertRaises(ValueError):
                    self.model({'edits':edits}).rewrite('fix','core/example.py',SOURCE)

    def test_repeated_anchor_refused(self):
        for source, anchor in [('A = 1\nA = 1\n','A = 1\n'), ('A = 1\nA = 1\nA = 1\n','A = 1\nA = 1\n')]:
            with self.assertRaises(ValueError):
                self.model({'edits':[{'before':anchor,'after':'A = 3\n'}]}).rewrite('fix','core/example.py',source)

    def test_full_file_rewrite_refused(self):
        with self.assertRaises(ValueError):
            self.model({'content':'x = 3\n'}).rewrite('fix','core/example.py',SOURCE)

    def test_existing_hazard_gate_not_relaxed(self):
        candidate = self.model({'edits':[{'before':'A = 1\n','after':'A = eval("1")\n'}]}).rewrite('fix','core/example.py',SOURCE)
        with self.assertRaises(ValueError):
            validate_candidate(SOURCE, candidate)


if __name__ == '__main__':
    unittest.main()
