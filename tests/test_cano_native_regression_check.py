"""Exercise the isolated native RED/GREEN check with real subprocess tests."""
from pathlib import Path
import tempfile
import unittest

from scripts.cano_native_regression_check import check_regression, RegressionRejected, SOURCE, TEST

NAME = "test_native_autodev_" + "a" * 32
OLD = b"def summarize_recent_code_jobs(rows):\n    return {'blocked': 0}\n"
NEW = b"def summarize_recent_code_jobs(rows):\n    return {'blocked': 1}\n"
BAD = b"def summarize_recent_code_jobs(rows):\n    return {'blocked': 2}\n"


class NativeRegressionProofTests(unittest.TestCase):
    def test_actual_expected_red_then_green_and_restored_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ("core", "tests"):
                (root / folder).mkdir()
                (root / folder / "__init__.py").write_text("", encoding="utf-8")
            source = root / SOURCE
            (root / TEST).write_text(
                "import unittest\n"
                "from core.cano_development_status import summarize_recent_code_jobs\n"
                "class CodeJobReceiptLinksTests(unittest.TestCase):\n"
                "    def " + NAME + "(self):\n"
                "        self.assertEqual(1, summarize_recent_code_jobs([{'status': 'blocked'}])['blocked'])\n",
                encoding="utf-8")
            source.write_bytes(NEW)
            self.assertTrue(check_regression(root, NAME, OLD))
            self.assertEqual(NEW, source.read_bytes())
            # The original already passes: no demonstrated regression.
            other_green = NEW + b"\n# different but already green\n"
            with self.assertRaisesRegex(RegressionRejected, "baseline_not_expected_red"):
                check_regression(root, NAME, other_green)
            self.assertEqual(NEW, source.read_bytes())
            # Import/syntax failure is not an assertion-level RED.
            with self.assertRaisesRegex(RegressionRejected, "baseline_not_expected_red"):
                check_regression(root, NAME, b"not valid python!\n")
            self.assertEqual(NEW, source.read_bytes())
            source.write_bytes(BAD)
            with self.assertRaisesRegex(RegressionRejected, "candidate_not_green"):
                check_regression(root, NAME, OLD)
            self.assertEqual(BAD, source.read_bytes())


if __name__ == "__main__":
    unittest.main()
