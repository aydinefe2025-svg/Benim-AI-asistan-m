# CANO — V4 lineage labels connected to real bounded task processes (V5 bridge)

**Scope:** opt-in experimental research only. The existing V1/V2 calendar,
V3 energetics, V4 lineage checkpoint and CANO production environment are NOT
modified by this program. There is no continuously running daemon or automatic
birth. It does not establish biological life, autonomous agents, general-purpose
learning, or even 24 independently executing worker programs. The virtual IDs
are **provenance labels**; two real OS child processes perform the computations.

## What is actually new

- Three V4-advertised narrow capabilities become executable on the existing
  real OS worker pool: integer sorting, SHA-256 and a 5-input-bit affine GF(2)
  classifier learned from six full-rank *labeled* examples.
- `lineage_worker_bridge.py` loads a V4 incremental checkpoint **read-only**;
  checks a pinned external SHA-256 and complete ancestry/generation/status,
  ensuring dormant and forged virtual identities cannot receive work.
- Explicit assignments are limited to 32 tasks, two OS processes and a
  caller-named standalone SQLite receipt ledger. Inputs cannot be arbitrary
  scripts, network operations, or shell commands. Original V4 state stays fixed.
- Results distinguish the virtual lineage identifier, actual OS worker PID,
  whether a computation was new or returned from a durable cache, and whether
  a caller-provided expected value matches. **Caller-provided expected is not
  independent scientific verification.** The raw computed status remains
  `computed_unverified` in all cases.
- Code-versioned cache includes the new primitive implementation in its
  source SHA; changing code forces a re-computation instead of stale reuse.
- Optional output report is written using exclusive no-clobber hard-link
  publishing, re-read for byte equality and SHA-256 stamped.

## Reproduce with the original 8,001 virtual records

Extract the user's canonical `CANO_Digital_Worker_Lineage_V4_2026-11-24.zip` into a
**new isolated directory**. Preserve its `v4-batched-checkpoint.json` as read-only.
Its SHA-256 over canonical JSON contents (excluding checksum) is:

`9ae9d126cdde2f7bb8a94e9125739183de6e8ee4b9fe0c3cfc0eea20483a61db`

Create a JSON assignments file (the active virtual worker ID `7978` is in
this specific checkpoint):

```json
{"assignments":[
  {"virtual_id":7978,"job":{"type":"sha256_digest","text":"CANO proof"}},
  {"virtual_id":7979,"job":{"type":"sort_integer_batch","values":[4,-1,3]}}
]}
```

Run explicitly from repository root:

```bash
python -m organism_lab.lineage_worker_bridge \
  --lineage /isolated/v4-batched-checkpoint.json \
  --expect-checkpoint-sha256 9ae9d126cdde2f7bb8a94e9125739183de6e8ee4b9fe0c3cfc0eea20483a61db \
  --assignments /isolated/assignments.json \
  --ledger /isolated/real-worker-receipts.sqlite3 \
  --receipt-out /isolated/new-bridge-evidence.json --workers 2
```

Do not substitute the canonical `genome-state.json` or a CANO application
SQLite database as ledger. Repeating with the same assignments *and a new*
`--receipt-out` path reuses existing SQLite receipts and performs no new tasks.
The input V4 checkpoint is never rewritten; original V4 dormant records do
not execute. A prior report cannot be overwritten.

## Verification / acceptance

`python -m unittest organism_lab.tests.test_lineage_worker_bridge -v`

Original V4 checkpoint local readback: `births_admitted=8000`, `active=24`,
`dormant=7977`, checksum matches. Isolated Linux proof: 12 real tasks computed
by 2 distinct child PIDs, 12 caller assertion matches, then 12 durable receipts
reused without computation, 0 source checkpoint edits. The 12 tasks cover
all three V4 functions; all functionality remains narrow and predefined.

Release acceptance additionally requires independent GitHub Python 3.11/3.12,
Windows actual-process, Core and Public Research CI. Neither CI nor the bridge
is proof of spontaneous mutation generating new capabilities.
