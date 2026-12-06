"""Read CDR and bank-statement files read-only, find the header under any metadata lines,
validate every row and keep its source row number (FR-5 provenance)."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import re
import time
from collections import Counter
from decimal import Decimal, InvalidOperation
from itertools import chain, islice
from pathlib import Path

from openpyxl import load_workbook
from psycopg.types.json import Jsonb

CDR_COLS = {
    "a_party": ["calling number", "calling no", "a party", "a party number", "a party no"],
    "target": ["target no", "target number", "msisdn"],
    "b_party": ["called number", "called no", "b party no", "b party number", "b party", "other party"],
    "datetime": ["date & time", "date and time", "date time", "call start time", "start time"],
    "date": ["call date", "date"],
    "time": ["call time", "time"],
    "duration": ["duration(sec)", "duration (sec)", "duration(s)", "dur(s)", "duration", "call duration"],
    "type": ["call type", "type", "service type"],
    "imei": ["imei", "imei no"],
    "imsi": ["imsi", "imsi no"],
    "cell_id": ["first cell id", "cell global id", "cell id", "cgi", "first cgi"],
    "cell_addr": ["first cell address", "site address", "cell address", "first cell location", "location"],
}
BANK_COLS = {
    "date": ["txn date", "tran date", "transaction date", "date", "value date"],
    "desc": ["description", "particulars", "narration", "remarks", "transaction details"],
    "ref": ["ref no./cheque no.", "ref no/cheque no", "chq/ref no", "chq no", "cheque no", "ref no", "reference no"],
    "debit": ["debit", "withdrawals", "withdrawal", "withdrawal amt", "debit amount", "dr"],
    "credit": ["credit", "deposits", "deposit", "deposit amt", "credit amount", "cr"],
    "balance": ["balance", "closing balance", "running balance"],
}
TYPE_MAP = {
    "moc": ("call", "out"), "mtc": ("call", "in"), "smsmo": ("sms", "out"), "smsmt": ("sms", "in"),
    "cfw": ("fwd", "out"), "outgoing": ("call", "out"), "incoming": ("call", "in"),
    "sms out": ("sms", "out"), "sms in": ("sms", "in"), "sms-mo": ("sms", "out"), "sms-mt": ("sms", "in"),
    "call fwd": ("fwd", "out"), "call forward": ("fwd", "out"), "voice out": ("call", "out"),
    "voice in": ("call", "in"), "out": ("call", "out"), "in": ("call", "in"),
}
DT_FORMATS = ("%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M",
              "%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d")
META_PATTERNS = {
    "target": r"(?:target\s*(?:number|no)|msisdn)\D{0,6}(\d{10})",
    "account": r"account\s*no\.?\s*:?\s*(\d{9,18})",
    "holder": r"account\s*(?:holder|name)\s*:\s*([A-Za-z][A-Za-z .]*?)\s*(?:\||$)",
    "reg_mobile": r"registered\s*mobile\s*:?\s*(\d{10})",
    "period": r"period\s*:?\s*([^|\n]+)",
    "opening": r"opening\s*balance\s*:?\s*([\d,]+\.\d{2})",
}


class RowError(ValueError):
    pass


REASON_TA = [(r"Date '(.+)' is not a real calendar date", "தேதி '{0}' நாள்காட்டியில் இல்லாத தேதி"),
             (r"Date '(.+)' is not in a known format", "தேதி '{0}' அறியப்பட்ட வடிவத்தில் இல்லை"),
             (r"Called number \(B-party\) is empty", "அழைக்கப்பட்ட எண் (B-party) காலியாக உள்ளது"),
             (r"Calling number \(A-party\) is empty", "அழைத்த எண் (A-party) காலியாக உள்ளது"),
             (r"B-party number is empty", "B-party எண் காலியாக உள்ளது"),
             (r"Duration '(.*)' is not a whole number", "நேர அளவு '{0}' முழு எண் அல்ல"),
             (r"Call type '(.*)' is not known", "அழைப்பு வகை '{0}' அறியப்படவில்லை"),
             (r"Call type is missing", "அழைப்பு வகை இல்லை"),
             (r"Amount '(.*)' is not a number", "தொகை '{0}' எண் அல்ல"),
             (r"Neither a debit nor a credit amount is present", "பற்று அல்லது வரவுத் தொகை இல்லை"),
             (r"Row has both a debit and a credit amount", "ஒரே வரியில் பற்றும் வரவும் உள்ளன"),
             (r"Description is empty", "விவரம் காலியாக உள்ளது")]


def reason_ta(msg: str) -> str:
    for pat, ta in REASON_TA:
        m = re.fullmatch(pat, msg)
        if m:
            return ta.format(*m.groups())
    return msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def norm(v) -> str:
    return re.sub(r"\s+", " ", s(v)).lower()


def _encoding(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(1 << 16)
    try:
        head.decode("utf-8")
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "cp1252"


def read_rows(path: Path):
    """Yield (row_number, cells): the line number in a CSV, the row number in a sheet."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            for i, row in enumerate(wb.worksheets[0].iter_rows(values_only=True), 1):
                yield i, list(row)
        finally:
            wb.close()
    else:
        with open(path, newline="", encoding=_encoding(path)) as f:
            reader = csv.reader(f)
            for cells in reader:
                yield reader.line_num, cells


