"""Documents from IO templates (FR-12): an analysis note (DOCX) and a bank request e-mail (plain text).
Each output is versioned, hashed and logged, and written to <case folder>/PulanAI_Outputs, which scans skip."""
from __future__ import annotations

import datetime as dt
import textwrap
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from . import analysis, audit, parsers
from .intake import OUTPUT_DIR

DISCLAIMER = "This document is a processed extract. Original files are preserved unaltered."
TEMPLATES = Path(__file__).parent / "templates"
KINDS = {"analysis_note": "Analysis_Note", "bank_request": "Bank_Request"}


def _plan(intent: str) -> dict:
    return {"intent": intent, "entities": {}, "planner": "document"}


def _txt(v) -> str:
    return v["en"] if isinstance(v, dict) else str(v)


def _table(doc, table: dict) -> None:
    cols = [c["en"] for c in table["columns"]]
    cite = any(c.get("cite") for r in table["rows"] for c in r["cells"])
    t = doc.add_table(rows=1, cols=len(cols) + int(cite))
    t.style = "Light Grid Accent 1"
    for i, name in enumerate(cols + (["Source rows"] if cite else [])):
        t.rows[0].cells[i].text = name
    for r in table["rows"]:
        cells = t.add_row().cells
        for i, c in enumerate(r["cells"]):
            cells[i].text = _txt(c["v"])
        if cite:
            cells[-1].text = "; ".join(f"{c['cite']['file']} row {c['cite']['row']}" for c in r["cells"] if c.get("cite"))
    for row in t.rows:
        for c in row.cells:
            for p in c.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9)


def _analysis_note(run: analysis.Run, case: dict, user: dict, version: int, path: Path) -> list[str]:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)          # A4, what Indian offices print on (default is Letter)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Mm(20)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:cs"), "Nirmala UI")
    doc.add_heading(f"Investigation Analysis Note - Cr. No. {case['cr_no']}", level=1)
    doc.add_paragraph(f"{case['station']} · {case['title']}")
    doc.add_paragraph(f"Prepared for: {user['display_name']}, {user['rank_title']} · Version {version} · "
                      f"Generated {dt.datetime.now():%d-%m-%Y %H:%M} · PulanAI (offline)")
    p = doc.add_paragraph()
    r = p.add_run(DISCLAIMER)
    r.bold, r.font.color.rgb = True, RGBColor(0x8A, 0x4B, 0x00)
    outline = [f"Investigation Analysis Note - Cr. No. {case['cr_no']} (v{version})", DISCLAIMER]

    doc.add_heading("1. Source files", level=2)
    files = [f for f in run.facts["files"].values()]
    rows = run.q("case.all_files", "select rel_path, confirmed_type, sha256, first_read, summary from files where case_id = %s"
                 " order by rel_path", (run.cid,))
    _table(doc, {"columns": [{"en": "File"}, {"en": "Type"}, {"en": "SHA-256 at first read"}, {"en": "Imported"},
                             {"en": "Rejected"}],
                 "rows": [{"cells": [{"v": f["rel_path"]}, {"v": f["confirmed_type"] or "-"}, {"v": f["sha256"]},
                                     {"v": str((f["summary"] or {}).get("imported", "-"))},
                                     {"v": str((f["summary"] or {}).get("rejected_count", "-"))}]} for f in rows]})
    outline.append(f"1. Source files: {len(rows)} ({len(files)} imported)")
    checked = passed = 0
    sections = [("2. Money trail", "money_trail"), ("3. Calls just before payments", "before_payment"),
                ("4. Fast in-and-out money", "pass_through"), ("5. Links to other cases", "cross_case"),
                ("6. Suggested next steps", "what_next")]
    for title, intent in sections:
        ans = analysis.HANDLERS[intent](analysis.Run(run.c, case), _plan(intent))
        checked += ans["verification"]["checked"]
        passed += ans["verification"]["passed"]
        doc.add_heading(title, level=2)
        doc.add_paragraph(ans["summary"]["en"])
        outline.append(f"{title}: {ans['summary']['en']}")
        for f in ans["findings"]:
            if f["kind"] == "action":
                doc.add_paragraph(f"{f['title']['en']}. {f['text']['en']}", style="List Number")
            elif f.get("table"):
                doc.add_paragraph(f["title"]["en"]).runs[0].bold = True
                _table(doc, f["table"])
    doc.add_heading("Notes", level=2)
    doc.add_paragraph("Indicators are not conclusions of guilt. Every figure above was recomputed from the cited source "
                      f"rows before this note was written ({passed}/{checked} checks passed).")
    doc.save(path)
    outline.append(f"Figures re-checked: {passed}/{checked}")
    return outline


