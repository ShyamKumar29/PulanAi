"""Folder linking, read-only scan with SHA-256 at first read (FR-3, FR-4), type detection, IO confirmation."""
from __future__ import annotations

import os
import string
import time
import zipfile
from pathlib import Path

from psycopg.types.json import Jsonb

from . import audit, auth, db, parsers

OUTPUT_DIR = "PulanAI_Outputs"            # generated documents live here; never scanned (FR-12)
IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
TYPES = {"cdr", "bank", "image", "pdf", "archive", "unknown", "skip"}
PARSEABLE = {"cdr", "bank"}


def T(en: str, ta: str) -> dict:
    return {"en": en, "ta": ta}


def demo_build() -> bool:
    return os.environ.get("PULANAI_DEMO", "1") != "0"


def _demo_only(p: Path) -> None:
    """The demo build lists its test accounts on the sign-in screen, so anyone who can open it can sign in.
    It therefore opens only the synthetic folders in demo-data, never the rest of the computer."""
    root = db.DEMO_DATA.resolve()
    if demo_build() and p != root and root not in p.parents:
        raise auth.err(403, "demo_folders_only", "The demo build opens only the folders inside demo-data.",
                       "டெமோ பதிப்பு demo-data உள்ளே உள்ள கோப்புறைகளை மட்டுமே திறக்கும்.")


def browse(path: str | None) -> dict:
    if not path and demo_build():
        path = str(db.DEMO_DATA)
    if not path:
        if os.name == "nt":
            drives = [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
            return {"path": "", "parent": None, "dirs": [{"name": d, "path": d} for d in drives], "files": 0}
        path = "/"
    p = Path(path).resolve()
    _demo_only(p)
    if not p.is_dir():
        raise FileNotFoundError(path)
    dirs, files = [], 0
    try:
        for child in sorted(p.iterdir(), key=lambda c: c.name.lower()):
            if child.name.startswith((".", "$")):
                continue
            if child.is_dir():
                dirs.append({"name": child.name, "path": str(child)})
            else:
                files += 1
    except PermissionError:
        pass
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "dirs": dirs, "files": files}


def detect(path: Path) -> tuple[str, dict, dict]:
    ext = path.suffix.lower()
    if ext in IMAGES:
        return "image", T("Picture file. Reading text in pictures needs OCR (optional module, not in this demo).",
                          "படக் கோப்பு. படத்தில் உள்ள எழுத்துகளைப் படிக்க OCR தேவை (விருப்பத் தொகுதி; இந்த டெமோவில் இல்லை)."), {}
    if ext == ".pdf":
        return "pdf", T("PDF document. PDF text reading is not in this demo.",
                        "PDF ஆவணம். PDF உரையைப் படித்தல் இந்த டெமோவில் இல்லை."), {}
    if ext == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except zipfile.BadZipFile:
            return "unknown", T("Damaged ZIP file.", "சேதமடைந்த ZIP கோப்பு."), {}
        shown = ", ".join(names[:3])
        return "archive", T(f"ZIP archive with {len(names)} file(s): {shown}. Not opened, so the original stays sealed.",
                            f"ZIP காப்பகம்: {len(names)} கோப்பு(கள்) — {shown}. திறக்கப்படவில்லை; மூலக் கோப்பு மாறாமல் உள்ளது."), \
            {"members": names[:20]}
    if ext in (".csv", ".txt", ".xlsx", ".xlsm"):
        try:
            doc = parsers.load(path)
        except Exception as e:   # unreadable file: report, never crash the scan
            return "unknown", T(f"Could not read the file: {e}", f"கோப்பைப் படிக்க முடியவில்லை: {e}"), {}
        if doc:
            found = ", ".join(doc["header"][i] for i in sorted(doc["mapping"].values())[:6])
            n = len(doc["meta"]["lines"])
            label = T("call detail record (CDR)", "அழைப்பு விவரப் பதிவு (CDR)") if doc["kind"] == "cdr" \
                else T("bank statement", "வங்கி கணக்கு அறிக்கை")
            return doc["kind"], T(
                f"Looks like a {label['en']}: row {doc['header_row']} is a header with {found}; {n} metadata line(s) above it.",
                f"{label['ta']} போலத் தெரிகிறது: வரி {doc['header_row']} தலைப்பு வரி ({found}); அதற்கு மேல் {n} விவர வரி(கள்)."), doc["meta"]
        return "unknown", T("No call-record or bank-statement header in the first 30 rows.",
                            "முதல் 30 வரிகளில் அழைப்புப் பதிவு அல்லது வங்கி அறிக்கைத் தலைப்பு இல்லை."), {}
    return "unknown", T(f"File type '{ext or 'none'}' is not supported in this demo.",
                        f"'{ext or 'none'}' வகைக் கோப்பு இந்த டெமோவில் ஆதரிக்கப்படவில்லை."), {}


