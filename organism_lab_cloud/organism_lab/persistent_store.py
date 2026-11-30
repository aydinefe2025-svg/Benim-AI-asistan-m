"""Tenant-scoped Postgres archive for the hosted Organism Lab.

The database schema is managed by reviewed migrations; this module never runs DDL.
Only an authenticated OIDC issuer/subject pair can be converted to an owner key.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import gzip
import tarfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath


class PersistenceNotConfigured(RuntimeError):
    pass


class PersistenceConflict(RuntimeError):
    pass


def _field(user, name):
    if isinstance(user, dict):
        return user.get(name)
    try:
        return getattr(user, name)
    except (AttributeError, KeyError):
        return None


def authenticated_owner_key(user, *, allowed_email: str, secret: str) -> str:
    """Return a stable opaque tenant ID only for the configured verified owner."""
    if _field(user, "is_logged_in") is not True:
        raise PermissionError("Authentication required")
    email = _field(user, "email")
    verified = _field(user, "email_verified")
    issuer, subject = _field(user, "iss"), _field(user, "sub")
    if (not isinstance(email, str) or not isinstance(allowed_email, str)
            or email.casefold().strip() != allowed_email.casefold().strip()
            or verified not in (True, "true", "True")
            or not isinstance(issuer, str) or not issuer.startswith("https://")
            or not isinstance(subject, str) or not subject
            or not isinstance(secret, str) or len(secret.encode("utf-8")) < 32):
        raise PermissionError("Verified owner identity is required")
    message = (issuer + "\0" + subject).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def pack_directory(root: str | Path, *, max_file_bytes=16 * 1024 * 1024,
                   max_total_bytes=64 * 1024 * 1024) -> bytes:
    """Create a deterministic, bounded archive of regular app data files."""
    root = Path(root).resolve()
    buffer = io.BytesIO()
    total = 0
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for path in sorted(root.rglob("*")):
                if path.is_symlink() or not path.is_file() or path.name.endswith(("-wal", "-shm")):
                    continue
                resolved = path.resolve()
                if root not in resolved.parents:
                    raise ValueError("Archive path escapes the user directory")
                size = path.stat().st_size
                total += size
                if size > max_file_bytes or total > max_total_bytes:
                    raise ValueError("Archive size limit exceeded")
                relative = path.relative_to(root).as_posix()
                info = tarfile.TarInfo(relative)
                info.size = size
                info.mtime = 0
                info.mode = 0o600
                with path.open("rb") as source:
                    archive.addfile(info, source)
    result = buffer.getvalue()
    if len(result) > max_total_bytes:
        raise ValueError("Compressed archive size limit exceeded")
    return result


def unpack_directory(data: bytes, root: str | Path, *, max_file_bytes=16 * 1024 * 1024,
                     max_total_bytes=64 * 1024 * 1024) -> None:
    """Restore only bounded regular files; reject traversal and links."""
    if not isinstance(data, bytes) or len(data) > max_total_bytes:
        raise ValueError("Invalid archive size")
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        members = archive.getmembers()
        total = 0
        for member in members:
            relative = PurePosixPath(member.name)
            if (relative.is_absolute() or not relative.parts or ".." in relative.parts
                    or not member.isfile() or member.issym() or member.islnk()):
                raise ValueError("Unsafe archive member")
            total += member.size
            if member.size > max_file_bytes or total > max_total_bytes:
                raise ValueError("Archive size limit exceeded")
        for member in members:
            target = (root / Path(*PurePosixPath(member.name).parts)).resolve()
            if root not in target.parents:
                raise ValueError("Archive path escapes the user directory")
            source = archive.extractfile(member)
            if source is None:
                raise ValueError("Invalid archive member")
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + ".restore-tmp")
            with temporary.open("wb") as output:
                output.write(source.read(max_file_bytes + 1))
            temporary.replace(target)


def _verify_signed_owner(cur, scope, environment):
    """Verify the transaction proof using the existing role-specific registry."""
    if environment.get("CANO_OWNER_PROOF_MODE", "off") != "required":
        raise PermissionError("mode_invalid")
    cur.execute("SELECT current_user::text,session_user::text,pg_current_xact_id()::text,pg_backend_pid()::text,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
    row = cur.fetchone()
    try:
        role, login, xid, pid, superuser, bypass = row
        if (role != "organism_lab_runtime" or login != role
                or superuser or bypass
                or not re.fullmatch(r"[0-9]+", str(xid))
                or not re.fullmatch(r"[0-9]+", str(pid))):
            raise ValueError
    except (ValueError, TypeError):
        raise PermissionError("role_rejected") from None
    raw = environment.get("CANO_OWNER_PROOF_KEYS_JSON")
    if raw is None:
        raise PermissionError("key_variable_missing")
    if not isinstance(raw, str) or not raw.strip():
        raise PermissionError("key_variable_empty")
    try:
        keys = json.loads(raw)
    except (ValueError, TypeError):
        raise PermissionError("key_json_invalid") from None
    if not isinstance(keys, dict):
        raise PermissionError("key_json_not_object")
    if role not in keys:
        raise PermissionError("key_role_missing")
    key = keys[role]
    if not isinstance(key, str):
        raise PermissionError("key_type_invalid")
    # Ignore only surrounding ASCII whitespace; never alter key bytes.
    key = key.strip(" \t\r\n")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        if key.startswith(("0x", "0X")):
            raise PermissionError("key_hex_prefix_invalid")
        if len(key) != 64:
            raise PermissionError("key_length_invalid")
        raise PermissionError("key_character_invalid")
    secret = bytes.fromhex(key)
    proof = hmac.new(secret, f"{role}:{scope}:{xid}:{pid}".encode("utf-8"), hashlib.sha256).hexdigest()
    cur.execute("SELECT set_config('cano.owner_key', %s, true), set_config('cano.owner_proof', %s, true)", (scope, proof))
    cur.execute("SELECT cano_context_proof.verified_owner() = %s", (scope,))
    if cur.fetchone() != (True,):
        raise PermissionError("proof_rejected")



class PostgresArchive:
    """A single-owner, compare-and-swap archive using the reviewed table."""
    COLLECTION = "simulation"
    RECORD_ID = "filesystem_snapshot_v1"

    def __init__(self, owner_key: str, database_url: str | None = None, *, connect=None):
        if not re.fullmatch(r"[0-9a-f]{64}", owner_key or ""):
            raise ValueError("Invalid owner key")
        self.owner_key = owner_key
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        if not self.database_url:
            raise PersistenceNotConfigured("DATABASE_URL is required")
        if connect is None:
            import psycopg
            connect = psycopg.connect
        self._connect = connect

    @contextmanager
    def _connection(self):
        """Set the transaction-local RLS identity before any archive query."""
        with self._connect(self.database_url, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                if os.environ.get("CANO_OWNER_PROOF_MODE", "off") != "off":
                    _verify_signed_owner(cur, self.owner_key, os.environ)
                cur.execute("SELECT set_config('organism.owner_key', %s, true)",
                            (self.owner_key,))
            yield conn

    def check(self):
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM public.organism_lab_records LIMIT 0")

    def load(self):
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("""SELECT payload FROM public.organism_lab_records
                WHERE owner_key=%s AND collection=%s AND record_id=%s""",
                (self.owner_key, self.COLLECTION, self.RECORD_ID))
            row = cur.fetchone()
        if row is None:
            return None, None
        payload = json.loads(row[0]) if isinstance(row[0], str) else row[0]
        raw = base64.b64decode(payload["data_b64"], validate=True)
        digest = hashlib.sha256(raw).hexdigest()
        if not hmac.compare_digest(digest, payload.get("sha256", "")):
            raise ValueError("Archive integrity check failed")
        return raw, digest

    def save(self, data: bytes, *, expected_digest: str | None) -> str:
        digest = hashlib.sha256(data).hexdigest()
        payload = json.dumps({"format": 1, "sha256": digest,
                              "data_b64": base64.b64encode(data).decode("ascii")},
                             separators=(",", ":"))
        with self._connection() as conn, conn.cursor() as cur:
            if expected_digest is None:
                cur.execute("""INSERT INTO public.organism_lab_records
                    (owner_key, collection, record_id, payload)
                    VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING
                    RETURNING record_id""",
                    (self.owner_key, self.COLLECTION, self.RECORD_ID, payload))
            else:
                cur.execute("""INSERT INTO public.organism_lab_records
                    (owner_key, collection, record_id, payload)
                    VALUES (%s,%s,%s,%s::jsonb)
                    ON CONFLICT (owner_key, collection, record_id) DO UPDATE
                    SET payload=EXCLUDED.payload, updated_at=now()
                    WHERE public.organism_lab_records.payload->>'sha256'=%s
                    RETURNING record_id""",
                    (self.owner_key, self.COLLECTION, self.RECORD_ID, payload, expected_digest))
            if cur.fetchone() is None:
                raise PersistenceConflict("A newer archive exists; this save was not applied")
        return digest


def snapshot_json(data: bytes) -> dict:
    """Return a download-safe envelope without exposing database credentials."""
    return {"format": 1, "sha256": hashlib.sha256(data).hexdigest(),
            "data_b64": base64.b64encode(data).decode("ascii")}


def restore_snapshot_json(value: dict, root: str | Path) -> None:
    if not isinstance(value, dict) or value.get("format") != 1:
        raise ValueError("Unsupported backup format")
    data = base64.b64decode(value.get("data_b64", ""), validate=True)
    digest = hashlib.sha256(data).hexdigest()
    if not hmac.compare_digest(digest, value.get("sha256", "")):
        raise ValueError("Backup integrity check failed")
    unpack_directory(data, root)




def diagnose_signed_archive_config(database_url, environment, *, connect=None):
    """Return only a fixed outcome code, never database or key material."""
    mode = environment.get("CANO_OWNER_PROOF_MODE", "off")
    if mode == "off":
        return "mode_off"
    if mode != "required":
        return "mode_invalid"
    if not database_url:
        return "database_unconfigured"
    from uuid import uuid4
    conn = None
    result = "probe_failed"
    try:
        if connect is None:
            import psycopg
            connect = psycopg.connect
        conn = connect(database_url, connect_timeout=8)
        with conn.cursor() as cur:
            _verify_signed_owner(cur, "cano-config-probe-" + uuid4().hex, environment)
        result = "proof_verified"
    except PermissionError as exc:
        code = str(exc)
        if code in {"role_rejected", "key_variable_missing", "key_variable_empty", "key_json_invalid", "key_json_not_object", "key_role_missing", "key_type_invalid", "key_hex_prefix_invalid", "key_length_invalid", "key_character_invalid", "proof_rejected", "mode_invalid"}:
            result = code
    except Exception:
        result = "connection_or_verifier_error"
    finally:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                result = "cleanup_failed"
            try:
                conn.close()
            except Exception:
                result = "cleanup_failed"
    return result


def probe_signed_archive_config(database_url, environment, *, connect=None):
    """Preserve the existing boolean interface."""
    return diagnose_signed_archive_config(database_url, environment, connect=connect) == "proof_verified"
