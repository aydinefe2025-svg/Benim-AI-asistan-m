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

if __name__=="__main__":
    unittest.main()

