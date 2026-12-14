"""Exercise the exact inline worker probe without credentials or network."""
import contextlib
import io
import os
from pathlib import Path
import sys
import textwrap
import types
import unittest
from unittest.mock import MagicMock, patch


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/cano-worker-db-connectivity.yml"
EXPECTED = ("cano_autodev_worker", "assistant_pg", "on", 1)


class WorkerConnectivityProbeTests(unittest.TestCase):
    def run_probe(self, mode="require", row=EXPECTED, dsn="synthetic-dsn", error=None):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        inline = workflow.split("python - <<'PYTHON'\n", 1)[1].split("\n          PYTHON", 1)[0]
        code = compile(textwrap.dedent(inline), str(WORKFLOW), "exec")
        fake = types.ModuleType("psycopg")
        fake.conninfo = types.SimpleNamespace(
            conninfo_to_dict=MagicMock(return_value={"sslmode": mode})
        )
        fake.connect = MagicMock(side_effect=error)
        conn = fake.connect.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value = row
        output = io.StringIO()
        exit_code = 0
        with patch.dict(sys.modules, {"psycopg": fake}), patch.dict(
            os.environ, {"CANO_AUTODEV_DATABASE_URL": dsn}, clear=True
        ), contextlib.redirect_stdout(output):
            try:
                exec(code, {"__name__": "__main__"})
            except SystemExit as exc:
                exit_code = exc.code
        self.assertNotIn("synthetic-dsn", output.getvalue())
        self.assertNotIn("private-error-sentinel", output.getvalue())
        return exit_code, output.getvalue().strip(), fake, conn

    def test_all_supported_input_modes_force_server_verification(self):
        for mode in ("require", "verify-ca", "verify-full"):
            with self.subTest(mode=mode):
                status, output, fake, conn = self.run_probe(mode=mode)
                self.assertEqual((status, output), (0, "WORKER_DB_OK"))
                fake.connect.assert_called_once_with(
                    "synthetic-dsn", connect_timeout=10, sslmode="verify-full",
                    sslrootcert="/etc/ssl/certs/ca-certificates.crt",
                    options="-c default_transaction_read_only=on",
                )
                conn.execute.assert_called_once_with(
                    "SELECT current_user, current_database(), current_setting('transaction_read_only'), 1"
                )

    def test_missing_secret(self):
        status, output, fake, _ = self.run_probe(dsn="")
        self.assertEqual((status, output), (1, "WORKER_DB_SECRET_MISSING"))
        fake.connect.assert_not_called()

    def test_insecure_transport_rejected_before_connect(self):
        for mode in ("disable", "allow", "prefer", None):
            with self.subTest(mode=mode):
                status, output, fake, _ = self.run_probe(mode=mode)
                self.assertEqual((status, output), (1, "WORKER_DB_TLS_REQUIRED"))
                fake.connect.assert_not_called()

    def test_wrong_database_role_or_transaction_rejected(self):
        for row in (
            ("wrong-role", "assistant_pg", "on", 1),
            ("cano_autodev_worker", "wrong-db", "on", 1),
            ("cano_autodev_worker", "assistant_pg", "off", 1),
            ("cano_autodev_worker", "assistant_pg", "on", 0),
            None,
        ):
            with self.subTest(row=row):
                status, output, _, _ = self.run_probe(row=row)
                self.assertEqual((status, output), (1, "WORKER_DB_IDENTITY_OR_READONLY_MISMATCH"))

    def test_connection_error_redacted(self):
        status, output, _, _ = self.run_probe(
            error=RuntimeError("private-error-sentinel")
        )
        self.assertEqual((status, output), (1, "WORKER_DB_CONNECTION_FAILED"))

    def test_workflow_remains_manual_main_only_and_unprivileged(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("on:\n  workflow_dispatch:\npermissions: {}\n", workflow)
        self.assertIn("if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'", workflow)
        self.assertEqual(workflow.count("secrets.CANO_AUTODEV_DATABASE_URL"), 1)
        self.assertNotIn("actions/checkout", workflow)


if __name__ == "__main__":
    unittest.main()