def create_case(c, user: dict, cr_no: str, title: str, station: str, complainant_name: str = "",
                complainant_mobile: str = "") -> dict:
    if c.execute("select 1 from cases where cr_no = %s and station = %s", (cr_no, station)).fetchone():
        raise auth.err(409, "case_exists", f"Cr. No. {cr_no} already exists for {station}.",
                       f"{station} க்கு Cr. No. {cr_no} ஏற்கனவே உள்ளது.")
    case = c.execute("insert into cases (cr_no, title, station, owner_id) values (%s, %s, %s, %s) returning *",
                     (cr_no, title, station, user["id"])).fetchone()
    for key, value in (("complainant name", complainant_name), ("complainant mobile", complainant_mobile)):
        if value:
            c.execute("insert into memory (case_id, key, value, source) values (%s, %s, %s, 'case form (IO)')",
                      (case["id"], key, value))
    audit.log(c, user, "case.create", case["id"], cr_no=cr_no, station=station, title=title)
    return case


def link_folder(c, user: dict, case: dict, path: str) -> dict:
    p = Path(path).resolve()
    _demo_only(p)
    if not p.is_dir():
        raise auth.err(400, "no_folder", "That folder does not exist.", "அந்தக் கோப்புறை இல்லை.")
    if case["folder"]:
        raise auth.err(409, "folder_linked", "This case already has its folder. One folder per case.",
                       "இந்த வழக்குக்கு ஏற்கனவே கோப்புறை உள்ளது. ஒரு வழக்குக்கு ஒரு கோப்புறை மட்டும்.")
    other = c.execute("select cr_no from cases where folder = %s", (str(p),)).fetchone()
    if other:
        raise auth.err(409, "folder_in_use", f"That folder is already linked to Cr. No. {other['cr_no']}.",
                       f"அந்தக் கோப்புறை ஏற்கனவே Cr. No. {other['cr_no']} உடன் இணைக்கப்பட்டுள்ளது.")
    case = c.execute("update cases set folder = %s where id = %s returning *", (str(p), case["id"])).fetchone()
    audit.log(c, user, "case.link_folder", case["id"], folder=str(p))
    return case


def file_out(f: dict) -> dict:
    keys = ("id", "rel_path", "size_bytes", "sha256", "detected_type", "confirmed_type", "detect_reason",
            "provider", "target", "holder", "reg_mobile", "status", "summary")
    out = {k: f.get(k) for k in keys}
    out["first_read"] = f["first_read"].astimezone().strftime("%d-%m-%Y %H:%M:%S") if f.get("first_read") else None
    return out


def walk(root: Path) -> list[Path]:
    out = []
    for p in sorted(root.rglob("*"), key=lambda q: q.as_posix().lower()):
        rel = p.relative_to(root).parts
        if p.is_file() and OUTPUT_DIR not in rel[:-1]:
            out.append(p)
    return out


def scan(case: dict, user: dict):
    """Yield one event per file as it is hashed (NDJSON stream)."""
    root = Path(case["folder"])
    paths = walk(root)
    yield {"type": "start", "total": len(paths)}
    seen, changed = [], []
    with db.connect() as c:
        for p in paths:
            rel = p.relative_to(root).as_posix()
            t0 = time.perf_counter()
            sha = parsers.sha256_file(p)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            old = c.execute("select * from files where case_id = %s and rel_path = %s", (case["id"], rel)).fetchone()
            if old:
                state = "unchanged" if old["sha256"] == sha else "changed"
                if state == "changed":
                    changed.append(rel)
                    audit.log(c, user, "integrity.mismatch", case["id"], file=rel, first_sha256=old["sha256"], now_sha256=sha)
                row = old
            else:
                kind, reason, meta = detect(p)
                stat = p.stat()
                row = c.execute(
                    "insert into files (case_id, rel_path, size_bytes, mtime, sha256, detected_type, detect_reason,"
                    " provider, target, holder, reg_mobile, meta) values"
                    " (%s, %s, %s, to_timestamp(%s), %s, %s, %s, %s, %s, %s, %s, %s) returning *",
                    (case["id"], rel, stat.st_size, stat.st_mtime, sha, kind, Jsonb(reason), meta.get("provider"),
                     meta.get("target") or meta.get("account"), meta.get("holder"), meta.get("reg_mobile"),
                     Jsonb({k: v for k, v in meta.items() if k != "lines"}))).fetchone()
                state = "new"
            seen.append({"file": rel, "sha256": sha, "state": state})
            yield {"type": "file", "state": state, "hash_ms": ms, "file": file_out(row)}
        audit.log(c, user, "evidence.scan", case["id"], folder=case["folder"], files=seen)
    yield {"type": "done", "total": len(paths), "changed": changed}


