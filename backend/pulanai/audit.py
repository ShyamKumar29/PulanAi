"""Append-only, hash-chained audit log (FR-13).

Each entry's hash covers the previous entry's hash, so editing or deleting any past
entry breaks every hash after it. The database trigger in db.SCHEMA also refuses
UPDATE, DELETE and TRUNCATE on the table.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json

from psycopg.types.json import Jsonb

GENESIS = "0" * 64


def _ts(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).isoformat(timespec="microseconds")


def _digest(prev: str, seq: int, ts: str, username, role, action: str, case_id, detail: dict) -> str:
    body = json.dumps([seq, ts, username, role, action, case_id, detail],
                      sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()


def log(conn, user: dict | None, action: str, case_id: int | None = None, **detail) -> int:
    """Append one entry inside the caller's transaction. Detail values must be JSON-safe (no floats)."""
    conn.execute("select pg_advisory_xact_lock(4122026)")
    last = conn.execute("select seq, hash from audit_log order by seq desc limit 1").fetchone()
    seq = last["seq"] + 1 if last else 1
    prev = last["hash"] if last else GENESIS
    now = dt.datetime.now(dt.timezone.utc)
    uid, uname, role = (user["id"], user["username"], user["role"]) if user else (None, "system", "system")
    detail = json.loads(json.dumps(detail, ensure_ascii=False, default=str))
    h = _digest(prev, seq, _ts(now), uname, role, action, case_id, detail)
    conn.execute(
        "insert into audit_log (seq, ts, user_id, username, role, action, case_id, detail, prev_hash, hash)"
        " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (seq, now, uid, uname, role, action, case_id, Jsonb(detail), prev, h))
    return seq


def verify(conn) -> dict:
    """Recompute the whole chain. Returns the first broken entry, if any."""
    prev, n = GENESIS, 0
    for r in conn.execute("select * from audit_log order by seq"):
        n += 1
        if r["prev_hash"] != prev:
            return {"ok": False, "entries": n, "broken_at": r["seq"], "reason": "link to previous entry does not match"}
        if _digest(prev, r["seq"], _ts(r["ts"]), r["username"], r["role"], r["action"], r["case_id"], r["detail"]) != r["hash"]:
            return {"ok": False, "entries": n, "broken_at": r["seq"], "reason": "entry content does not match its hash"}
        prev = r["hash"]
    return {"ok": True, "entries": n, "head": prev}


def head(conn) -> dict:
    r = conn.execute("select seq, hash from audit_log order by seq desc limit 1").fetchone()
    return {"entries": r["seq"] if r else 0, "head": r["hash"] if r else GENESIS}
