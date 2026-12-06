"""End-to-end check on the synthetic case folders: sign-in, scan, import, answers, verifier, audit chain.
Run:  backend/.venv/Scripts/python -m pytest backend/tests -q"""
import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    from pulanai import db, seed
    db.start(tmp_path_factory.mktemp("pulan"))
    seed.ensure()
    from pulanai.app import app
    return TestClient(app)


def login(client, user, pw):
    r = client.post("/api/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text


def ndjson(r):
    return [json.loads(line) for line in r.text.splitlines() if line.strip()]


@pytest.fixture(scope="session")
def case(client, tmp_path_factory):
    login(client, "meena", "Meena@412")
    demo = client.get("/api/demo").json()
    # a copy, so the documents the tests draft are not written into the real demo folder
    folder = tmp_path_factory.mktemp("folders") / Path(demo["folder"]).name
    shutil.copytree(demo["folder"], folder, ignore=shutil.ignore_patterns("PulanAI_Outputs"))
    case = client.post("/api/cases", json={k: demo[k] for k in ("cr_no", "title", "station", "complainant_name",
                                                                   "complainant_mobile")}).json()
    os.environ["PULANAI_DEMO"] = "0"          # as in a real deployment: the copy lives outside demo-data
    try:
        assert client.post(f"/api/cases/{case['id']}/folder", json={"path": str(folder)}).status_code == 200
    finally:
        del os.environ["PULANAI_DEMO"]
    return {"id": case["id"], "folder": folder}


@pytest.fixture(scope="session")
def case_id(case):
    return case["id"]


def test_scan_and_import(client, case_id):
    files = {e["file"]["rel_path"]: e["file"] for e in ndjson(client.post(f"/api/cases/{case_id}/scan")) if e["type"] == "file"}
    assert files["CDR_NilaTelecom_9361847205.csv"]["detected_type"] == "cdr"
    assert files["CDR_MeghaMobile_8754120963.xlsx"]["detected_type"] == "cdr"
    assert files["Statement_VaigaiBank_20187465230011.xlsx"]["detected_type"] == "bank"
    assert files["passbook_page_scan.png"]["detected_type"] == "image"
    assert files["complaint_photos.zip"]["detected_type"] == "archive"
    assert all(len(f["sha256"]) == 64 for f in files.values())
    client.post(f"/api/cases/{case_id}/confirm", json={"types": {}})
    summ = {e["file"]["rel_path"]: e["file"]["summary"] for e in ndjson(client.post(f"/api/cases/{case_id}/import"))
            if e["type"] == "file" and "file" in e}
    nila = summ["CDR_NilaTelecom_9361847205.csv"]
    assert (nila["rows_read"], nila["imported"], nila["rejected_count"], nila["header_row"]) == (100000, 99997, 3, 7)
    assert [r["row"] for r in nila["rejected"]] and len(nila["meta_lines"]) == 5
    assert len(summ["Statement_KaveriBank_50100482134821.csv"]["balance_breaks"]) == 1
    assert summ["Statement_VaigaiBank_20187465230011.xlsx"]["balance_breaks"] == []


def ask(client, cid, q):
    a = client.post(f"/api/cases/{cid}/ask", json={"question": q}).json()
    assert a["verification"]["passed"] == a["verification"]["checked"], a["verification"]
    return a


def test_answers(client, case_id):
    a = ask(client, case_id, "Where did the money go?")
    assert a["intent"] == "money_trail" and "₹4,85,500" in a["summary"]["en"] and "₹1,250" in a["summary"]["en"]
    a = ask(client, case_id, "Which calls came just before each payment?")
    assert a["count"] == 6
    a = ask(client, case_id, "9361847205 யாருடன் அதிகம் தொடர்பு கொண்டது?")
    assert a["intent"] == "top_contacts" and a["lang"] == "ta" and "6380917452" in a["summary"]["ta"]
    a = ask(client, case_id, "at night?")                      # follow-up keeps 9361847205
    assert a["intent"] == "night" and a["trace"]["followup"]
    a = ask(client, case_id, "Were any calls forwarded?")
    assert a["count"] == 6
    a = ask(client, case_id, "Was the same handset used with more than one SIM?")
    assert a["count"] == 1
    a = ask(client, case_id, "Which days had unusual activity?")
    assert a["count"] == 2
    a = ask(client, case_id, "Common data with other cases")
    assert "388/2026" in a["summary"]["en"] and "6380917452" in a["summary"]["en"]
    a = ask(client, case_id, "What should I do next?")
    assert any("6380917452" in f["title"]["en"] for f in a["findings"])
    assert ask(client, case_id, "Is ARUN M guilty?")["status"] == "refused"
    assert "CAF" in ask(client, case_id, "Who owns 9361847205?")["summary"]["en"]
    assert ask(client, case_id, "panam enga ponuchu?")["intent"] == "money_trail"
    assert ask(client, case_id, "what is the weather")["status"] == "refused"


def test_board_trail_evidence_documents(client, case, case_id):
    cards = client.get(f"/api/cases/{case_id}/indicators").json()["cards"]
    assert len(cards) == 8 and all(c["verified"].split("/")[0] == c["verified"].split("/")[1] for c in cards)
    t = client.get(f"/api/cases/{case_id}/trail").json()
    assert len(t["episodes"]) == 6 and all(e["call"] for e in t["episodes"])
    cite = t["episodes"][0]["pay"]["cite"]
    e = client.get(f"/api/cases/{case_id}/evidence/{cite['t']}/{cite['id']}").json()
    assert e["intact"] and [line for line in e["lines"] if line["hit"]] and e["fields"]
    d = client.post(f"/api/cases/{case_id}/documents", json={"kind": "bank_request"}).json()
    assert "50100482134821" in "\n".join(d["preview"]) and d["version"] == 1
    stale = case["folder"] / "PulanAI_Outputs" / d["file"].replace("_v1.", "_v2.")
    stale.write_text("left by an earlier case", encoding="utf-8")     # e.g. a reset database: never overwritten
    d = client.post(f"/api/cases/{case_id}/documents", json={"kind": "bank_request"}).json()
    assert d["version"] == 3 and stale.read_text(encoding="utf-8") == "left by an earlier case"
    d = client.post(f"/api/cases/{case_id}/documents", json={"kind": "analysis_note"}).json()
    assert d["file"].endswith("_v1.docx")
    rescan = [e for e in ndjson(client.post(f"/api/cases/{case_id}/scan")) if e["type"] == "file"]
    assert all(e["state"] == "unchanged" for e in rescan)
    assert not any("PulanAI_Outputs" in e["file"]["rel_path"] for e in rescan)


def test_demo_accounts(client, monkeypatch):
    assert {"meena", "admin"} <= {a["username"] for a in client.get("/api/demo/accounts").json()}
    monkeypatch.setenv("PULANAI_DEMO", "0")
    assert client.get("/api/demo/accounts").json() == []


def test_demo_build_opens_only_demo_folders(client, case_id, tmp_path):
    from pulanai import db
    assert client.get("/api/fs").json()["path"] == str(db.DEMO_DATA.resolve())
    assert client.get("/api/fs", params={"path": str(tmp_path)}).status_code == 403
    assert client.get("/api/fs", params={"path": str(db.DEMO_DATA / "..")}).status_code == 403
    r = client.post(f"/api/cases/{case_id}/folder", json={"path": str(tmp_path)})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "demo_folders_only"


def test_lock_and_unlock(client, case_id):
    client.post("/api/lock")
    assert client.get("/api/me").status_code == 423
    assert client.post("/api/unlock", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/unlock", json={"password": "Meena@412"}).status_code == 200
    assert client.get(f"/api/cases/{case_id}").status_code == 200
    client.post("/api/logout")


def test_admin_is_refused_and_audit_holds(client, case_id):
    login(client, "admin", "Admin@2026")
    assert client.post(f"/api/cases/{case_id}/ask", json={"question": "Where did the money go?"}).status_code == 403
    assert client.get(f"/api/cases/{case_id}").status_code == 403
    assert client.post("/api/admin/audit/tamper-test").json()["refused"]
    v = client.post("/api/admin/audit/verify").json()
    assert v["ok"] and v["entries"] > 20
    client.post("/api/logout")


def test_verifier_rejects_a_wrong_figure(case_id):
    from pulanai import db, verifier
    with db.connect() as c:
        rows = c.execute("select id, debit from txn where case_id = %s and debit > 0 limit 3", (case_id,)).fetchall()
        total = sum(r["debit"] for r in rows)
        check = {"op": "sum", "table": "txn", "field": "debit", "ids": [r["id"] for r in rows]}
        assert verifier.verify(c, case_id, [{"label": {}, "raw": str(total), "check": check}])["passed"] == 1
        assert verifier.verify(c, case_id, [{"label": {}, "raw": str(total + 1), "check": check}])["passed"] == 0
