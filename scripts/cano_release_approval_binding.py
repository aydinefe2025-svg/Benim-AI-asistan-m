"""Read-only operator-approval binding candidate; never grants write authority.

Callers must obtain the receipt and comment from trusted, fresh provider reads
and configure the operator identity independently. This does not establish
OIDC owner binding, consume an approval, or authorize database changes.
"""
from datetime import datetime, timedelta, timezone
import re
from uuid import UUID

REPO = 'aydinefe2025-svg/Benim-AI-asistan-m'
FIELDS = ('job_id', 'expected_pr_url', 'expected_head', 'expected_ci_url',
          'merge_sha', 'live_sha', 'deploy_id', 'finished_at')


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(
            r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z', value):
        raise ValueError('invalid UTC timestamp')
    return datetime.fromisoformat(value[:-1] + '+00:00')


def verify_operator_approval(receipt, comment, operator_id, now):
    """Match one immutable, fresh comment to one read-only release receipt."""
    if not isinstance(receipt, dict) or not isinstance(comment, dict):
        return False
    if type(operator_id) is not int or operator_id <= 0:
        return False
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        return False
    try:
        jid = receipt['job_id']
        if str(UUID(jid)) != jid:
            return False
        if (receipt['expected_status'] != 'ci_verified'
                or type(receipt['expected_attempts']) is not int
                or receipt['expected_attempts'] != 1
                or receipt['expected_branch'] not in ('cano/owner-job-' + jid,
                                                       'cano-autodev-' + jid.replace('-', ''))
                or receipt['expected_deploy_id'] is not None
                or receipt['expected_finished_at'] is not None
                or receipt['write_authorized'] is not False):
            return False
        patterns = {
            'expected_pr_url': rf'https://github\.com/{REPO}/pull/[1-9][0-9]*',
            'expected_ci_url': rf'https://github\.com/{REPO}/actions/runs/[1-9][0-9]*',
            'expected_head': r'[a-f0-9]{40}', 'merge_sha': r'[a-f0-9]{40}',
            'live_sha': r'[a-f0-9]{40}', 'deploy_id': r'dep-[a-z0-9]{12,32}',
        }
        if any(not re.fullmatch(pattern, receipt[key]) for key, pattern in patterns.items()):
            return False
        if (type(comment['id']) is not int or comment['id'] <= 0
                or type(comment['user']['id']) is not int
                or comment['user']['id'] != operator_id
                or comment['issue_url'] != f'https://api.github.com/repos/{REPO}/issues/95'):
            return False
        deployed = _utc(receipt['finished_at'])
        created = _utc(comment['created_at'])
        updated = _utc(comment['updated_at'])
        if not (deployed <= created == updated <= now.astimezone(timezone.utc)):
            return False
        if now - created > timedelta(minutes=5):
            return False
        expected = 'CANO_RELEASE_APPROVE_V1\n' + '\n'.join(
            key + '=' + receipt[key] for key in FIELDS)
        return comment['body'] == expected
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return False
