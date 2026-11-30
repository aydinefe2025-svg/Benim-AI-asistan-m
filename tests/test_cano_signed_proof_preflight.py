import unittest
from unittest.mock import MagicMock
from core import cano_runtime_db_preflight as preflight

class SignedProofPreflightTests(unittest.TestCase):
    def test_mode_off_never_connects(self):
        connect = MagicMock()
        self.assertEqual(preflight.preflight_signed_owner_proof("postgresql://synthetic", {"CANO_OWNER_PROOF_MODE":"off"}, connect=connect), {"ok":False,"reason":"proof_not_required"})
        connect.assert_not_called()

    def test_required_proof_checks_real_database_verifier_and_rollback(self):
        connect = MagicMock()
        conn = connect.return_value
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [
            ("agent_task_app", "agent_task_app", False, False),
            ("agent_task_app", "1234", "5678"),
            (True,),
        ]
        env = {"CANO_OWNER_PROOF_MODE":"required", "CANO_OWNER_PROOF_KEYS_JSON":'{"agent_task_app":"'+ "ab"*32 +'"}'}
        result = preflight.preflight_signed_owner_proof("postgresql://synthetic", env, connect=connect)
        self.assertEqual(result, {"ok":True,"reason":"proof_verified"})
        self.assertTrue(any("verified_owner()" in c.args[0] for c in cur.execute.call_args_list))
        conn.rollback.assert_called_once()
        conn.close.assert_called_once()

    def test_wrong_proof_fails_without_leaking_exception_or_key(self):
        connect = MagicMock()
        conn = connect.return_value
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [("agent_task_app","agent_task_app",False,False),("agent_task_app","1234","5678"),(False,)]
        env = {"CANO_OWNER_PROOF_MODE":"required","CANO_OWNER_PROOF_KEYS_JSON":'{"agent_task_app":"'+ "ab"*32 +'"}'}
        self.assertEqual(preflight.preflight_signed_owner_proof("postgresql://synthetic",env,connect=connect),{"ok":False,"reason":"proof_rejected"})
        conn.rollback.assert_called_once()
        conn.close.assert_called_once()

    def test_privileged_role_rejected_before_signing(self):
        connect = MagicMock()
        conn = connect.return_value
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value=("assistant_owner","assistant_owner",False,True)
        self.assertEqual(preflight.preflight_signed_owner_proof("postgresql://synthetic",{"CANO_OWNER_PROOF_MODE":"required"},connect=connect),{"ok":False,"reason":"role_rejected"})
        self.assertEqual(cur.execute.call_count,1)

if __name__ == "__main__":
    unittest.main()