def map_columns(cells, spec: dict) -> dict[str, int]:
    names = [norm(c) for c in cells]
    out: dict[str, int] = {}
    for field, synonyms in spec.items():
        for syn in synonyms:
            if syn in names and names.index(syn) not in out.values():
                out[field] = names.index(syn)
                break
    return out


def find_header(head: list):
    """Pick the row that best matches a CDR or bank header. Returns (index, kind, mapping) or None."""
    best = None
    for i, (_, cells) in enumerate(head):
        c, b = map_columns(cells, CDR_COLS), map_columns(cells, BANK_COLS)
        if ("a_party" in c or "target" in c) and "b_party" in c and ("datetime" in c or "date" in c):
            cand = (len(c), i, "cdr", c)
        elif "date" in b and "desc" in b and ("debit" in b or "credit" in b) and "balance" in b:
            cand = (len(b), i, "bank", b)
        else:
            continue
        if best is None or cand[0] > best[0]:
            best = cand
    return (best[1], best[2], best[3]) if best else None


def parse_meta(rows: list) -> dict:
    lines = [" ".join(s(c) for c in cells if s(c)) for _, cells in rows]
    lines = [ln for ln in lines if ln]
    meta: dict = {"lines": lines}
    text = "\n".join(lines)
    for key, pat in META_PATTERNS.items():
        m = re.search(pat, text, re.I | re.M)
        if m:
            meta[key] = m.group(1).strip()
    if lines:
        name = lines[0].split("|")[0].strip()
        meta["provider"] = re.sub(r"\s+(private limited|pvt\.? ltd\.?|limited|ltd\.?)$", "", name.title(), flags=re.I)
    return meta


def parse_dt(v) -> dt.datetime:
    if isinstance(v, dt.datetime):
        return v
    if isinstance(v, dt.date):
        return dt.datetime(v.year, v.month, v.day)
    t = s(v)
    if len(t) == 19 and t[2] in "-/" and t[5] == t[2] and t[13] == ":" and t[16] == ":":
        try:   # fast path for dd-mm-yyyy hh:mm:ss
            return dt.datetime(int(t[6:10]), int(t[3:5]), int(t[0:2]), int(t[11:13]), int(t[14:16]), int(t[17:19]))
        except ValueError:
            raise RowError(f"Date '{t}' is not a real calendar date") from None
    for fmt in DT_FORMATS:
        try:
            return dt.datetime.strptime(t, fmt)
        except ValueError:
            pass
    raise RowError(f"Date '{t}' is not a real calendar date" if re.match(r"\d{1,2}[-/]\d{1,2}[-/]\d{4}", t)
                   else f"Date '{t}' is not in a known format")


def to_int(v, what: str) -> int:
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    t = s(v)
    if t.isdigit():
        return int(t)
    raise RowError(f"{what} '{t}' is not a whole number")


def phone(v) -> str:
    t = s(v)
    if len(t) == 10 and t.isdigit():
        return t                               # the common case, checked first: 100,000-row files call this twice a row
    if any(ch.isalpha() for ch in t):
        return t.upper()                       # sender IDs such as AX-KAVBNK
    d = re.sub(r"\D", "", t)
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    elif len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return d


def money(v, allow_none: bool = False):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None if allow_none else Decimal("0")
    if isinstance(v, (int, float)):
        return Decimal(str(round(float(v), 2))).quantize(Decimal("0.01"))
    t = re.sub(r"[,\s]|₹|Rs\.?", "", str(v))
    try:
        return Decimal(t).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise RowError(f"Amount '{s(v)}' is not a number") from None


STOP = {"UPI", "IMPS", "NEFT", "RTGS", "P2A", "P2P", "DR", "CR", "PAYMENT", "SENT", "TASK PAYMENT",
        "TASK REWARD", "REGISTRATION FEE", "INVESTMENT"}


