# CANO PostgreSQL backup and isolated restore runbook

## Account-scoped encrypted portable export

The authenticated CANO cockpit offers an on-demand `.canoenc` export that bundles the
current owner's CANO colony, memory library, research tasks and drafts, and authorized
queue jobs with their audit events. The queue export omits the owner key and lease token.
The manifest records each section's availability, byte length, and SHA-256 digest; the
export is refused if one of the account stores is unavailable. This is a logical
owner-scoped export, not a raw Neon database dump, provider backup, scheduled backup,
or proof that every section can be restored automatically.

1. Open the authenticated CANO app and expand **CANO Komuta Merkezi → Taşınabilir şifreli yedek**.
2. Enter and confirm a unique passphrase of at least 12 characters. The app clears the
   password fields after preparation and never logs or stores the passphrase.
3. Download `cano-hesap-yedegi.canoenc`. Save it outside the Neon project and keep the
   passphrase separately. Losing the passphrase makes the archive unrecoverable.
4. On a trusted computer with the repository and dependencies installed, extract into a
   new private directory. The utility prompts interactively; the passphrase is not an
   argument and plaintext files are written only after authenticated decryption and all
   manifest checksum checks succeed:

   ```powershell
   py -m scripts.cano_secure_backup .\cano-hesap-yedegi.canoenc .\cano-yedek-acik
   ```

The extracted `cano-colony.json`, `memory-library.json`, and `research-tasks.json` use
the existing JSON import formats. `authorized-queue.json` is preserved for review; the
app does not automatically requeue archived work. Queue jobs must be checked and
explicitly re-entered before execution. The archive remains encrypted until the
operator intentionally extracts it, and extracted files contain private user data.

**Status:** An operator-only disaster-recovery utility; NOT an automatic production backup,
NOT a completed Render database backup and NOT proof of restored production data.

## Critical: identify the real CANO application source before export (10 November 2026)

An authenticated and restored archive is NOT proof that it contains the CANO
application's data. On 10 November a correctly authenticated Render PG18 archive
restored **zero** application tables; the actual app-data candidate is Neon
`benim-ai-persistence` / `assistant_pg` (nine tables observed separately).
Never use the empty Render database's receipt as an application recovery receipt.

**Do not assume every CANO component uses one URL.** Read the running app's
non-secret connection mapping with authorized owner access, independently for
`CANO_DATABASE_URL` / `DATABASE_URL`, `MEMORY_DATABASE_URL`, and
`AGENT_TASK_DATABASE_URL`. Confirm provider, server host and database
identity against what is actually running. Do not print or copy URL secrets
into command arguments, GitHub issues, logs or ChatGPT.

For application-data exports, use the **explicitly guarded profile**, not
the generic `backup` command alone. On the trusted owner host, securely set
these *non-secret expected identity pins* in the operator process environment:

- `CANO_BACKUP_EXPECTED_HOST`: the **exact** expected database server hostname,
  independently verified against the actual deployed app.
- `CANO_BACKUP_EXPECTED_DB`: the exact expected database name.
- `CANO_BACKUP_KEY_HEX`: a separately generated/retained 256-bit encryption
  key. **Never print it or put it in a script or issue.**
- Set the selected `--database-env` variable to the actual URL using a masked,
  private owner-side secret channel.

Then, only after correct identity mapping is established, run:

```powershell
py -m scripts.cano_encrypted_backup backup D:\Private-CANO-Backups --database-env DATABASE_URL --require-application-profile full
```

`full` enforces all **nine expected CANO public base tables** and at least
one populated table; it uses read-only `psql` inventory queries and aborts
*before creating the dump* if server/database pins, required tables, permissions,
or records do not match. The receipt includes a **preflight** result, not an
assertion that independent offsite storage or a restore has passed. The generic
backup command without this flag is for non-application PostgreSQL exports and
must NOT be used to certify CANO app-data recovery.

If CANO services are genuinely stored in *distinct* databases with scoped
credentials, back them up **separately**, using `colony`, `tasks`, or
`memory` as `--require-application-profile`, and test each resulting archive
and isolated restore independently. A scoped role may not have access to all
nine tables; this is a reason to use the correct role/profile, **not** to
silently bypass validation. Missing tables or zero visible records fail closed.

