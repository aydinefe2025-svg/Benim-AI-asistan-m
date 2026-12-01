from copy import deepcopy
from datetime import datetime, timedelta, timezone
import unittest

from scripts.cano_release_approval_binding import verify_operator_approval


class ReleaseApprovalBindingTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
        self.receipt = {
            'job_id': '11111111-2222-4333-8444-555555555555',
            'expected_status': 'ci_verified', 'expected_attempts': 1,
            'expected_branch': 'cano/owner-job-11111111-2222-4333-8444-555555555555',
            'expected_pr_url': 'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/123',
            'expected_head': 'a' * 40,
            'expected_ci_url': 'https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/actions/runs/456',
            'expected_deploy_id': None, 'expected_finished_at': None,
            'deploy_id': 'dep-abcdefghijklmnopqrst', 'live_sha': 'b' * 40,
            'merge_sha': 'c' * 40, 'finished_at': '2026-12-01T19:59:00Z',
            'write_authorized': False,
        }
        self.comment = {
            'id': 12345, 'user': {'id': 987},
            'issue_url': 'https://api.github.com/repos/aydinefe2025-svg/Benim-AI-asistan-m/issues/95',
            'created_at': '2026-12-01T19:59:30Z',
            'updated_at': '2026-12-01T19:59:30Z',
            'body': 'CANO_RELEASE_APPROVE_V1\n' + '\n'.join(
                key + '=' + str(self.receipt[key]) for key in (
                    'job_id', 'expected_pr_url', 'expected_head', 'expected_ci_url',
                    'merge_sha', 'live_sha', 'deploy_id', 'finished_at')),
        }

    def check(self, receipt=None, comment=None, operator=987, now=None):
        return verify_operator_approval(
            self.receipt if receipt is None else receipt,
            self.comment if comment is None else comment, operator, now or self.now)

    def test_fresh_exact_approval_matches(self):
        self.assertIs(self.check(), True)

    def test_same_job_worker_branch_only(self):
        branch = 'cano-autodev-' + self.receipt['job_id'].replace('-', '')
        self.assertTrue(self.check(receipt=dict(self.receipt, expected_branch=branch)))
        self.assertFalse(self.check(receipt=dict(self.receipt, expected_branch='cano-autodev-' + 'f' * 32)))
        self.assertFalse(self.check(receipt=dict(self.receipt, expected_branch=branch + '-other')))

    def test_wrong_operator_and_wrong_issue_fail_closed(self):
        self.assertFalse(self.check(operator=988))
        changed = deepcopy(self.comment)
        changed['issue_url'] += '/wrong'
        self.assertFalse(self.check(comment=changed))

    def test_each_receipt_field_is_bound(self):
        for key in ('job_id', 'expected_pr_url', 'expected_head', 'expected_ci_url',
                    'merge_sha', 'live_sha', 'deploy_id', 'finished_at'):
            with self.subTest(key=key):
                changed = dict(self.receipt)
                changed[key] += 'x'
                self.assertFalse(self.check(receipt=changed))

    def test_expired_edited_future_and_predeploy_approval_rejected(self):
        self.assertFalse(self.check(now=self.now + timedelta(minutes=6)))
        for created, updated in [('2026-12-01T19:59:30Z', '2026-12-01T19:59:40Z'),
                                 ('2026-12-01T20:01:00Z', '2026-12-01T20:01:00Z'),
                                 ('2026-12-01T19:58:30Z', '2026-12-01T19:58:30Z')]:
            with self.subTest(created=created, updated=updated):
                changed = dict(self.comment, created_at=created, updated_at=updated)
                self.assertFalse(self.check(comment=changed))

    def test_completed_job_or_write_authority_rejected(self):
        for fields in ({'expected_status': 'deployed'}, {'expected_attempts': 2},
                       {'expected_deploy_id': self.receipt['deploy_id']},
                       {'expected_finished_at': self.receipt['finished_at']},
                       {'write_authorized': True}, {'expected_branch': 'main'}):
            self.assertFalse(self.check(receipt=dict(self.receipt, **fields)))

    def test_noncanonical_comment_rejected(self):
        for body in (self.comment['body'] + '\nextra', self.comment['body'].lower(), 'approved'):
            self.assertFalse(self.check(comment=dict(self.comment, body=body)))


    def test_timestamp_precision_never_silently_truncates(self):
        comment = dict(self.comment, created_at='2026-12-01T19:59:30.123456Z',
                       updated_at='2026-12-01T19:59:30.123456Z')
        self.assertTrue(self.check(comment=comment))
        for created, updated in (
            ('2026-12-01T19:59:30.1234561Z', '2026-12-01T19:59:30.1234562Z'),
            ('2026-12-01T20:00:00.0000001Z', '2026-12-01T20:00:00.0000001Z'),
        ):
            with self.subTest(created=created, updated=updated):
                self.assertFalse(self.check(comment=dict(comment, created_at=created, updated_at=updated)))
        receipt = dict(self.receipt, finished_at='2026-12-01T19:59:30.1234569Z')
        earlier = dict(comment, created_at='2026-12-01T19:59:30.1234561Z',
                       updated_at='2026-12-01T19:59:30.1234561Z',
                       body=comment['body'].replace(self.receipt['finished_at'], receipt['finished_at']))
        self.assertFalse(self.check(receipt=receipt, comment=earlier))


if __name__ == '__main__':
    unittest.main()
