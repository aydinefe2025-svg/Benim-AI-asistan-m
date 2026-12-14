"""Native draft worker scheduling: one runner, explicit opt-in, main only."""
import re
import unittest
from pathlib import Path


WORKFLOW = Path(__file__).resolve().parents[1] / '.github/workflows/cano-autodev-draft.yml'


class NativeScheduleContractTests(unittest.TestCase):
    def test_native_hourly_schedule_reuses_existing_worker(self):
        source = WORKFLOW.read_text(encoding='utf-8')
        triggers = source.split('\non:\n', 1)[1].split('\npermissions:', 1)[0]
        self.assertIn('  workflow_dispatch:', triggers)
        self.assertRegex(triggers, r"(?m)^  schedule:\n    - cron: '17 \* \* \* \*'$")
        self.assertEqual(1, source.count('run: python -m scripts.cano_autodev_worker'))
        self.assertIn('concurrency:\n  group: cano-autodev-draft\n  cancel-in-progress: false', source)
        self.assertIn('timeout-minutes: 7', source)

    def test_scheduled_run_requires_separate_opt_in_and_main(self):
        source = WORKFLOW.read_text(encoding='utf-8')
        # Check the actual job condition, not a comment or a step-level guard.
        block = source.split('\n  one-draft:\n', 1)[1].split('\n    runs-on:', 1)[0]
        expr = re.sub(r'\s+', ' ', block.strip())
        self.assertEqual(
            "if: >- vars.CANO_AUTODEV_ENABLED == 'true' && "
            "github.ref == 'refs/heads/main' && "
            "(github.event_name == 'workflow_dispatch' || "
            "(github.event_name == 'schedule' && "
            "vars.CANO_AUTODEV_SCHEDULE_ENABLED == 'true'))",
            expr,
        )
        self.assertIn("CANO_AUTODEV_DIAGNOSTIC_ONLY: ${{ github.event_name == 'workflow_dispatch' && inputs.diagnostic_only }}", source)


if __name__ == '__main__':
    unittest.main()
