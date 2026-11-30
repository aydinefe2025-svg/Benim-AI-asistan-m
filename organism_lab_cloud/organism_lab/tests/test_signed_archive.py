import unittest
from unittest.mock import MagicMock, patch
from organism_lab.persistent_store import PostgresArchive

class SignedArchiveTests(unittest.TestCase):
    def test_required_archive_refuses_rejected_proof_before_read(self):
        conn = MagicMock()
        cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [("organism_lab_runtime", "organism_lab_runtime", "123", "456", False, False), (False,)]
        store = PostgresArchive("a"*64, "postgresql://fixture", connect=lambda *a, **k: conn)
        env = {"CANO_OWNER_PROOF_MODE":"required","CANO_OWNER_PROOF_KEYS_JSON":'{"organism_lab_runtime":"'+"ab"*32+'"}'}
        with patch.dict("os.environ",env,clear=True):
            with self.assertRaises(PermissionError):
                store.check()
        self.assertFalse(any("FROM public.organism_lab_records" in c.args[0] for c in cur.execute.call_args_list))

    def test_required_archive_verifies_before_query(self):
        conn = MagicMock()
        cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [("organism_lab_runtime", "organism_lab_runtime", "123", "456", False, False), (True,)]
        store = PostgresArchive("a"*64, "postgresql://fixture", connect=lambda *a, **k: conn)
        env = {"CANO_OWNER_PROOF_MODE":"required","CANO_OWNER_PROOF_KEYS_JSON":'{"organism_lab_runtime":"'+"ab"*32+'"}'}
        with patch.dict("os.environ",env,clear=True):
            store.check()
        sql = [c.args[0] for c in cur.execute.call_args_list]
        self.assertTrue(any("verified_owner()" in x for x in sql))
        self.assertLess(next(i for i,x in enumerate(sql) if "verified_owner()" in x), next(i for i,x in enumerate(sql) if "FROM public.organism_lab_records" in x))



class SignedArchiveConfigurationTests(unittest.TestCase):
    def test_probe_off_does_not_connect(self):
        from organism_lab.persistent_store import probe_signed_archive_config
        connect = MagicMock()
        self.assertFalse(probe_signed_archive_config("postgresql://fixture", {}, connect=connect))
        connect.assert_not_called()

    def test_probe_verifies_without_user_table_access_and_rolls_back(self):
        from organism_lab.persistent_store import probe_signed_archive_config
        connect = MagicMock()
        conn = connect.return_value
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [("organism_lab_runtime", "organism_lab_runtime", "123", "456", False, False), (True,)]
        env = {"CANO_OWNER_PROOF_MODE":"required","CANO_OWNER_PROOF_KEYS_JSON":'{"organism_lab_runtime":"'+"ab"*32+'"}'}
        self.assertTrue(probe_signed_archive_config("postgresql://fixture", env, connect=connect))
        self.assertFalse(any("organism_lab_records" in c.args[0] for c in cur.execute.call_args_list))
        self.assertTrue(cur.execute.call_args.args[1][0].startswith("cano-config-probe-"))
        conn.rollback.assert_called_once()
        conn.close.assert_called_once()


class DiagnosticTests(unittest.TestCase):
    def test_role_and_missing_key_distinct(self):
        from organism_lab.persistent_store import _verify_signed_owner
        cur = MagicMock()
        env = {"CANO_OWNER_PROOF_MODE": "required"}
        cur.fetchone.return_value = ("other", "other", "12", "34", False, False)
        with self.assertRaisesRegex(PermissionError, "^role_rejected$"):
            _verify_signed_owner(cur, "probe", env)
        cur.fetchone.return_value = ("organism_lab_runtime", "organism_lab_runtime", "12", "34", False, False)
        with self.assertRaisesRegex(PermissionError, "^key_variable_missing$"):
            _verify_signed_owner(cur, "probe", env)

    def test_fixed_outcomes_and_cleanup(self):
        from organism_lab.persistent_store import diagnose_signed_archive_config
        connect = MagicMock()
        self.assertEqual(diagnose_signed_archive_config("db", {}, connect=connect), "mode_off")
        connect.assert_not_called()
        env = {"CANO_OWNER_PROOF_MODE": "required",
               "CANO_OWNER_PROOF_KEYS_JSON": '{"organism_lab_runtime":"' + "ab"*32 + '"}'}
        conn = connect.return_value
        cur = conn.cursor.return_value.__enter__.return_value
        for row, proof, expected in [
            (("other","other","1","2",False,False), None, "role_rejected"),
            (("organism_lab_runtime","organism_lab_runtime","1","2",False,False), (False,), "proof_rejected"),
            (("organism_lab_runtime","organism_lab_runtime","1","2",False,False), (True,), "proof_verified"),
        ]:
            cur.fetchone.side_effect = [row, proof]
            self.assertEqual(diagnose_signed_archive_config("db", env, connect=connect), expected)
        self.assertEqual(conn.rollback.call_count, 3)
        self.assertEqual(conn.close.call_count, 3)
        connect.side_effect = RuntimeError("PRIVATE secret")
        self.assertEqual(diagnose_signed_archive_config("db", env, connect=connect), "connection_or_verifier_error")


