# CANO: local review audit without a model

Run from the repository root, using an authorized local SQLite copy and a private local directory for the separate journal:

```text
python -m scripts.cano_offline_review --source-db colony-copy.sqlite --journal audit.sqlite --scope MY_LOCAL_OWNER --agent YOUR_AGENT_ID --job review-001
```

Supply the exact same job, scope and agent to resume. For a deliberate interruption add `--max-steps 1` the first time. For a fresh audit of changed data choose a new job ID.

The audit executes CANO's existing pending/accepted lesson readers, records only identifiers, never changes the source database and never invokes a model. It does not approve lessons, train models, serve requests remotely or change the hosting configuration. Scope is bound by the local operator, not accepted from a model or exposed as a remote authentication mechanism. Each step reads current records at its execution time; the two pages are not one transactional snapshot. Supported input is a local CANO SQLite database copy; PostgreSQL and hosted job control are not part of this command.