def _bank_request(run: analysis.Run, case: dict, user: dict, version: int, path: Path) -> list[str]:
    data = analysis.trail_data(run)
    if not data:
        raise ValueError("no money trail")
    dst = data["dsts"][0]
    f = run.facts["accounts"].get(dst, {})
    eps = [e for e in data["episodes"] if e["dst"] == dst]
    src = run.facts["accounts"].get(data["src"], {})
    credit_lines = "\n".join(
        f"  {analysis.fts(e['link']['c_ts'])}  {analysis.inr(e['link']['amount']):>13}  {e['link']['mode']} ref "
        f"{e['link']['ref']}  from {src.get('holder', '?')} ({src.get('provider', '')} a/c {data['src']})" for e in eps)
    debits = [(u, e) for e in eps for u in e["onward"] if u["ref"] not in e["back"]]
    debit_lines = "\n".join(
        f"  {analysis.fts(u['ts'])}  {analysis.inr(u['debit']):>13}  {u['mode']}"
        f"{' ref ' + u['ref'] if u['ref'] else ''}  {analysis.recipient(u, e['back'])[2]['en']}" for u, e in debits) or "  (none)"
    text = (TEMPLATES / "bank_request.txt").read_text(encoding="utf-8").format(
        bank=f.get("provider", "the bank"), cr_no=case["cr_no"], station=case["station"], title=case["title"],
        account=dst, holder=f.get("holder", "?"), credit_lines=credit_lines, debit_lines=debit_lines,
        period_from=analysis.fday(eps[0]["link"]["c_ts"] - dt.timedelta(days=30)),
        period_to=analysis.fday(max(u["ts"] for u, _ in debits) if debits else eps[-1]["link"]["c_ts"]),
        io_name=user["display_name"], io_rank=user["rank_title"])
    # wrap prose after the fields are filled in; the indented record lines and the subject (pasted into a mail
    # client as one line) stay one per line
    text = "\n".join(ln if ln.startswith((" ", "Subject:")) else textwrap.fill(ln, 100) or ln for ln in text.splitlines())
    path.write_text(text, encoding="utf-8")
    return text.splitlines()


def generate(conn, case: dict, user: dict, kind: str) -> dict:
    out_dir = Path(case["folder"]) / OUTPUT_DIR
    out_dir.mkdir(exist_ok=True)
    version = conn.execute("select coalesce(max(version), 0) + 1 v from outputs where case_id = %s and kind = %s",
                           (case["id"], kind)).fetchone()["v"]
    slug = "Cr" + case["cr_no"].replace("/", "_")
    ext = ".docx" if kind == "analysis_note" else ".txt"
    while (path := out_dir / f"{slug}_{KINDS[kind]}_v{version}{ext}").exists():
        version += 1                  # never overwrite: an earlier case or a reset database may have left this name
    run = analysis.Run(conn, case)
    preview = (_analysis_note if kind == "analysis_note" else _bank_request)(run, case, user, version, path)
    sha = parsers.sha256_file(path)
    row = conn.execute("insert into outputs (case_id, kind, version, path, sha256, created_by) values (%s, %s, %s, %s, %s, %s)"
                       " returning *", (case["id"], kind, version, str(path), sha, user["id"])).fetchone()
    audit.log(conn, user, "document.generate", case["id"], kind=kind, version=version, file=path.name, sha256=sha)
    return {**out(row), "preview": preview}


def out(row: dict) -> dict:
    return {"id": row["id"], "kind": row["kind"], "version": row["version"], "file": Path(row["path"]).name,
            "sha256": row["sha256"], "created_at": row["created_at"].astimezone().strftime("%d-%m-%Y %H:%M")}