class CutoverReadinessTests(unittest.TestCase):
    def test_off_mode_is_not_modified_and_probe_is_attempted(self):
        import importlib.util
        from pathlib import Path
        path = Path(__file__).resolve().parents[2] / "bootstrap.py"
        spec = importlib.util.spec_from_file_location("lab_bootstrap_fixture", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        env = {"DATABASE_URL": "synthetic", "CANO_OWNER_PROOF_MODE": "off"}
        diagnose = MagicMock(return_value="proof_verified")
        self.assertEqual(module.probe_cutover_readiness(env, diagnose), "proof_verified")
        self.assertEqual(env["CANO_OWNER_PROOF_MODE"], "off")
        diagnose.assert_called_once_with("synthetic", {"DATABASE_URL": "synthetic", "CANO_OWNER_PROOF_MODE": "required"})
        diagnose.reset_mock()
        env["CANO_OWNER_PROOF_MODE"] = "required"
        self.assertEqual(module.probe_cutover_readiness(env, diagnose), "not_applicable")
        diagnose.assert_not_called()


class KeyConfigurationCauseTests(unittest.TestCase):
    def test_each_invalid_configuration_has_a_fixed_distinct_result(self):
        from organism_lab.persistent_store import diagnose_signed_archive_config
        cases = [
            (None, "key_variable_missing"),
            (" ", "key_variable_empty"),
            ("invalid JSON", "key_json_invalid"),
            ("[]", "key_json_not_object"),
            ('{}', "key_role_missing"),
            ('{"organism_lab_runtime":"synthetic-invalid"}', "key_length_invalid"),
            ('{"organism_lab_runtime":42}', "key_type_invalid"),
            ('{"organism_lab_runtime":"0x' + "ab"*32 + '"}', "key_hex_prefix_invalid"),
            ('{"organism_lab_runtime":"' + "zz"*32 + '"}', "key_character_invalid"),
        ]
        for raw, expected in cases:
            with self.subTest(expected=expected):
                env = {"CANO_OWNER_PROOF_MODE": "required"}
                if raw is not None:
                    env["CANO_OWNER_PROOF_KEYS_JSON"] = raw
                connect = MagicMock()
                conn = connect.return_value
                cur = conn.cursor.return_value.__enter__.return_value
                cur.fetchone.return_value = ("organism_lab_runtime", "organism_lab_runtime", "1", "2", False, False)
                self.assertEqual(diagnose_signed_archive_config("db", env, connect=connect), expected)
                self.assertEqual(cur.execute.call_count, 1)
                conn.rollback.assert_called_once()
                conn.close.assert_called_once()


class KeyWhitespaceTests(unittest.TestCase):
    def test_surrounding_whitespace_preserves_proof_bytes(self):
        import json
        from organism_lab.persistent_store import _verify_signed_owner
        proofs = []
        for value in ["ab"*32, " \t" + "ab"*32 + "\r\n"]:
            cur = MagicMock()
            cur.fetchone.side_effect = [
                ("organism_lab_runtime","organism_lab_runtime","1","2",False,False), (True,)]
            env = {"CANO_OWNER_PROOF_MODE":"required",
                   "CANO_OWNER_PROOF_KEYS_JSON":json.dumps({"organism_lab_runtime":value})}
            _verify_signed_owner(cur, "probe", env)
            proofs.append(cur.execute.call_args_list[1].args[1][1])
        self.assertEqual(proofs[0], proofs[1])


if __name__ == "__main__":
    unittest.main()