def parse_desc(desc: str):
    """(mode, counterparty name, counterparty account or VPA, phone in the VPA) from a narration."""
    parts = [p.strip() for p in desc.split("/") if p.strip()]
    up = desc.upper()
    mode = next((m for m in ("UPI", "IMPS", "NEFT", "RTGS") if up.startswith(m)), None)
    if mode is None:
        mode = "ATM" if up.startswith("ATM") else "CASH" if up.startswith("CASH") else "OTHER"
    vpa = next((p for p in parts if "@" in p), None)
    m = re.match(r"(\d{10})@", vpa) if vpa else None
    nums = [p for p in parts if p.isdigit() and 9 <= len(p) <= 18]
    name = None
    if mode in ("UPI", "IMPS", "NEFT", "RTGS"):
        for p in parts[1:]:
            pu = p.upper()
            if pu in STOP or "@" in p or "BANK" in pu or any(ch.isdigit() for ch in p) or (" " not in p and len(p) <= 4):
                continue
            name = pu
            break
    return mode, name, (nums[1] if len(nums) > 1 else vpa), (m.group(1) if m else None)


def desc_bank(desc: str) -> str | None:
    p = next((p for p in desc.split("/") if "BANK" in p.upper()), None)
    return p.strip().title() if p else None


def raw_text(cells) -> str:
    return ",".join(s(c) for c in cells)[:300]


def parse_cdr(rows, m: dict, meta: dict):
    target_meta = meta.get("target")
    recs, rejects = [], []
    for rownum, cells in rows:
        if not any(s(c) for c in cells):
            continue

        def g(f):
            return cells[m[f]] if f in m and m[f] < len(cells) else None
        try:
            ts = parse_dt(g("datetime")) if "datetime" in m else parse_dt(f"{s(g('date'))} {s(g('time'))}".strip())
            dur = to_int(g("duration"), "Duration") if "duration" in m else 0
            kd = TYPE_MAP.get(norm(g("type"))) if "type" in m else None
            if "type" in m and kd is None:
                raise RowError(f"Call type '{s(g('type'))}' is not known")
            if "a_party" in m:
                a, b = phone(g("a_party")), phone(g("b_party"))
                if not a:
                    raise RowError("Calling number (A-party) is empty")
                if not b:
                    raise RowError("Called number (B-party) is empty")
                target = target_meta or a
                kind, direction = kd or ("call", "out" if a == target else "in")
                other = b if direction == "out" else a
            else:
                target = phone(g("target")) or target_meta
                other = phone(g("b_party"))
                if not other:
                    raise RowError("B-party number is empty")
                if kd is None:
                    raise RowError("Call type is missing")
                kind, direction = kd
                a, b = (target, other) if direction == "out" else (other, target)
            recs.append((rownum, target, a, b, other, direction, kind, ts, dur,
                         s(g("imei")) or None, s(g("imsi")) or None, s(g("cell_id")) or None, s(g("cell_addr")) or None))
        except RowError as e:
            rejects.append((rownum, str(e), raw_text(cells)))
    return recs, rejects


def parse_bank(rows, m: dict, meta: dict):
    account, holder, bank = meta.get("account") or "UNKNOWN", meta.get("holder"), meta.get("provider")
    prev = money(meta["opening"]) if meta.get("opening") else None
    recs, rejects, breaks = [], [], []
    for rownum, cells in rows:
        if not any(s(c) for c in cells):
            continue

        def g(f):
            return cells[m[f]] if f in m and m[f] < len(cells) else None
        try:
            ts = parse_dt(g("date"))
            debit, credit = money(g("debit")), money(g("credit"))
            bal = money(g("balance"), allow_none=True)
            desc = s(g("desc"))
            if not debit and not credit:
                raise RowError("Neither a debit nor a credit amount is present")
            if debit and credit:
                raise RowError("Row has both a debit and a credit amount")
            if not desc:
                raise RowError("Description is empty")
        except RowError as e:
            rejects.append((rownum, str(e), raw_text(cells)))
            continue
        if prev is not None and bal is not None and prev - debit + credit != bal:
            breaks.append({"row": rownum, "expected": str(prev - debit + credit), "found": str(bal),
                           "gap": str(bal - (prev - debit + credit))})
        if bal is not None:
            prev = bal
        mode, name, cp_acc, cp_ph = parse_desc(desc)
        recs.append((rownum, account, holder, bank, ts, desc, s(g("ref")) or None, debit, credit, bal,
                     mode, name, cp_acc, cp_ph))
    return recs, rejects, breaks


def load(path: Path):
    """Header, metadata and a row iterator positioned after the header."""
    it = read_rows(path)
    head = list(islice(it, 30))
    found = find_header(head)
    if not found:
        return None
    idx, kind, mapping = found
    return {"kind": kind, "mapping": mapping, "header_row": head[idx][0], "header": [s(c) for c in head[idx][1]],
            "meta": parse_meta(head[:idx]), "rows": chain(head[idx + 1:], it)}


CDR_COPY = ("COPY cdr (case_id, file_id, src_row, target, a_party, b_party, other, direction, kind, ts, duration_s,"
            " imei, imsi, cell_id, cell_addr) FROM STDIN (FORMAT BINARY)")
