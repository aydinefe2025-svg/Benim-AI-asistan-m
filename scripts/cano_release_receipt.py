"""Read-only witness for one already-published bounded CANO owner job.

Inputs must come from fresh authenticated provider reads, not user/model claims.
This does not authorize a database write, prove runtime login, or grant a role.
"""
from datetime import datetime
import re
from uuid import UUID

REPO = 'aydinefe2025-svg/Benim-AI-asistan-m'
SERVICE = 'srv-dbiulm8473hc73amkjtg'
SOURCE = 'core/cano_development_status.py'
TESTS = frozenset({'tests/test_cano_owner_code_progress.py',
                   'tests/test_cano_code_job_receipt_links.py'})
WORKFLOWS = frozenset({'Core tests', 'Public research checks',
                       'CANO bounded self-release eligibility (read-only)'})
SHA = re.compile(r'[a-f0-9]{40}\Z')


def verify_release_receipt(job, pr, runs, deploy, ancestry, files):
    """Return a read-only, CAS-bound proposed receipt or None on mismatch."""
    if not all(isinstance(x, dict) for x in (job, pr, deploy, ancestry)):
        return None
    if not isinstance(runs, list) or not isinstance(files, list):
        return None
    try:
        jid = job['id']
        if str(UUID(jid)) != jid:
            return None
        branch = job['branch_name']
        if branch not in ('cano/owner-job-' + jid, 'cano-autodev-' + jid.replace('-', '')):
            return None
        number = pr['number']
        if type(number) is not int or number <= 0:
            return None
        if (job['status'] != 'ci_verified' or type(job['attempts']) is not int
                or job['attempts'] != 1 or job['deploy_id'] is not None
                or job['finished_at'] is not None or job['branch_name'] != branch
                or job['pr_url'] != f'https://github.com/{REPO}/pull/{number}'):
            return None
        head, merged, live = pr['head_sha'], pr['merge_commit_sha'], deploy['commit_sha']
        if not all(isinstance(s, str) and SHA.fullmatch(s) for s in (head, merged, live)):
            return None
        if (pr['merged'] is not True or pr['base'] != 'main' or pr['head'] != branch
                or pr['head_repo_full_name'] != REPO or job['commit_sha'] != head):
            return None
        # Caller supplies one independently selected successful witness per workflow.
        if len(runs) != len(WORKFLOWS):
            return None
        if any(not isinstance(r, dict) for r in runs):
            return None
        if {r['name'] for r in runs} != WORKFLOWS:
            return None
        if any(type(r['id']) is not int or r['id'] <= 0 or r['head_sha'] != head
               or r['status'] != 'completed' or r['conclusion'] != 'success' for r in runs):
            return None
        if len({r['id'] for r in runs}) != len(runs):
            return None
        core_id = next(r['id'] for r in runs if r['name'] == 'Core tests')
        if job['ci_run_url'] != f'https://github.com/{REPO}/actions/runs/{core_id}':
            return None
        if (deploy['service_id'] != SERVICE or deploy['status'] != 'live'
                or not isinstance(deploy['id'], str)
                or not re.fullmatch(r'dep-[a-z0-9]+', deploy['id'])):
            return None
        finished = deploy['finished_at']
        if (not isinstance(finished, str) or not re.fullmatch(
                r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z', finished)):
            return None
        datetime.fromisoformat(finished[:-1] + '+00:00')
        if (ancestry['base_sha'] != merged or ancestry['head_sha'] != live
                or ancestry['merge_base_sha'] != merged or type(ancestry['behind_by']) is not int
                or ancestry['behind_by'] != 0
                or ancestry['status'] != ('identical' if merged == live else 'ahead')):
            return None
        if (type(pr.get('changed_files')) is not int
                or pr['changed_files'] != len(files)):
            return None
        if not 2 <= len(files) <= 3 or any(not isinstance(f, dict) for f in files):
            return None
        paths = {f['path'] for f in files}
        if len(paths) != len(files) or SOURCE not in paths or not paths.intersection(TESTS):
            return None
        if not paths.issubset({SOURCE, *TESTS}):
            return None
        if any(f['status'] != 'modified' or not isinstance(f['pr_blob'], str)
               or not SHA.fullmatch(f['pr_blob']) or f['live_blob'] != f['pr_blob'] for f in files):
            return None
        return {'job_id': jid, 'expected_status': 'ci_verified', 'expected_attempts': 1,
                'expected_branch': branch, 'expected_pr_url': job['pr_url'],
                'expected_head': head, 'expected_ci_url': job['ci_run_url'],
                'expected_deploy_id': None, 'expected_finished_at': None,
                'deploy_id': deploy['id'], 'finished_at': finished, 'live_sha': live,
                'merge_sha': merged, 'write_authorized': False}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