After exporting, independently authenticate a separate-provider ciphertext
copy and **retain its decryption key separately**. Restore to a fresh empty,
dedicated database and compare exact table inventories and record counts
for *every source*; a source with zero application rows does not satisfy
the owner's nonempty CANO recovery objective. This preflight alone cannot prove
the deployed runtime connection mapping, all owner scopes, an atomic snapshot
across multiple databases, or a successful data restore.

## Preconditions

- Install PostgreSQL client utilities `pg_dump`, `pg_restore` and `psql` at versions compatible with the PostgreSQL server.
- Execute on a trusted host that can connect to the database. Do not weaken the Render database firewall to run this tool.
- Keep secrets in the process environment, never in commands, repository, Notion or GitHub Actions logs.
- Keep backup archives in private encrypted storage. The archive and manifest are not safe to publish.
- Provide a destination inside a restricted directory. The tool refuses to overwrite an existing archive or manifest.

## Create and check a backup

Provide the connection string from a trusted local secret manager or already configured process environment:

```sh
python -m scripts.cano_pg_backup_manifest backup /secure/cano-2026-11-04.dump
python -m scripts.cano_pg_backup_manifest verify /secure/cano-2026-11-04.dump
```

The environment variable `CANO_BACKUP_DATABASE_URL` is required for the first command.
The utility parses the URL into libpq environment variables such as `PGHOST`,
`PGDATABASE`, and `PGPASSWORD`. `PGDATABASE` contains only the decoded database
name. Credentials stay out of command arguments and logs. Remote connections
require TLS. For a production export, configure `sslmode=verify-full` with the
appropriate CA on the trusted backup host.

The utility writes a custom-format PostgreSQL archive and a SHA-256 manifest.
An integrity and pg_restore catalog check succeeds before publication. No automatic
GitHub artifact upload, Notion upload, or third-party sync is performed.

## Isolated restore test

1. Provision a **separate empty database**, with a name ending in `_cano_restore_test`. Do not reuse a populated staging or application database even if it ends in that suffix.
2. Set `CANO_RESTORE_TEST_DATABASE_URL` to that test database's private connection URL.
3. Run:

```sh
python -m scripts.cano_pg_backup_manifest restore-test /secure/cano-2026-11-04.dump
```

Before running the write-capable `pg_restore`, the tool uses read-only `psql`
catalog queries against the chosen target to reject nonempty user schemas,
relations, routines and user-defined types. An unavailable `psql` client,
unreadable catalog or any nonzero/non-numeric result **aborts the restore**.
The target URL is parsed into sanitized libpq environment variables;
only a strictly validated, ordinary database name is passed as `pg_restore --dbname`.
PostgreSQL requires `--dbname` for a direct database restore; without it,
`PGDATABASE` alone does not select a restore destination. No passwords or
entire connection URL go into subprocess command arguments.
This check does not eliminate the time-of-check/time-of-use race if another
writer modifies the target after preflight: arrange exclusive access to the
isolated destination while testing recovery.

The tool refuses a production database URL or a target without the isolated suffix,
and never issues `--clean` or `--create`. A successful `pg_restore` process is
recorded as `restore_command_succeeded`, **not** as production recovery
or independently verified row-level readback. Inspect table contents and compare
source/restore counts before closing a recovery drill.

## Tested recovery scope

[PR #191](https://github.com/aydinefe2025-svg/Benim-AI-asistan-m/pull/191)
adds PostgreSQL 18 synthetic backup and restore coverage alongside PostgreSQL 17.
Production acceptance still requires a trusted host with database access, a
private encrypted destination, and an isolated restore with record readback.
Keep only the sanitized acceptance result and checksum in the operations log.

## Scope and remaining work

This backs up the **single selected PostgreSQL database**, not browser localStorage,
ephemeral SQLite, a second database with another URL, or GitHub/Notion research data.
Real scheduled off-site encrypted backups, owner login, credentials/access validation,
independently inspected row readback, and the Render free PostgreSQL expiration risk
must be addressed separately. No credentials or actual user data are present in tests.


## Signing registry recovery boundary

New ordinary PostgreSQL backup commands exclude data from `cano_context_proof.signing_key`, even when using encrypted output. The schema definition is retained; the receipt or manifest records the excluded table data. This is not a populated signing-key backup. Protected key recovery or fresh authorized provisioning must be validated separately before required signed-owner mode is enabled. Older archives must not be assumed to have this exclusion.
