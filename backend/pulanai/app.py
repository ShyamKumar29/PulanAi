"""HTTP API. Bound to 127.0.0.1 only; every route checks the session and role on the server (FR-1)."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import time
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import analysis, audit, auth, db, docs, intake, parsers, seed

HOST, PORT = "127.0.0.1", 8412
app = FastAPI(title="PulanAI", docs_url=None, redoc_url=None, openapi_url=None)
io_user = auth.require("io")
admin_user = auth.require("admin")
err = auth.err


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        return JSONResponse({"detail": {"code": "remote_refused", "en": "Connections from other machines are refused.",
                                        "ta": "பிற கணினிகளிலிருந்து வரும் இணைப்புகள் மறுக்கப்படுகின்றன."}}, status_code=403)
    return await call_next(request)


def jdump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def ndjson(events):
    return StreamingResponse((jdump(e) + "\n" for e in events), media_type="application/x-ndjson")


# ------------------------------------------------------------------ models
class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


class UnlockIn(BaseModel):
    password: str = Field(max_length=128)


class CaseIn(BaseModel):
    cr_no: str = Field(pattern=r"^\d{1,6}/\d{4}$")
    title: str = Field(min_length=3, max_length=200)
    station: str = Field(min_length=3, max_length=120)
    complainant_name: str = Field("", max_length=120)
    complainant_mobile: str = Field("", pattern=r"^(\d{10})?$")


class FolderIn(BaseModel):
    path: str = Field(max_length=500)


class ConfirmIn(BaseModel):
    types: dict[str, str] = {}


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class DocIn(BaseModel):
    kind: Literal["analysis_note", "bank_request"]


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


class UserIn(BaseModel):
    username: str = Field(pattern=r"^[a-z][a-z0-9._]{2,30}$")
    display_name: str = Field(min_length=3, max_length=80)
    rank_title: str = Field("", max_length=80)
    station: str = Field("", max_length=120)
    role: Literal["io", "admin"]
    password: str = Field(min_length=8, max_length=128)


class ActiveIn(BaseModel):
    active: bool


# ------------------------------------------------------------------ session
@app.post("/api/login")
def login(body: LoginIn, response: Response):
    token, user = auth.login(body.username, body.password)
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="strict", path="/")
    return user


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.logout(request)
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    """The signed-in user, or null. The interface asks this first; a 401 here would only be console noise."""
    try:
        return auth.current_user(request)
    except HTTPException as e:
        if e.status_code == 401:
            return None
        raise


@app.post("/api/lock")
def lock(request: Request):
    auth.lock(request)
    return {"ok": True}


@app.post("/api/unlock")
def unlock(body: UnlockIn, request: Request):
    return auth.unlock(request, body.password)


@app.get("/api/status")
def status(user=Depends(auth.current_user)):
    with db.connect() as c:
        head = audit.head(c)
        pg = c.execute("show server_version").fetchone()["server_version"]
    llm = os.environ.get("PULANAI_LLM_URL")
    return {"bind": f"{HOST}:{PORT}", "postgres": pg, "offline": True, "audit": head,
            "planner": f"local model ({os.environ.get('PULANAI_LLM_MODEL', 'qwen2.5:7b-instruct')})" if llm else "rules"}


@app.get("/api/demo")
def demo(user=Depends(io_user)):
    return {**seed.DEMO_412, "demo_root": str(db.DEMO_DATA)}


@app.get("/api/demo/accounts")
def demo_accounts():
    """The seeded test accounts, listed on the sign-in screen of the demo build. PULANAI_DEMO=0 hides them."""
    if not intake.demo_build():
        return []
    return [{"username": u, "display_name": n, "rank_title": r, "station": s, "role": role, "password": pw}
            for u, n, r, s, role, pw in seed.USERS]


# ------------------------------------------------------------------ cases
def get_case(c, cid: int, user: dict) -> dict:
    case = c.execute("select * from cases where id = %s", (cid,)).fetchone()
    if not case or case["owner_id"] != user["id"]:
        raise err(404, "no_case", "Case not found.", "வழக்கு கிடைக்கவில்லை.")
    return case


def case_out(r: dict) -> dict:
    out = {k: r.get(k) for k in ("id", "cr_no", "title", "station", "folder", "files", "parsed", "questions")}
    out["created_at"] = r["created_at"].astimezone().strftime("%d-%m-%Y %H:%M")
    return out


@app.get("/api/cases")
def cases(user=Depends(io_user)):
    with db.connect() as c:
        rows = c.execute("""
            select c.*, (select count(*) from files f where f.case_id = c.id) files,
                   (select count(*) from files f where f.case_id = c.id and f.status = 'parsed') parsed,
                   (select count(*) from chat h where h.case_id = c.id) questions
            from cases c where owner_id = %s order by id desc""", (user["id"],)).fetchall()
    return [case_out(r) for r in rows]


@app.post("/api/cases")
def create_case(body: CaseIn, user=Depends(io_user)):
    with db.connect() as c:
        case = intake.create_case(c, user, body.cr_no, body.title.strip(), body.station.strip(),
                                  body.complainant_name.strip(), body.complainant_mobile)
    return case_out({**case, "files": 0, "parsed": 0, "questions": 0})


@app.get("/api/cases/{cid}")
def case_detail(cid: int, user=Depends(io_user)):
    with db.connect() as c:
        case = get_case(c, cid, user)
        files = [intake.file_out(f) for f in c.execute("select * from files where case_id = %s order by rel_path", (cid,))]
        stats = c.execute("select (select count(*) from cdr where case_id = %(c)s) cdr,"
                          " (select count(*) from txn where case_id = %(c)s) txn,"
                          " (select count(*) from rejects where case_id = %(c)s) rejects", {"c": cid}).fetchone()
        memory = [{"key": r["key"], "value": r["value"], "source": r["source"],
                   "updated": r["updated_at"].astimezone().strftime("%d-%m-%Y %H:%M")}
                  for r in c.execute("select * from memory where case_id = %s and key not like 'ctx.%%' order by updated_at",
                                     (cid,))]
        chat = [r["answer"] for r in c.execute("select id, answer from chat where case_id = %s order by id", (cid,))]
        outputs = [docs.out(r) for r in c.execute("select * from outputs where case_id = %s order by id desc", (cid,))]
    return {"case": case_out({**case, "files": len(files), "parsed": sum(f["status"] == "parsed" for f in files),
                              "questions": len(chat)}),
            "files": files, "stats": stats, "memory": memory, "chat": chat, "outputs": outputs}


@app.get("/api/fs")
def browse(path: str = "", user=Depends(io_user)):
    try:
        return intake.browse(path or None)
    except (FileNotFoundError, OSError):
        raise err(404, "no_folder", "Folder not found.", "கோப்புறை கிடைக்கவில்லை.")


@app.post("/api/cases/{cid}/folder")
def link_folder(cid: int, body: FolderIn, user=Depends(io_user)):
    with db.connect() as c:
        case = intake.link_folder(c, user, get_case(c, cid, user), body.path)
    return case_out({**case, "files": 0, "parsed": 0, "questions": 0})


def _with_folder(cid: int, user: dict) -> dict:
    with db.connect() as c:
        case = get_case(c, cid, user)
    if not case["folder"]:
        raise err(400, "no_folder", "Link the case folder first.", "முதலில் வழக்குக் கோப்புறையை இணைக்கவும்.")
    return case


@app.post("/api/cases/{cid}/scan")
def scan(cid: int, user=Depends(io_user)):
    return ndjson(intake.scan(_with_folder(cid, user), user))


@app.post("/api/cases/{cid}/confirm")
def confirm(cid: int, body: ConfirmIn, user=Depends(io_user)):
    try:
        return intake.confirm(_with_folder(cid, user), user, body.types)
    except ValueError:
        raise err(400, "bad_type", "Unknown file type.", "தெரியாத கோப்பு வகை.")


@app.post("/api/cases/{cid}/import")
def import_files(cid: int, user=Depends(io_user)):
    return ndjson(intake.import_all(_with_folder(cid, user), user))


@app.post("/api/cases/{cid}/ask")
def ask(cid: int, body: AskIn, user=Depends(io_user)):
    q = body.question.strip()
    with db.connect() as c:
        case = get_case(c, cid, user)
        ans = analysis.ask(c, case, q)
        row = c.execute("insert into chat (case_id, user_id, question, answer) values (%s, %s, %s, %s) returning id",
                        (cid, user["id"], q, Jsonb(ans, dumps=jdump))).fetchone()
        ans["id"] = row["id"]
        cites = [x["cite"] for f in ans["findings"] for r in (f.get("table") or {}).get("rows", [])
                 for x in r["cells"] if x.get("cite")]
        audit.log(c, user, "chat.ask", cid, question=q, intent=ans["intent"], status=ans["status"],
                  planner=ans["trace"]["planner"],
                  verified=f"{ans['verification']['passed']}/{ans['verification']['checked']}",
                  cited=[f"{x['file']}#{x['row']}" for x in cites[:25]], cited_total=len(cites))
    return ans


@app.get("/api/cases/{cid}/indicators")
def indicators(cid: int, user=Depends(io_user)):
    with db.connect() as c:
        case = get_case(c, cid, user)
        t0 = time.perf_counter()
        cards = analysis.indicators(c, case)
        audit.log(c, user, "analysis.indicators", cid, cards=len(cards))
    return {"cards": cards, "ms": round((time.perf_counter() - t0) * 1000)}


@app.get("/api/cases/{cid}/trail")
def trail(cid: int, user=Depends(io_user)):
    with db.connect() as c:
        return analysis.trail(c, get_case(c, cid, user))


def _context(path: Path, src_row: int, k: int = 2) -> tuple[list[dict], list[str]]:
    """Lines around a row, read straight from the original file, plus that row's cells."""
    lines, cells = [], []
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            for n, row in enumerate(wb.worksheets[0].iter_rows(min_row=max(1, src_row - k), max_row=src_row + k,
                                                                values_only=True), max(1, src_row - k)):
                vals = [parsers.s(v) for v in row]
                lines.append({"n": n, "text": " | ".join(vals), "hit": n == src_row})
                if n == src_row:
                    cells = vals
        finally:
            wb.close()
    else:
        with open(path, encoding=parsers._encoding(path), newline="") as f:
            for n, text in enumerate(f, 1):
                if n >= src_row - k:
                    lines.append({"n": n, "text": text.rstrip("\r\n"), "hit": n == src_row})
                    if n == src_row:
                        cells = next(csv.reader(io.StringIO(text)))
                if n >= src_row + k:
                    break
    return lines, cells