CDR_TYPES = ["int4", "int4", "int4", "text", "text", "text", "text", "text", "text", "timestamp", "int4",
             "text", "text", "text", "text"]      # binary COPY: values are packed in C, not formatted as text
TXN_COPY = ("COPY txn (case_id, file_id, src_row, account, holder, bank, ts, description, ref, debit, credit, balance,"
            " mode, cp_name, cp_account, cp_phone) FROM STDIN")


def import_file(conn, case_id: int, f: dict, path: Path) -> dict:
    """Parse one confirmed file into the database. Re-importing replaces that file's rows."""
    t0 = time.perf_counter()
    doc = load(path)
    if doc is None or doc["kind"] != f["confirmed_type"]:
        raise RowError(f"No {f['confirmed_type']} header found in {f['rel_path']}")
    fid, meta, m = f["id"], doc["meta"], doc["mapping"]
    for table in ("cdr", "txn", "rejects", "entities"):
        conn.execute(f"delete from {table} where file_id = %s", (fid,))
    summary = {"kind": doc["kind"], "header_row": doc["header_row"], "header": doc["header"],
               "meta_lines": meta["lines"],
               "columns": {k: doc["header"][i] for k, i in m.items() if i < len(doc["header"])}}
    if doc["kind"] == "cdr":
        recs, rejects = parse_cdr(doc["rows"], m, meta)
        with conn.cursor().copy(CDR_COPY) as cp:
            cp.set_types(CDR_TYPES)
            for r in recs:
                cp.write_row((case_id, fid, *r))
        target = meta.get("target") or (recs[0][1] if recs else None)
        summary.update(target=target, contacts=len({r[4] for r in recs}),
                       imeis=sorted({r[9] for r in recs if r[9]}))
        hits = Counter()                       # counted here: grouping 100,000 fresh rows in SQL took ~3 s
        for r in recs:
            hits["phone", r[4]] += 1
            hits["phone", r[1]] += 1
            if r[9]:
                hits["imei", r[9]] += 1
        with conn.cursor().copy("COPY entities (case_id, kind, value, file_id, hits) FROM STDIN") as cp:
            for (kind, value), n in hits.items():
                cp.write_row((case_id, kind, value, fid, n))
        conn.execute("update files set provider = %s, target = %s where id = %s", (meta.get("provider"), target, fid))
    else:
        recs, rejects, breaks = parse_bank(doc["rows"], m, meta)
        with conn.cursor().copy(TXN_COPY) as cp:
            for r in recs:
                cp.write_row((case_id, fid, *r))
        summary.update(account=meta.get("account"), holder=meta.get("holder"), reg_mobile=meta.get("reg_mobile"),
                       opening=meta.get("opening"), balance_breaks=breaks,
                       total_debit=str(sum((r[7] for r in recs), Decimal(0))),
                       total_credit=str(sum((r[8] for r in recs), Decimal(0))))
        conn.execute(r"""
            insert into entities (case_id, kind, value, file_id, hits)
            select %(c)s, kind, value, %(f)s, sum(n) from (
              select 'account' kind, account value, count(*) n from txn where file_id = %(f)s group by account
              union all select 'account', cp_account, count(*) from txn
                where file_id = %(f)s and cp_account ~ '^\d{9,18}$' group by cp_account
              union all select 'phone', cp_phone, count(*) from txn where file_id = %(f)s and cp_phone is not null
                group by cp_phone
            ) x group by kind, value""", {"c": case_id, "f": fid})
        if meta.get("reg_mobile"):
            conn.execute("insert into entities values (%s, 'phone', %s, %s, 1) on conflict do nothing",
                         (case_id, meta["reg_mobile"], fid))
        conn.execute("update files set provider = %s, target = %s, holder = %s, reg_mobile = %s where id = %s",
                     (meta.get("provider"), meta.get("account"), meta.get("holder"), meta.get("reg_mobile"), fid))
    if rejects:
        with conn.cursor().copy("COPY rejects (case_id, file_id, src_row, reason, raw) FROM STDIN") as cp:
            for r in rejects:
                cp.write_row((case_id, fid, *r))
    times = [r[7] if doc["kind"] == "cdr" else r[4] for r in recs]
    summary.update(rows_read=len(recs) + len(rejects), imported=len(recs), rejected_count=len(rejects),
                   rejected=[{"row": r[0], "reason": r[1], "reason_ta": reason_ta(r[1]), "raw": r[2]} for r in rejects[:50]],
                   date_from=min(times).strftime("%d-%m-%Y %H:%M") if times else None,
                   date_to=max(times).strftime("%d-%m-%Y %H:%M") if times else None,
                   seconds=f"{time.perf_counter() - t0:.2f}")
    conn.execute("update files set status = 'parsed', summary = %s where id = %s",
                 (Jsonb(summary), fid))
    return summary
