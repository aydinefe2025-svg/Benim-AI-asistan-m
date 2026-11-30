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


if __name__ == "__main__":
    unittest.main()