@app.get("/api/cases/{cid}/evidence/{table}/{rid}")
def evidence(cid: int, table: Literal["cdr", "txn"], rid: int, user=Depends(io_user)):
    with db.connect() as c:
        case = get_case(c, cid, user)
        row = c.execute(f"select * from {table} where case_id = %s and id = %s", (cid, rid)).fetchone()
        if not row:
            raise err(404, "no_row", "Record not found.", "பதிவு கிடைக்கவில்லை.")
        f = c.execute("select * from files where id = %s", (row["file_id"],)).fetchone()
        path = Path(case["folder"]) / f["rel_path"]
        t0 = time.perf_counter()
        now = parsers.sha256_file(path)
        hash_ms = round((time.perf_counter() - t0) * 1000, 1)
        lines, cells = _context(path, row["src_row"])
        audit.log(c, user, "evidence.view", cid, file=f["rel_path"], row=row["src_row"], intact=now == f["sha256"])
    header = (f["summary"] or {}).get("header", [])
    return {"file": f["rel_path"], "provider": f["provider"], "type": f["confirmed_type"], "row": row["src_row"],
            "header_row": (f["summary"] or {}).get("header_row"),
            "fields": [{"col": header[i] if i < len(header) else f"Column {i + 1}", "val": v} for i, v in enumerate(cells)],
            "lines": lines, "sha_first": f["sha256"], "first_read": f["first_read"].astimezone().strftime("%d-%m-%Y %H:%M:%S"),
            "sha_now": now, "intact": now == f["sha256"], "hash_ms": hash_ms}