def confirm(case: dict, user: dict, types: dict) -> list[dict]:
    corrections = []
    with db.connect() as c:
        files = c.execute("select * from files where case_id = %s order by rel_path", (case["id"],)).fetchall()
        for f in files:
            new = types.get(str(f["id"]), f["confirmed_type"] or f["detected_type"])
            if new not in TYPES:
                raise ValueError(new)
            if new != f["detected_type"]:
                corrections.append({"file": f["rel_path"], "detected": f["detected_type"], "confirmed": new})
            status = f["status"] if f["status"] == "parsed" and new == f["confirmed_type"] else "confirmed"
            c.execute("update files set confirmed_type = %s, status = %s where id = %s", (new, status, f["id"]))
        audit.log(c, user, "evidence.confirm", case["id"], files=len(files), corrections=corrections)
        return [file_out(f) for f in c.execute("select * from files where case_id = %s order by rel_path", (case["id"],))]


def import_all(case: dict, user: dict):
    """Parse every confirmed CDR / bank file (NDJSON stream, one event per file)."""
    root = Path(case["folder"])
    with db.connect() as c:
        files = c.execute("select * from files where case_id = %s and confirmed_type = any(%s) order by rel_path",
                          (case["id"], list(PARSEABLE))).fetchall()
    yield {"type": "start", "total": len(files)}
    for f in files:
        yield {"type": "working", "file_id": f["id"], "rel_path": f["rel_path"]}
        with db.connect() as c:
            path = root / f["rel_path"]
            sha = parsers.sha256_file(path)
            if sha != f["sha256"]:
                audit.log(c, user, "integrity.mismatch", case["id"], file=f["rel_path"], first_sha256=f["sha256"], now_sha256=sha)
                c.commit()
                yield {"type": "file", "file_id": f["id"], "error": T(
                    "File changed since it was first read. Not imported. Ask for a fresh certified copy.",
                    "முதலில் படித்த பிறகு கோப்பு மாறியுள்ளது. இறக்குமதி செய்யப்படவில்லை.")}
                continue
            try:
                summary = parsers.import_file(c, case["id"], f, path)
            except parsers.RowError as e:
                c.rollback()
                yield {"type": "file", "file_id": f["id"], "error": T(str(e), str(e))}
                continue
            learn(c, case["id"], f, summary)
            audit.log(c, user, "evidence.import", case["id"], file=f["rel_path"], sha256=sha,
                      rows_read=summary["rows_read"], imported=summary["imported"],
                      rejected=summary["rejected_count"], seconds=summary["seconds"])
            row = c.execute("select * from files where id = %s", (f["id"],)).fetchone()
        yield {"type": "file", "file_id": f["id"], "file": file_out(row)}
    with db.connect() as c:
        # fresh statistics: without them the first questions after a 1,00,000-row import ran about 4 times slower
        c.execute("analyze cdr, txn, entities")
    yield {"type": "done"}


def learn(c, case_id: int, f: dict, summary: dict) -> None:
    """Per-case memory (FR-11): facts read from file headers, each with its source."""
    src = f"{f['rel_path']}, header lines 1–{summary['header_row'] - 1}"
    if summary["kind"] == "bank" and summary.get("account"):
        val = f"{summary.get('holder') or '?'} · regd. mobile {summary.get('reg_mobile') or '?'}"
        c.execute("insert into memory (case_id, key, value, source) values (%s, %s, %s, %s)"
                  " on conflict (case_id, key) do update set value = excluded.value, source = excluded.source, updated_at = now()",
                  (case_id, f"account {summary['account']}", val, src))
    elif summary["kind"] == "cdr" and summary.get("target"):
        val = f"CDR {summary['date_from']} to {summary['date_to']} · {summary['imported']:,} rows"
        c.execute("insert into memory (case_id, key, value, source) values (%s, %s, %s, %s)"
                  " on conflict (case_id, key) do update set value = excluded.value, source = excluded.source, updated_at = now()",
                  (case_id, f"number {summary['target']}", val, src))
