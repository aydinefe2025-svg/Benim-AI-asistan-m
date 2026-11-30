# CANO Organism Lab — two actual local computation processes (experimental)

This module is deliberately separate from the **digital-organism lineage
simulations** and from production CANO. It bridges one practical gap: real
bounded OS-process execution of the 11 existing whitelisted task schemas,
with SQLite receipts that survive a process restart. It does **not** give the
simulated V4 lineage 8,000 independent executing bodies, general AI, unrestricted
self-replication, autonomous research, automatic background execution or a
biological organism. Source text review flags remain *caller-supplied metadata*.

## Running with an explicit local ledger

Create `jobs.json` in a new temporary folder (no production database):

```json
{"jobs":[
  {"type":"csv_mean","values":[2,4,6]},
  {"type":"unit_conversion","amount":1.75,"from":"kg","to":"g"},
  {"type":"json_nested_lookup","data":{"run":{"count":9}},"path":["run","count"]}
]}
```

Run from the repository root:

```bash
python -m organism_lab.verified_worker_pool \
  --input /path/to/jobs.json \
  --ledger /path/to/fresh_workers.sqlite3 \
  --workers 2
```

On Windows, use `py -3.12 -m organism_lab.verified_worker_pool ...`.

`run_pool` spawns **no more than two** child Python processes only during an
explicit call, processes **no more than 32** jobs in a **64 KiB** batch, then
closes and shuts down the process pool. A start barrier makes both workers do
a real first task when at least two unique pending tasks exist. The returned
`worker_pids` are the PIDs that actually produced results, not synthetic IDs.

Each task is still dispatched through existing `verified_task_runner.run_job`:
no arbitrary Python/scripts/shell or network. Jobs cannot be automatically
marked **verified**; results are only `computed_unverified` pending an external
truth oracle. Task inputs are not saved; result values and their hashes are
saved in the explicitly selected local SQLite file, so choose inputs/ledger
locations accordingly.

- Repeating an identical batch in the same source revision returns cached
  receipts without new computations. Repeated invalid requests stay rejected.
- Results bind to a checksum of the source files; a code revision invalidates
  the cache instead of silently accepting stale values.
- A crash before a receipt commit can cause a **repeated computation** after
  restart. The guarantee is idempotent **persistent receipts**, *not*
  exactly-once OS execution or safe arbitrary external side effects.
- An unknown or incompatible existing SQLite database is rejected without
  modifying it, and altered receipt contents fail a checksum check. This is an
  accidental-corruption check, not a signed external witness against attackers
  who can rewrite both data and checksums.
- The lock is SQLite's transaction lock; two **separately launched batches**
  can compute a repeated task concurrently but cannot create two receipts for
  the same (task, source) identity.

## Verification

```bash
python -m unittest organism_lab.tests.test_verified_worker_pool -v
python -m unittest organism_lab.tests.test_verified_worker_pool_real_tasks -v
python -m unittest discover -s organism_lab/tests -v
```

This is a bounded, task-oriented **engineering stepping stone** toward
functional workers. It demonstrates no cross-domain learning or heritable
improvement beyond the existing programmed task repertoire; those gates remain
open under issue #413. No production/Windows service or scheduler is changed.