@app.post("/api/cases/{cid}/memory")
def add_note(cid: int, body: NoteIn, user=Depends(io_user)):
    with db.connect() as c:
        get_case(c, cid, user)
        n = c.execute("select count(*) n from memory where case_id = %s and key like 'IO note%%'", (cid,)).fetchone()["n"]
        c.execute("insert into memory (case_id, key, value, source) values (%s, %s, %s, %s)",
                  (cid, f"IO note {n + 1}", body.note.strip(), f"typed by {user['display_name']}"))
        audit.log(c, user, "memory.note", cid, note=body.note.strip())
    return {"ok": True}


@app.post("/api/cases/{cid}/documents")
def make_document(cid: int, body: DocIn, user=Depends(io_user)):
    with db.connect() as c:
        case = get_case(c, cid, user)
        if not case["folder"]:
            raise err(400, "no_folder", "Link the case folder first.", "முதலில் வழக்குக் கோப்புறையை இணைக்கவும்.")
        try:
            return docs.generate(c, case, user, body.kind)
        except ValueError:
            raise err(400, "no_data", "Not enough imported records for this document yet.",
                      "இந்த ஆவணத்துக்குப் போதுமான பதிவுகள் இன்னும் இறக்குமதி செய்யப்படவில்லை.")


@app.get("/api/cases/{cid}/documents/{oid}/file")
def document_file(cid: int, oid: int, user=Depends(io_user)):
    with db.connect() as c:
        get_case(c, cid, user)
        row = c.execute("select * from outputs where id = %s and case_id = %s", (oid, cid)).fetchone()
        if not row:
            raise err(404, "no_doc", "Document not found.", "ஆவணம் கிடைக்கவில்லை.")
        audit.log(c, user, "document.download", cid, file=Path(row["path"]).name)
    return FileResponse(row["path"], filename=Path(row["path"]).name)


