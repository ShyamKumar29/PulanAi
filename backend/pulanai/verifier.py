"""Deterministic verifier. Every figure in an answer carries a check; this module recomputes it from
the database through its own queries before the answer is shown. One mismatch withholds the answer."""
from __future__ import annotations

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

FILTERS = {"cdr": {"target", "other", "kind", "direction", "imei", "file_id"},
           "txn": {"account", "cp_account", "cp_phone", "mode", "ref", "file_id"}}
SUMMABLE = {"cdr": {"duration_s"}, "txn": {"debit", "credit"}}


def _where(table: str, where: dict):
    sql, params = ["case_id = %s"], []
    for k, v in where.items():
        if k in FILTERS[table]:
            sql.append(f"{k} = %s")
            params.append(v)
        elif k == "party" and table == "cdr":
            sql.append("(target = %s or other = %s)")
            params += [v, v]
        elif k == "hour_in" and table == "cdr":
            sql.append("extract(hour from ts)::int = any(%s)")
            params.append([int(h) for h in v])
        elif k == "day" and table == "cdr":
            sql.append("ts::date = %s")
            params.append(dt.date.fromisoformat(v))
        else:
            raise ValueError(f"filter '{k}' not allowed")
    return " and ".join(sql), params


def _minutes(seconds: float) -> Decimal:
    return (Decimal(int(seconds)) / 60).quantize(Decimal("0.1"), ROUND_HALF_UP)


def recompute(conn, case_id: int, chk: dict):
    op, table = chk["op"], chk.get("table")
    if table is not None and table not in FILTERS:
        raise ValueError(f"table '{table}' not allowed")
    if op == "count":
        return conn.execute(f"select count(*) v from {table} where case_id = %s and id = any(%s)",
                            (case_id, chk["ids"])).fetchone()["v"]
    if op == "sum":
        if chk["field"] not in SUMMABLE[table]:
            raise ValueError("field not allowed")
        return conn.execute(f"select coalesce(sum({chk['field']}), 0) v from {table} where case_id = %s and id = any(%s)",
                            (case_id, chk["ids"])).fetchone()["v"]
    if op == "agg":
        w, p = _where(table, chk.get("where", {}))
        agg = chk["agg"]
        if agg == "count":
            expr = "count(*)"
        elif agg.startswith("sum:") and agg[4:] in SUMMABLE[table]:
            expr = f"coalesce(sum({agg[4:]}), 0)"
        else:
            raise ValueError("aggregate not allowed")
        return conn.execute(f"select {expr} v from {table} where {w}", [case_id, *p]).fetchone()["v"]
    if op == "gap":          # minutes from the end of a call to a transaction
        k = conn.execute("select ts, duration_s from cdr where case_id = %s and id = %s", (case_id, chk["call"])).fetchone()
        t = conn.execute("select ts from txn where case_id = %s and id = %s", (case_id, chk["txn"])).fetchone()
        return _minutes((t["ts"] - k["ts"]).total_seconds() - k["duration_s"])
    if op == "between":      # minutes between two transactions
        a, b = (conn.execute("select ts from txn where case_id = %s and id = %s", (case_id, i)).fetchone()["ts"]
                for i in (chk["a"], chk["b"]))
        return _minutes((b - a).total_seconds())
    if op == "hits":         # occurrences in the cross-case index (this case or the named one)
        return conn.execute("select coalesce(sum(hits), 0) v from entities where case_id = %s and kind = %s and value = %s",
                            (chk.get("case_id", case_id), chk["kind"], chk["value"])).fetchone()["v"]
    raise ValueError(f"unknown check '{op}'")


def same(stated, got) -> bool:
    if isinstance(got, Decimal) or isinstance(stated, str):
        return Decimal(str(stated)) == Decimal(str(got))
    return stated == got


def verify(conn, case_id: int, figures: list[dict]) -> dict:
    details = []
    for f in figures:
        try:
            with conn.transaction():
                got = recompute(conn, case_id, f["check"])
            ok = same(f["raw"], got)
        except Exception as e:
            got, ok = f"error: {e}", False
        details.append({"label": f["label"], "stated": str(f["raw"]), "recomputed": str(got), "ok": ok})
    return {"checked": len(details), "passed": sum(d["ok"] for d in details), "details": details}
