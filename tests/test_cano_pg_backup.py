"""No PostgreSQL server, external accounts, network, or real credentials used."""
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cano_pg_backup import BackupError, make_backup, verify_backup, _libpq_env_from_uri


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        fake_dump = self.path / "fake_dump.py"
        fake_dump.write_text(
            "#!" + sys.executable + "\n"
            "import os,sys,pathlib\n"
            "assert os.environ['PGDATABASE'] == 'test'\n"
            "assert os.environ['PGHOST'] == 'example.invalid'\n"
            "assert os.environ['PGUSER'] == 'private'\n"
            "assert os.environ['PGPASSWORD'] == 'secret'\n"
            "pathlib.Path(sys.argv[sys.argv.index('--file')+1]).write_bytes(b'PGDMP synthetic bytes')\n",
            encoding="utf-8")
        fake_restore = self.path / "fake_restore.py"
        fake_restore.write_text(
            "#!" + sys.executable + "\n"
            "import sys,pathlib\n"
            "data=pathlib.Path(sys.argv[-1]).read_bytes()\n"
            "if data.startswith(b'PGDMP'): print('synthetic archive list')\n"
            "else: sys.exit(1)\n",
            encoding="utf-8")
        for p in (fake_dump, fake_restore):
            p.chmod(p.stat().st_mode | stat.S_IXUSR)
        if os.name == "nt":
            for path in (fake_dump, fake_restore):
                wrapper = path.with_suffix(".cmd")
                wrapper.write_text(
                    f'@echo off\r\n"{sys.executable}" "{path}" %*\r\n',
                    encoding="utf-8",
                )
            fake_dump = fake_dump.with_suffix(".cmd")
            fake_restore = fake_restore.with_suffix(".cmd")
        self.dump = str(fake_dump)
        self.restore = str(fake_restore)
        self.dest = self.path / "backups"
        self.patch = patch.dict(os.environ, {"DATABASE_URL": "postgresql://private:secret@example.invalid/test"})
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_uri_percent_encoding_and_ssl_options(self):
        env = _libpq_env_from_uri(
            "postgresql://user%40host:p%25ss@db.example:6543/my%2Fdb?sslmode=require&connect_timeout=8",
            {},
        )
        self.assertEqual(env["PGUSER"], "user@host")
        self.assertEqual(env["PGPASSWORD"], "p%ss")
        self.assertEqual(env["PGDATABASE"], "my/db")
        self.assertEqual(env["PGPORT"], "6543")
        self.assertEqual(env["PGSSLMODE"], "require")
        self.assertEqual(env["PGCONNECT_TIMEOUT"], "8")

    def test_unsupported_uri_option_fails_closed(self):
        with self.assertRaises(BackupError):
            _libpq_env_from_uri("postgresql://host/db?unknown=value", {})

    def test_remote_backup_requires_encrypted_connection(self):
        url = "postgresql://ci:synthetic@remote.example.invalid/safe"
        self.assertEqual(_libpq_env_from_uri(url, {})["PGSSLMODE"], "require")
        for weak_mode in ("disable", "allow", "prefer"):
            with self.subTest(weak_mode=weak_mode):
                with self.assertRaises(BackupError):
                    _libpq_env_from_uri(url + "?sslmode=" + weak_mode, {})
        with self.assertRaises(BackupError):
            _libpq_env_from_uri(url, {"PGSSLMODE": "disable"})

    def test_uri_missing_port_does_not_use_inherited_port(self):
        env = _libpq_env_from_uri(
            "postgresql://ci:synthetic@remote.example.invalid/safe",
            {"PGPORT": "5999"},
        )
        self.assertEqual(env["PGPORT"], "5432")

    def test_uri_credentials_cannot_fall_back_to_ambient_libpq_secrets(self):
        ambient = {"PGUSER": "wrong-owner", "PGPASSWORD": "wrong-secret",
                   "PGPASSFILE": "/unsafe/other-owner.pgpass",
                   "PGSERVICE": "unrelated-db"}
        for url in (
            "postgresql://db.example.invalid/cano",
            "postgresql://correct-user@db.example.invalid/cano",
            "postgresql://correct-user:@db.example.invalid/cano",
        ):
            with self.subTest(url=url):
                with self.assertRaises(BackupError):
                    _libpq_env_from_uri(url, ambient)

    def test_backup_uri_isolates_inherited_postgresql_connection_settings(self):
        ambient = {
            "PGUSER": "wrong-owner", "PGPASSWORD": "wrong-password",
            "PGPASSFILE": "/unsafe/passfile", "PGHOST": "evil.example.invalid",
            "PGHOSTADDR": "203.0.113.1", "PGPORT": "5999",
            "PGDATABASE": "wrong_db", "PGSERVICE": "other-service",
            "PGSERVICEFILE": "/unsafe/service.conf", "PGOPTIONS": "-c search_path=wrong",
            "PGSSLKEY": "/unsafe/ssl.key", "PGSSLCERT": "/unsafe/ssl.crt",
            "PGSSLROOTCERT": "/unsafe/ca.pem", "PGAPPNAME": "wrong-app",
            "PGCONNECT_TIMEOUT": "90", "PGCHANNELBINDING": "disable",
            "PGTARGETSESSIONATTRS": "read-write", "PGGSSENCMODE": "disable",
            "SAFE_UNRELATED_FLAG": "preserved",
        }
        result = _libpq_env_from_uri(
            "postgresql://cano-user:cano-private@db.example.invalid/cano?sslmode=require",
            ambient,
        )
        self.assertEqual(result["PGHOST"], "db.example.invalid")
        self.assertEqual(result["PGDATABASE"], "cano")
        self.assertEqual(result["PGPORT"], "5432")
        self.assertEqual(result["PGUSER"], "cano-user")
        self.assertEqual(result["PGPASSWORD"], "cano-private")
        self.assertEqual(result["PGSSLMODE"], "require")
        self.assertEqual(result["SAFE_UNRELATED_FLAG"], "preserved")
        for key in ("PGPASSFILE", "PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE",
                    "PGOPTIONS", "PGSSLKEY", "PGSSLCERT", "PGSSLROOTCERT",
                    "PGAPPNAME", "PGCONNECT_TIMEOUT", "PGCHANNELBINDING",
                    "PGTARGETSESSIONATTRS", "PGGSSENCMODE"):
            with self.subTest(key=key):
                self.assertNotIn(key, result)

    def test_ambient_strong_ssl_setting_must_not_silently_downgrade(self):
        url = "postgresql://user:password@db.example.invalid/cano"
        with self.assertRaises(BackupError):
            _libpq_env_from_uri(url, {"PGSSLMODE": "verify-full"})
        result = _libpq_env_from_uri(url + "?sslmode=verify-full",
                                    {"PGSSLMODE": "disable"})
        self.assertEqual(result["PGSSLMODE"], "verify-full")

    def test_nul_byte_database_name_is_rejected(self):
        with self.assertRaises(BackupError):
            _libpq_env_from_uri(
                "postgresql://ci:synthetic@localhost/bad%00name", {})

    def test_successful_private_backup_and_readback(self):
        result = make_backup(self.dest, dump_bin=self.dump, restore_bin=self.restore)
        self.assertTrue(Path(result["archive"]).is_file())
        self.assertEqual(verify_backup(Path(result["receipt"]), restore_bin=self.restore)["sha256"], result["sha256"])
        self.assertFalse(result["restored_to_new_database"])
        self.assertNotIn("secret", json.dumps(result))
        if os.name == "posix":
            self.assertEqual(Path(result["archive"]).stat().st_mode & 0o777, 0o600)
            self.assertEqual(Path(result["receipt"]).stat().st_mode & 0o777, 0o600)

    def test_pg_dump_is_noninteractive_even_without_a_terminal(self):
        import subprocess
        real_run = subprocess.run
        calls = []

        def record_run(*args, **kwargs):
            calls.append((args, kwargs))
            return real_run(*args, **kwargs)

        with patch("cano_pg_backup.subprocess.run", side_effect=record_run):
            make_backup(self.dest, dump_bin=self.dump, restore_bin=self.restore)

        dump_calls = [(args, kwargs) for args, kwargs in calls
                      if args and isinstance(args[0], list)
                      and "--format=custom" in args[0]]
        self.assertEqual(len(dump_calls), 1)
        argv, kwargs = dump_calls[0]
        self.assertIn("--no-password", argv[0])
        self.assertIn("--exclude-table-data=cano_context_proof.signing_key", argv[0])
        self.assertEqual(kwargs.get("stdin"), subprocess.DEVNULL)
        self.assertNotIn("secret", str(argv[0]))

    def test_tamper_detected(self):
        result = make_backup(self.dest, dump_bin=self.dump, restore_bin=self.restore)
        Path(result["archive"]).write_bytes(b"PGDMP malicious tamper")
        with self.assertRaises(BackupError):
            verify_backup(Path(result["receipt"]), restore_bin=self.restore)

    def test_dump_failure_leaves_no_public_archive(self):
        bad = self.path / "bad_dump.py"
        bad.write_text("#!" + sys.executable + "\nimport sys\nsys.exit(2)\n")
        bad.chmod(bad.stat().st_mode | stat.S_IXUSR)
        if os.name == "nt":
            wrapper = bad.with_suffix(".cmd")
            wrapper.write_text(f'@echo off\r\n"{sys.executable}" "{bad}" %*\r\n')
            bad = wrapper
        with self.assertRaises(BackupError):
            make_backup(self.dest, dump_bin=str(bad), restore_bin=self.restore)
        self.assertEqual(list(self.dest.glob('*')), [])

    def test_rejects_missing_url(self):
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            with self.assertRaises(BackupError):
                make_backup(self.dest, dump_bin=self.dump, restore_bin=self.restore)
        self.assertFalse(self.dest.exists())

    def test_rejects_symlinked_archive_readback(self):
        self.dest.mkdir()
        outside = self.path / "private-outside.dump"
        outside.write_bytes(b"PGDMP external archive bytes")
        link = self.dest / "redirect.dump"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this runner")
        receipt = self.dest / "redirect.receipt.json"
        import hashlib
        receipt.write_text(json.dumps({
            "archive": link.name, "size_bytes": outside.stat().st_size,
            "sha256": hashlib.sha256(outside.read_bytes()).hexdigest(),
        }))
        with self.assertRaises(BackupError):
            verify_backup(receipt, restore_bin=self.restore)

    def test_rejects_receipt_path_traversal(self):
        self.dest.mkdir()
        receipt = self.dest / "bad.receipt.json"
        receipt.write_text(json.dumps({"archive": "../outside.dump", "size_bytes": 6, "sha256": "x"}))
        with self.assertRaises(BackupError):
            verify_backup(receipt, restore_bin=self.restore)


if __name__ == '__main__':
    unittest.main()