# ------------------------------------------------------------------ admin
@app.get("/api/admin/users")
def users(user=Depends(admin_user)):
    with db.connect() as c:
        rows = c.execute("select id, username, display_name, rank_title, station, role, active, created_at from users order by id")
        return [{**r, "created_at": r["created_at"].astimezone().strftime("%d-%m-%Y %H:%M")} for r in rows]


@app.post("/api/admin/users")
def add_user(body: UserIn, user=Depends(admin_user)):
    with db.connect() as c:
        if c.execute("select 1 from users where username = %s", (body.username,)).fetchone():
            raise err(409, "user_exists", "That username is taken.", "அந்தப் பயனர் பெயர் ஏற்கனவே உள்ளது.")
        c.execute("insert into users (username, display_name, rank_title, station, role, pw_hash) values (%s, %s, %s, %s, %s, %s)",
                  (body.username, body.display_name, body.rank_title, body.station, body.role, auth.hash_pw(body.password)))
        audit.log(c, user, "admin.user_create", username=body.username, role=body.role)
    return {"ok": True}


@app.post("/api/admin/users/{uid}/active")
def set_active(uid: int, body: ActiveIn, user=Depends(admin_user)):
    if uid == user["id"]:
        raise err(400, "self", "You cannot disable your own account.", "உங்கள் கணக்கை நீங்களே முடக்க முடியாது.")
    with db.connect() as c:
        c.execute("update users set active = %s where id = %s", (body.active, uid))
        if not body.active:
            c.execute("delete from sessions where user_id = %s", (uid,))
        audit.log(c, user, "admin.user_active", target_user=uid, active=body.active)
    return {"ok": True}


@app.get("/api/admin/audit")
def audit_list(limit: int = 300, user=Depends(admin_user)):
    with db.connect() as c:
        rows = c.execute("select * from audit_log order by seq desc limit %s", (min(limit, 1000),)).fetchall()
        head = audit.head(c)
    return {"head": head, "entries": [{"seq": r["seq"], "ts": r["ts"].astimezone().strftime("%d-%m-%Y %H:%M:%S"),
                                        "user": r["username"], "role": r["role"], "action": r["action"],
                                        "case_id": r["case_id"], "detail": r["detail"], "hash": r["hash"],
                                        "prev": r["prev_hash"]} for r in rows]}


@app.post("/api/admin/audit/verify")
def audit_verify(user=Depends(admin_user)):
    with db.connect() as c:
        t0 = time.perf_counter()
        result = audit.verify(c)
        result["ms"] = round((time.perf_counter() - t0) * 1000, 1)
        audit.log(c, user, "admin.audit_verify", ok=result["ok"], entries=result["entries"])
    return result


@app.post("/api/admin/audit/tamper-test")
def tamper_test(user=Depends(admin_user)):
    """Try to rewrite the oldest entry; the database must refuse."""
    with db.connect() as c:
        try:
            with c.transaction():
                c.execute("update audit_log set action = 'edited' where seq = 1")
            refused, message = False, "UPDATE succeeded"
        except Exception as e:
            refused, message = True, str(e).splitlines()[0]
        audit.log(c, user, "admin.tamper_test", refused=refused, message=message)
    return {"refused": refused, "message": message}


# ------------------------------------------------------------------ the interface
DIST = db.ROOT / "frontend" / "dist"
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/") or not DIST.exists():
        raise HTTPException(404)
    f = (DIST / path).resolve()
    if path and f.is_file() and DIST.resolve() in f.parents:
        return FileResponse(f)
    # no-cache: revalidate (ETag) so a rebuilt interface is picked up; the hashed /assets files can stay cached
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
