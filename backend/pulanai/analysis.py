"""Vetted analysis tools (FR-7 to FR-10). Each handler runs fixed, parameterised SQL, composes a
bilingual answer with row citations, and registers every figure with a check that the verifier
recomputes independently before the answer is released."""
from __future__ import annotations

import datetime as dt
import re
import statistics
import time
from collections import Counter, defaultdict
from decimal import Decimal

from . import planner, verifier
from .parsers import desc_bank


def T(en: str, ta: str) -> dict:
    return {"en": en, "ta": ta}


# ------------------------------------------------------------------ formatting
def ig(n) -> str:
    """Indian digit grouping: 100000 -> 1,00,000."""
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts) + "," + tail
    return ("-" if int(n) < 0 else "") + s


def inr(x) -> str:
    d = Decimal(x).quantize(Decimal("0.01"))
    rupees, paise = int(abs(d)), int((abs(d) % 1) * 100)
    return ("-" if d < 0 else "") + "₹" + ig(rupees) + (f".{paise:02d}" if paise else "")


def fts(t: dt.datetime) -> str:
    return t.strftime("%d-%m-%Y %H:%M")


def fday(t) -> str:
    return t.strftime("%d-%m-%Y")


def fdur(sec: int, lang: str = "en") -> str:
    m, s = divmod(int(sec), 60)
    if lang == "ta":
        return f"{m} நிமி {s} வி" if m else f"{s} வி"
    return f"{m} min {s} s" if m else f"{s} s"


def fhm(sec: int) -> str:
    h, m = divmod(int(sec) // 60, 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def cell(v, cite=None, mono=False, tone=None, num=False) -> dict:
    out = {"v": v}
    if cite:
        out["cite"] = cite
    if mono:
        out["mono"] = True
    if tone:
        out["tone"] = tone
    if num:
        out["num"] = True
    return out


def col(en: str, ta: str, **kw) -> dict:
    return {"en": en, "ta": ta, **kw}


def describe(r: dict) -> dict:
    a, b, k = r["a_party"], r["b_party"], r["kind"]
    if k == "sms":
        return T(f"SMS from {a} to {b}", f"{a} இலிருந்து {b} க்கு SMS")
    if k == "fwd":
        return T(f"call forwarded from {a} to {b}, {fdur(r['duration_s'])}",
                 f"{a} இலிருந்து {b} க்கு மாற்றி அனுப்பிய அழைப்பு, {fdur(r['duration_s'], 'ta')}")
    return T(f"call from {a} to {b}, {fdur(r['duration_s'])}", f"{a} இலிருந்து {b} க்கு அழைப்பு, {fdur(r['duration_s'], 'ta')}")


DISCLAIMER = T("Indicators, not conclusions of guilt. Open the source rows before acting.",
               "இவை சுட்டிக்காட்டல்கள் மட்டுமே; குற்ற முடிவு அல்ல. நடவடிக்கைக்கு முன் மூலப் பதிவுகளைத் திறந்து பாருங்கள்.")


# ------------------------------------------------------------------ run context
class Run:
    def __init__(self, conn, case: dict):
        self.c, self.case, self.cid = conn, case, case["id"]
        self.steps: list[dict] = []
        self.figures: list[dict] = []
        self._facts = None

    def q(self, tool: str, sql: str, params=(), **args) -> list[dict]:
        t0 = time.perf_counter()
        rows = self.c.execute(sql, params).fetchall()
        self.steps.append({"tool": tool, "args": {k: str(v) for k, v in args.items()}, "rows": len(rows),
                           "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return rows

    def fig(self, en: str, ta: str, raw, **check):
        self.figures.append({"label": T(en, ta), "raw": raw, "check": check})
        return raw

    def fetch(self, table: str, ids) -> dict:
        ids = sorted({i for i in ids if i is not None})
        if not ids:
            return {}
        rows = self.q(f"{table}.fetch_rows", f"select * from {table} where case_id = %s and id = any(%s)",
                      (self.cid, ids), n=len(ids))
        return {r["id"]: r for r in rows}

    def cite(self, table: str, row: dict) -> dict:
        return self.cite_raw(table, row["id"], row["file_id"], row["src_row"])

    def cite_raw(self, table: str, rid: int, file_id: int, src_row: int) -> dict:
        return {"t": table, "id": rid, "file": self.facts["files"][file_id]["rel_path"], "row": src_row}

    @property
    def facts(self) -> dict:
        if self._facts is None:
            files = self.q("case.parsed_files", "select id, rel_path, confirmed_type, provider, target, holder, reg_mobile,"
                           " summary from files where case_id = %s and status = 'parsed' order by id", (self.cid,))
            memory = {r["key"]: r["value"] for r in
                      self.c.execute("select key, value from memory where case_id = %s", (self.cid,))}
            links = self.q("txn.match_transfers_by_ref", """
                select d.id d_id, d.file_id d_file, d.src_row d_row, c.id c_id, c.file_id c_file, c.src_row c_row,
                       d.account src, c.account dst, d.debit amount, d.ts d_ts, c.ts c_ts, d.ref, d.mode,
                       d.description d_desc
                from txn d join txn c on c.case_id = d.case_id and c.ref = d.ref and c.account <> d.account
                                      and c.credit = d.debit
                where d.case_id = %s and d.debit > 0 and d.ref is not null order by d.ts""", (self.cid,))
            targets = {f["target"]: f for f in files if f["confirmed_type"] == "cdr" and f["target"]}
            accounts = {f["target"]: f for f in files if f["confirmed_type"] == "bank" and f["target"]}
            out = defaultdict(Decimal)
            for link in links:
                out[link["src"]] += link["amount"]
            source = max(out, key=out.get) if out else None
            cm = memory.get("complainant mobile")
            for acc, f in accounts.items():
                if cm and f["reg_mobile"] == cm and out.get(acc):
                    source = acc
            main = max(targets.values(), key=lambda f: f["summary"]["imported"])["target"] if targets else None
            self._facts = {"files": {f["id"]: f for f in files}, "targets": targets, "accounts": accounts,
                           "links": links, "memory": memory, "source": source, "main": main, "complainant": cm}
        return self._facts

    def acc_label(self, acc: str) -> dict:
        f = self.facts["accounts"].get(acc)
        if f:
            return T(f"{f['provider']} a/c {acc} ({f['holder']})", f"{f['provider']} கணக்கு {acc} ({f['holder']})")
        return T(f"a/c {acc}", f"கணக்கு {acc}")

    def roles(self, number: str | None) -> dict:
        F, out = self.facts, []
        if number and number == F["complainant"]:
            out.append(T("Complainant's mobile", "புகார்தாரர் கைபேசி"))
        for acc, f in F["accounts"].items():
            if number and f["reg_mobile"] == number:
                out.append(T(f"Regd. mobile of {f['provider']} a/c {acc} ({f['holder']})",
                             f"{f['provider']} கணக்கு {acc} ({f['holder']}) பதிவு கைபேசி"))
        if number in F["targets"]:
            p = F["targets"][number]["provider"]
            out.append(T(f"CDR target ({p})", f"CDR இலக்கு எண் ({p})"))
        return T("; ".join(r["en"] for r in out), "; ".join(r["ta"] for r in out))

    def elsewhere(self, kind: str, values) -> dict:
        values = sorted({v for v in values if v})
        if not values:
            return {}
        rows = self.q("index.other_cases", "select e.value, c.cr_no from entities e join cases c on c.id = e.case_id"
                      " where e.kind = %s and e.value = any(%s) and e.case_id <> %s group by e.value, c.cr_no"
                      " order by c.cr_no", (kind, values, self.cid), kind=kind, values=len(values))
        out = defaultdict(list)
        for r in rows:
            out[r["value"]].append(r["cr_no"])
        return out


def args(plan: dict) -> dict:
    e = plan.get("entities") or {}
    ph = e.get("phones") or []
    return {"number": ph[0] if ph else None, "number2": ph[1] if len(ph) > 1 else None,
            "account": (e.get("accounts") or [None])[0], "imei": (e.get("imeis") or [None])[0], "hours": e.get("hours")}


def pack(run: Run, plan: dict, status: str, summary: dict, findings=(), headline=None, count=None, followups=()) -> dict:
    t0 = time.perf_counter()
    ver = verifier.verify(run.c, run.cid, run.figures)
    ver["ms"] = round((time.perf_counter() - t0) * 1000, 1)
    if ver["passed"] < ver["checked"]:
        bad = ver["checked"] - ver["passed"]
        status = "withheld"
        summary = T("Answer withheld: a figure did not match the source rows.",
                    "பதில் நிறுத்தி வைக்கப்பட்டது: ஒரு எண்ணிக்கை மூலப் பதிவுகளுடன் பொருந்தவில்லை.")
        findings = [{"kind": "refusal", "title": T("Verification failed", "சரிபார்ப்பு தோல்வி"),
                     "text": T(f"{bad} figure(s) did not match the source rows, so nothing is shown.",
                               f"{bad} எண்ணிக்கை(கள்) மூலப் பதிவுகளுடன் பொருந்தவில்லை; எனவே எதுவும் காட்டப்படவில்லை.")}]
    return {"intent": plan["intent"], "status": status, "lang": plan.get("lang", "en"), "summary": summary,
            "findings": list(findings), "verification": ver,
            "trace": {"planner": plan.get("planner", "rules"), "matched": plan.get("matched"),
                      "understood": plan.get("understood"), "entities": plan.get("entities"),
                      "followup": plan.get("followup", False), "steps": run.steps},
            "followups": [f for f in followups if f], "headline": headline, "count": count,
            "disclaimer": DISCLAIMER if status == "answered" else None}


def refuse(run, plan, en, ta, followups=(), title=None) -> dict:
    title = title or T("Cannot answer", "பதில் தர இயலாது")
    return pack(run, plan, "refused", T(en, ta), [{"kind": "refusal", "title": title, "text": T(en, ta)}],
                followups=followups)


def suggestions(run) -> list[dict]:
    main = run.facts["main"] or ""
    return [T("Where did the money go?", "பணம் எங்கே சென்றது?"),
            T("Which calls came just before each payment?", "ஒவ்வொரு பணப் பரிமாற்றத்துக்கும் முன் வந்த அழைப்புகள் எவை?"),
            T(f"Top contacts of {main}", f"{main} யாருடன் அதிகம் தொடர்பு கொண்டது?"),
            T("What should I do next?", "அடுத்து என்ன செய்ய வேண்டும்?")]


# ------------------------------------------------------------------ shared queries
def payment_pairs(run: Run, window: int = 30) -> list[dict]:
    """Each debit from a statement account, paired with the latest call to that account's registered
    mobile that ended at most `window` minutes earlier."""
    return run.q("link.calls_before_debits", """
        with acc as (select target account, reg_mobile from files
                     where case_id = %(c)s and confirmed_type = 'bank' and status = 'parsed' and reg_mobile is not null)
        select t.id t_id, t.file_id t_file, t.src_row t_row, t.account, acc.reg_mobile, t.ts t_ts, t.debit,
               t.cp_name, t.cp_account, t.ref, t.mode,
               k.id k_id, k.file_id k_file, k.src_row k_row, k.target, k.a_party, k.b_party, k.ts k_ts, k.duration_s,
               round(extract(epoch from (t.ts - (k.ts + make_interval(secs => k.duration_s)))) / 60.0, 1) gap_min
        from txn t
        join acc on acc.account = t.account
        join lateral (
            select * from cdr k
            where k.case_id = t.case_id and k.other = acc.reg_mobile and k.kind <> 'sms'
              and k.ts + make_interval(secs => k.duration_s) <= t.ts
              and k.ts + make_interval(secs => k.duration_s) >= t.ts - make_interval(mins => %(w)s)
            order by k.ts desc limit 1) k on true
        where t.case_id = %(c)s and t.debit >= 1000 and t.mode in ('UPI', 'IMPS', 'NEFT', 'RTGS')
        order by t.ts""", {"c": run.cid, "w": window}, window_minutes=window)


def recipient(u: dict, back: set) -> tuple[str, str, dict]:
    if u["ref"] in back:
        return "back", "back", T("sent back to the source account", "மூலக் கணக்குக்கே திருப்பி அனுப்பப்பட்டது")
    if u["mode"] == "ATM":
        return "cash", "cash", T("ATM cash withdrawal", "ATM ரொக்கப் பணம் எடுப்பு")
    bank = desc_bank(u["description"]) or ""
    acc = u["cp_account"] or "?"
    name = u["cp_name"] or "?"
    return "transfer", acc, T(f"{name} ({bank} a/c {acc})".replace(" ( a/c", " (a/c"),
                              f"{name} ({bank} கணக்கு {acc})".replace(" ( கணக்கு", " (கணக்கு"))


def trail_data(run: Run, src: str | None = None) -> dict | None:
    F = run.facts
    src = src if src in F["accounts"] else F["source"]
    if not src:
        return None
    stage1 = [link for link in F["links"] if link["src"] == src]
    if not stage1:
        return None
    dsts = list(dict.fromkeys(link["dst"] for link in stage1))
    episodes = []
    for dst in dsts:
        ledger = run.q("txn.account_ledger", "select * from txn where case_id = %s and account = %s order by ts, src_row",
                       (run.cid, dst), account=dst)
        pos = {t["id"]: i for i, t in enumerate(ledger)}
        back = {link["ref"] for link in F["links"] if link["src"] == dst and link["dst"] == src}
        for link in (x for x in stage1 if x["dst"] == dst):
            i = pos[link["c_id"]]
            credit, onward = ledger[i], []
            for u in ledger[i + 1:]:
                if u["ts"] > credit["ts"] + dt.timedelta(hours=2) or u["credit"] >= 10000:
                    break       # outside the 2-hour window, or the next real inflow begins
                if u["debit"] > 0 and (u["debit"] >= 5000 or u["ref"] in back):
                    onward.append(u)
            episodes.append({"link": link, "credit": credit, "onward": onward, "back": back, "dst": dst})
    return {"src": src, "dsts": dsts, "episodes": episodes}


# ------------------------------------------------------------------ handlers
def h_money_trail(run: Run, plan: dict) -> dict:
    a = args(plan)
    data = trail_data(run, a["account"])
    if not data:
        return refuse(run, plan, "No transfer between two statement accounts could be matched by reference number, so "
                      "there is no money trail to follow yet. Import the statements of both accounts.",
                      "இரண்டு கணக்கு அறிக்கைகளுக்கு இடையே குறிப்பு எண் மூலம் பொருந்தும் பரிமாற்றம் இல்லை; எனவே பணப் "
                      "பாதையைக் காட்ட இயலாது. இரு கணக்குகளின் அறிக்கைகளையும் இறக்குமதி செய்யுங்கள்.")
    src = data["src"]
    sl = run.acc_label(src)
    en_parts, ta_parts, findings = [], [], []
    for dst in data["dsts"]:
        eps = [e for e in data["episodes"] if e["dst"] == dst]
        dl = run.acc_label(dst)
        d_ids = [e["link"]["d_id"] for e in eps]
        total = run.fig(f"Sent from {src} to {dst}", f"{src} இலிருந்து {dst} க்கு", sum(e["link"]["amount"] for e in eps),
                        op="sum", table="txn", field="debit", ids=d_ids)
        n = run.fig(f"Transfers {src} to {dst}", f"{src} → {dst} பரிமாற்றங்கள்", len(d_ids), op="count", table="txn", ids=d_ids)
        first, last = eps[0]["link"]["d_ts"], eps[-1]["link"]["d_ts"]
        groups: dict[tuple, list] = defaultdict(list)
        labels: dict[tuple, dict] = {}
        rows1, rows2 = [], []
        for e in eps:
            link = e["link"]
            delay = int((link["c_ts"] - link["d_ts"]).total_seconds())
            rows1.append({"cells": [
                cell(fts(link["d_ts"]), cite=run.cite_raw("txn", link["d_id"], link["d_file"], link["d_row"])),
                cell(inr(link["amount"]), num=True, tone="risk"), cell(link["mode"]), cell(link["ref"], mono=True),
                cell(fts(link["c_ts"]), cite=run.cite_raw("txn", link["c_id"], link["c_file"], link["c_row"])),
                cell(T(f"{delay} s", f"{delay} வி"))]})
            for u in e["onward"]:
                kind, key, label = recipient(u, e["back"])
                groups[(kind, key)].append(u)
                labels[(kind, key)] = label
                mins = run.fig(f"Minutes from credit to onward debit (row {u['src_row']})",
                               f"பணம் வந்ததிலிருந்து வெளியேறும் வரை நிமிடங்கள் (வரி {u['src_row']})",
                               verifier._minutes((u["ts"] - e["credit"]["ts"]).total_seconds()),
                               op="between", a=e["credit"]["id"], b=u["id"])
                rows2.append({"cells": [
                    cell(fts(e["credit"]["ts"]), cite=run.cite("txn", e["credit"])), cell(inr(e["credit"]["credit"]), num=True),
                    cell(fts(u["ts"]), cite=run.cite("txn", u)), cell(inr(u["debit"]), num=True, tone="risk"),
                    cell(label), cell(u["mode"]), cell(T(f"+{mins} min", f"+{mins} நிமி"), num=True)]})
        onward_ids = [u["id"] for (kind, _), us in groups.items() if kind != "back" for u in us]
        onward_total = run.fig("Moved onward within 2 hours", "2 மணி நேரத்துக்குள் வெளியே சென்றது",
                               sum((u["debit"] for (k, _), us in groups.items() if k != "back" for u in us), Decimal(0)),
                               op="sum", table="txn", field="debit", ids=onward_ids)
        flags = run.elsewhere("account", [key for (kind, key) in groups if kind == "transfer"])
        rec_rows, en_bits, ta_bits, back_bits = [], [], [], []
        for (kind, key), us in sorted(groups.items(), key=lambda kv: -sum(u["debit"] for u in kv[1])):
            amt = run.fig(f"Total to {labels[(kind, key)]['en']}", f"{labels[(kind, key)]['ta']} க்கு மொத்தம்",
                          sum(u["debit"] for u in us), op="sum", table="txn", field="debit", ids=[u["id"] for u in us])
            in_folder = key in run.facts["accounts"]
            rec_rows.append({"cells": [cell(labels[(kind, key)]), cell(ig(len(us)), num=True),
                                       cell(inr(amt), num=True, tone="risk"),
                                       cell(T("Yes", "ஆம்") if in_folder else T("No — request it", "இல்லை — கோருங்கள்"),
                                            tone=None if in_folder or kind != "transfer" else "info"),
                                       cell(", ".join(flags.get(key, [])) or "—", tone="risk" if flags.get(key) else None)]})
            if kind == "cash":
                en_bits.append(f"{inr(amt)} withdrawn in cash at an ATM")
                ta_bits.append(f"ATM-இல் ரொக்கமாக {inr(amt)}")
            elif kind == "back":
                purpose = us[0]["description"].split("/")[-1].strip()
                holder = run.facts["accounts"].get(src, {}).get("holder") or src
                back_bits.append((f" {inr(amt)} came back to {holder} as '{purpose}'.",
                                  f" '{purpose}' என்ற பெயரில் {inr(amt)} {holder} க்கே திரும்ப வந்தது."))
            else:
                en_bits.append(f"{inr(amt)} to {labels[(kind, key)]['en']}")
                ta_bits.append(f"{labels[(kind, key)]['ta']} க்கு {inr(amt)}")
        en = (f"{inr(total)} went from {sl['en']} to {dl['en']} in {n} transfers between {fday(first)} and {fday(last)}. ")
        ta = (f"{sl['ta']} இலிருந்து {fday(first)} முதல் {fday(last)} வரை {n} பரிமாற்றங்களில் {inr(total)} "
              f"{dl['ta']} க்குச் சென்றது. ")
        if onward_total:
            en += f"Within 2 hours of each arrival, {inr(onward_total)} moved on: " + "; ".join(en_bits) + "."
            ta += f"ஒவ்வொரு தொகையும் வந்த 2 மணி நேரத்துக்குள் {inr(onward_total)} வெளியே சென்றது: " + "; ".join(ta_bits) + "."
        else:
            en += "No onward debit of ₹5,000 or more followed within 2 hours."
            ta += "2 மணி நேரத்துக்குள் ₹5,000 அல்லது அதற்கு மேல் வெளியே செல்லவில்லை."
        for b_en, b_ta in back_bits:
            en += b_en
            ta += b_ta
        en_parts.append(en)
        ta_parts.append(ta)
        findings.append({"kind": "fact", "title": T(f"Step 1 · {sl['en']} → {dl['en']}", f"படி 1 · {sl['ta']} → {dl['ta']}"),
                         "text": T("Matched by the same UPI/IMPS reference number in both statements.",
                                   "இரு அறிக்கைகளிலும் உள்ள ஒரே UPI/IMPS குறிப்பு எண் மூலம் பொருத்தப்பட்டது."),
                         "table": {"columns": [col("Sent", "அனுப்பியது"), col("Amount", "தொகை", num=True), col("Mode", "முறை"),
                                               col("Reference", "குறிப்பு எண்", mono=True), col("Credited", "வரவு வைத்தது"),
                                               col("Delay", "தாமதம்")], "rows": rows1}})
        if rows2:
            findings.append({"kind": "indicator", "title": T(f"Step 2 · money leaving {dst}", f"படி 2 · {dst} இலிருந்து வெளியேறிய பணம்"),
                             "text": T("Debits of ₹5,000 or more within 2 hours of each credit, before the next large credit. "
                                       "Small 'reward' payments back to the sender before bigger demands are a known pattern "
                                       "in task-based frauds.",
                                       "ஒவ்வொரு வரவுக்கும் 2 மணி நேரத்துக்குள், அடுத்த பெரிய வரவுக்கு முன், ₹5,000 அல்லது அதற்கு "
                                       "மேற்பட்ட பற்றுகள். பெரிய தொகை கேட்பதற்கு முன் சிறிய 'வெகுமதி' திருப்பி அனுப்புவது "
                                       "டாஸ்க் மோசடிகளில் அறியப்பட்ட முறை."),
                             "table": {"columns": [col("Credit at", "வரவு நேரம்"), col("Credit", "வரவு", num=True),
                                                   col("Debit at", "பற்று நேரம்"), col("Debit", "பற்று", num=True),
                                                   col("To", "யாருக்கு"), col("Mode", "முறை"), col("After", "இடைவெளி", num=True)],
                                       "rows": rows2}})
            findings.append({"kind": "fact", "title": T("Where it went", "பணம் சென்ற இடங்கள்"),
                             "table": {"columns": [col("Recipient", "பெறுநர்"), col("Debits", "பற்றுகள்", num=True),
                                                   col("Total", "மொத்தம்", num=True),
                                                   col("Statement in folder?", "அறிக்கை கோப்புறையில் உள்ளதா?"),
                                                   col("Other cases", "பிற வழக்குகள்")], "rows": rec_rows}})
    return pack(run, plan, "answered", T(" ".join(en_parts), " ".join(ta_parts)), findings,
                followups=[T("What should I do next?", "அடுத்து என்ன செய்ய வேண்டும்?"),
                           T("Which calls came just before each payment?",
                             "ஒவ்வொரு பணப் பரிமாற்றத்துக்கும் முன் வந்த அழைப்புகள் எவை?"),
                           T("Common data with other cases", "பிற வழக்குகளுடன் பொதுவான தகவல்")])


def h_before_payment(run: Run, plan: dict, window: int = 30) -> dict:
    pairs = payment_pairs(run, window)
    if not pairs:
        return pack(run, plan, "answered", T(
            f"No transfer came within {window} minutes after a call with the account's registered mobile.",
            f"கணக்கின் பதிவு கைபேசியுடன் அழைப்பு முடிந்த {window} நிமிடங்களுக்குள் எந்தப் பரிமாற்றமும் நடக்கவில்லை."),
            headline=T("No call came just before a payment", "பணப் பரிமாற்றத்துக்கு முன் அழைப்பு இல்லை"), count=0)
    by_acc = defaultdict(list)
    for p in pairs:
        by_acc[p["account"]].append(p)
    totals = {r["account"]: r["n"] for r in run.q("txn.outgoing_transfers", """
        select account, count(*) n from txn where case_id = %s and debit >= 1000
          and mode in ('UPI', 'IMPS', 'NEFT', 'RTGS') and account = any(%s) group by account""",
        (run.cid, list(by_acc)), accounts=len(by_acc))}
    en, ta, findings, best = [], [], [], 0
    for acc, ps in by_acc.items():
        al = run.acc_label(acc)
        ids = [p["t_id"] for p in ps]
        n = run.fig(f"Transfers from {acc} after a call", f"அழைப்புக்குப் பின் {acc} பரிமாற்றங்கள்", len(ids),
                    op="count", table="txn", ids=ids)
        amt = run.fig(f"Total of those transfers from {acc}", f"{acc} அந்தப் பரிமாற்றங்களின் மொத்தம்",
                      sum(p["debit"] for p in ps), op="sum", table="txn", field="debit", ids=ids)
        rows = []
        for p in ps:
            gap = run.fig(f"Minutes from call end to transfer (row {p['t_row']})",
                          f"அழைப்பு முடிவிலிருந்து பரிமாற்றம் வரை நிமிடங்கள் (வரி {p['t_row']})", p["gap_min"],
                          op="gap", call=p["k_id"], txn=p["t_id"])
            rows.append({"cells": [
                cell(fts(p["k_ts"]), cite=run.cite_raw("cdr", p["k_id"], p["k_file"], p["k_row"])),
                cell(f"{p['a_party']} → {p['b_party']}", mono=True), cell(T(fdur(p["duration_s"]), fdur(p["duration_s"], "ta"))),
                cell(T(f"{gap} min", f"{gap} நிமி"), num=True, tone="risk"),
                cell(fts(p["t_ts"]), cite=run.cite_raw("txn", p["t_id"], p["t_file"], p["t_row"])),
                cell(inr(p["debit"]), num=True, tone="risk"), cell(p["cp_name"] or p["cp_account"] or "—")]})
        callers = " / ".join(sorted({p["target"] for p in ps}))
        gmin, gmax = min(p["gap_min"] for p in ps), max(p["gap_min"] for p in ps)
        mob = ps[0]["reg_mobile"]
        total_n = totals.get(acc, n)
        en.append(f"{n} of the {total_n} transfers out of {al['en']} came {gmin}–{gmax} minutes after a call between "
                  f"{callers} and {mob} (the account's registered mobile) ended. These {n} transfers total {inr(amt)}.")
        ta.append(f"{al['ta']} இலிருந்து சென்ற {total_n} பரிமாற்றங்களில் {n}, {mob} (கணக்கின் பதிவு கைபேசி) உடன் "
                  f"{callers} பேசிய அழைப்பு முடிந்த {gmin}–{gmax} நிமிடங்களுக்குள் நடந்தன. இவற்றின் மொத்தம் {inr(amt)}.")
        best = max(best, n)
        findings.append({"kind": "indicator", "title": T(f"Call, then payment · {al['en']}", f"அழைப்பு, பின் பணம் · {al['ta']}"),
                         "text": T(f"Latest call to {mob} that ended within {window} minutes before each transfer.",
                                   f"ஒவ்வொரு பரிமாற்றத்துக்கும் முன் {window} நிமிடங்களுக்குள் முடிந்த {mob} அழைப்பு."),
                         "table": {"columns": [col("Call at", "அழைப்பு நேரம்"), col("From → to", "யாரிடமிருந்து → யாருக்கு", mono=True),
                                               col("Talk time", "பேச்சு நேரம்"), col("Gap", "இடைவெளி", num=True),
                                               col("Paid at", "பணம் அனுப்பிய நேரம்"), col("Amount", "தொகை", num=True),
                                               col("Paid to", "யாருக்கு")], "rows": rows}})
    return pack(run, plan, "answered", T(" ".join(en), " ".join(ta)), findings,
                headline=T(f"{best} payments came minutes after a call", f"{best} பணப் பரிமாற்றங்கள் அழைப்பு முடிந்த சில நிமிடங்களில்"),
                count=best, followups=[T("Where did the money go?", "பணம் எங்கே சென்றது?"),
                                       T("Were any calls forwarded?", "ஏதேனும் அழைப்புகள் மாற்றி அனுப்பப்பட்டனவா?")])


def h_pass_through(run: Run, plan: dict, window: int = 60, min_credit: int = 10000) -> dict:
    a = args(plan)
    rows = run.q("txn.credit_then_debit", """
        select c.id, c.file_id, c.src_row, c.account, c.ts, c.credit, coalesce(o.out_amt, 0) out_amt, o.out_ids, o.last_ts
        from txn c left join lateral (
            select sum(d.debit) out_amt, array_agg(d.id order by d.ts) out_ids, max(d.ts) last_ts from txn d
            where d.case_id = c.case_id and d.account = c.account and d.debit > 0
              and d.ts > c.ts and d.ts <= c.ts + make_interval(mins => %(w)s)) o on true
        where c.case_id = %(c)s and c.credit >= %(m)s and (%(a)s::text is null or c.account = %(a)s)
        order by c.account, c.ts""", {"c": run.cid, "w": window, "m": min_credit, "a": a["account"]},
        window_minutes=window, min_credit=min_credit, account=a["account"] or "all")
    cm = run.facts["complainant"]
    # a complainant paying borrowed money on to the fraudster is not a mule sign; their account is still checked when named
    own = {acc for acc, f in run.facts["accounts"].items() if cm and f["reg_mobile"] == cm}
    hits = [r for r in rows if r["out_amt"] >= r["credit"] * Decimal("0.8") and (a["account"] or r["account"] not in own)]
    if not hits:
        return pack(run, plan, "answered", T(
            f"No credit of ₹{ig(min_credit)} or more was mostly (80%+) paid out within {window} minutes.",
            f"₹{ig(min_credit)} அல்லது அதற்கு மேல் வந்த எந்தத் தொகையும் {window} நிமிடங்களுக்குள் 80% அல்லது அதற்கு மேல் வெளியேறவில்லை."),
            headline=T("No fast in-and-out money", "வந்த உடனே வெளியேறிய பணம் இல்லை"), count=0)
    by_acc = defaultdict(list)
    for r in hits:
        by_acc[r["account"]].append(r)
    en, ta, findings = [], [], []
    for acc, rs in sorted(by_acc.items(), key=lambda kv: -len(kv[1])):
        al = run.acc_label(acc)
        k = run.fig(f"Fast in-and-out events in {acc}", f"{acc} வந்த உடனே வெளியேற்றம்", len(rs), op="count", table="txn",
                    ids=[r["id"] for r in rs])
        table_rows = []
        for r in rs:
            out = run.fig(f"Paid out within {window} min of row {r['src_row']}", f"வரி {r['src_row']} க்குப் பின் {window} நிமிடத்துக்குள் வெளியேறியது",
                          r["out_amt"], op="sum", table="txn", field="debit", ids=r["out_ids"])
            pct = int(out * 100 / r["credit"])
            table_rows.append({"cells": [cell(fts(r["ts"]), cite=run.cite("txn", r)), cell(inr(r["credit"]), num=True),
                                         cell(inr(out), num=True, tone="risk"), cell(f"{pct}%", num=True),
                                         cell(T(f"by {r['last_ts']:%H:%M}", f"{r['last_ts']:%H:%M} க்குள்"))]})
        tin = sum(r["credit"] for r in rs)
        tout = sum(r["out_amt"] for r in rs)
        en.append(f"{al['en']}: {k} {'time' if k == 1 else 'times'}, 80% or more of a credit of ₹{ig(min_credit)}+ left within {window} minutes "
                  f"({inr(tin)} in, {inr(tout)} out).")
        ta.append(f"{al['ta']}: ₹{ig(min_credit)} அல்லது அதற்கு மேல் வந்த தொகையில் 80% அல்லது அதற்கு மேல் {window} "
                  f"நிமிடங்களுக்குள் வெளியேறியது — {k} முறை ({inr(tin)} வரவு, {inr(tout)} பற்று).")
        findings.append({"kind": "indicator", "title": T(f"Money in, money out · {al['en']}", f"வந்ததும் வெளியேறியது · {al['ta']}"),
                         "table": {"columns": [col("Credit at", "வரவு நேரம்"), col("Credit", "வரவு", num=True),
                                               col(f"Out in {window} min", f"{window} நிமி-க்குள் வெளியேறியது", num=True),
                                               col("Share", "பங்கு", num=True), col("Last debit", "கடைசி பற்று")],
                                   "rows": table_rows}})
    findings.append({"kind": "note", "title": T("How to read this", "எப்படிப் புரிந்துகொள்வது"),
                     "text": T("Fast in-and-out movement is typical of mule accounts but also of some business accounts.",
                               "வந்த உடனே பணம் வெளியேறுவது கூலிக் கணக்குகளில் (mule) வழக்கம்; சில வணிகக் கணக்குகளிலும் இருக்கலாம்.")})
    top_acc, top = max(by_acc.items(), key=lambda kv: len(kv[1]))
    return pack(run, plan, "answered", T(" ".join(en), " ".join(ta)), findings,
                headline=T(f"a/c {top_acc}: money out within {window} min, {len(top)} {'time' if len(top) == 1 else 'times'}",
                           f"கணக்கு {top_acc}: {window} நிமிடத்துக்குள் வெளியேற்றம், {len(top)} முறை"),
                count=len(top), followups=[T("Where did the money go?", "பணம் எங்கே சென்றது?"),
                                           T("Round-figure transactions", "முழு ஆயிரங்களில் உள்ள பரிவர்த்தனைகள்")])


def h_round(run: Run, plan: dict, unit: int = 5000, min_amt: int = 10000) -> dict:
    rows = run.q("txn.round_amounts", """
        select id, file_id, src_row, account, ts, debit, credit, description, greatest(debit, credit) amt,
               mod(greatest(debit, credit), %(u)s) = 0 is_round
        from txn where case_id = %(c)s and greatest(debit, credit) >= %(m)s order by account, ts""",
        {"c": run.cid, "u": unit, "m": min_amt}, unit=unit, min_amount=min_amt)
    by_acc = defaultdict(list)
    for r in rows:
        by_acc[r["account"]].append(r)
    en, ta, findings, best, best_acc = [], [], [], 0, None
    for acc, rs in by_acc.items():
        rnd = [r for r in rs if r["is_round"]]
        if not rnd:
            continue
        al = run.acc_label(acc)
        k = run.fig(f"Round-figure transactions in {acc}", f"{acc} முழு ஆயிரத் தொகைகள்", len(rnd), op="count",
                    table="txn", ids=[r["id"] for r in rnd])
        en.append(f"{al['en']}: {k} of its {len(rs)} transactions of ₹{ig(min_amt)}+ are exact multiples of ₹{ig(unit)}.")
        ta.append(f"{al['ta']}: ₹{ig(min_amt)}+ மதிப்புள்ள {len(rs)} பரிவர்த்தனைகளில் {k}, ₹{ig(unit)}-இன் சரியான மடங்குகள்.")
        if k > best:
            best, best_acc = k, acc
        findings.append({"kind": "indicator", "title": T(f"Round figures · {al['en']}", f"முழு ஆயிரங்கள் · {al['ta']}"),
                         "table": {"columns": [col("Date", "தேதி"), col("Debit", "பற்று", num=True), col("Credit", "வரவு", num=True),
                                               col("Description", "விவரம்", mono=True)],
                                   "rows": [{"cells": [cell(fts(r["ts"]), cite=run.cite("txn", r)),
                                                       cell(inr(r["debit"]) if r["debit"] else "", num=True),
                                                       cell(inr(r["credit"]) if r["credit"] else "", num=True),
                                                       cell(r["description"], mono=True)]} for r in rnd]}})
    if not best:
        return pack(run, plan, "answered", T("No round-figure transactions of ₹10,000 or more.",
                                             "₹10,000 அல்லது அதற்கு மேற்பட்ட முழு ஆயிரத் தொகைகள் இல்லை."),
                    headline=T("No round-figure transactions", "முழு ஆயிரத் தொகைகள் இல்லை"), count=0)
    findings.append({"kind": "note", "title": T("How to read this", "எப்படிப் புரிந்துகொள்வது"),
                     "text": T("Round amounts are common in scam payouts but also in everyday life. Read with other indicators.",
                               "மோசடிப் பணப் பரிமாற்றங்களில் முழு ஆயிரத் தொகைகள் அதிகம்; அன்றாட வாழ்விலும் உண்டு. பிற சுட்டிகளுடன் சேர்த்துப் பாருங்கள்.")})
    return pack(run, plan, "answered", T(" ".join(en), " ".join(ta)), findings,
                headline=T(f"a/c {best_acc}: {best} round-figure transactions", f"கணக்கு {best_acc}: {best} முழு ஆயிரத் தொகைகள்"),
                count=best)


def h_forwarding(run: Run, plan: dict) -> dict:
    rows = run.q("cdr.forwarded_calls", "select * from cdr where case_id = %s and kind = 'fwd' order by ts", (run.cid,))
    if not rows:
        return pack(run, plan, "answered", T("No forwarded calls in the imported CDRs.", "இறக்குமதி செய்த CDR களில் மாற்றி அனுப்பிய அழைப்புகள் இல்லை."),
                    headline=T("No call forwarding", "அழைப்பு மாற்றி அனுப்புதல் இல்லை"), count=0)
    groups = defaultdict(list)
    for r in rows:
        groups[(r["target"], r["other"])].append(r)
    en, ta = [], []
    for (t, o), rs in groups.items():
        n = run.fig(f"Calls to {t} forwarded to {o}", f"{t} → {o} மாற்றி அனுப்பிய அழைப்புகள்", len(rs), op="agg", table="cdr",
                    agg="count", where={"target": t, "other": o, "kind": "fwd"})
        role = run.roles(o)
        en.append(f"{n} calls to {t} were forwarded to {o}{' (' + role['en'] + ')' if role['en'] else ''} between "
                  f"{fts(rs[0]['ts'])} and {fts(rs[-1]['ts'])}.")
        ta.append(f"{t} க்கு வந்த {n} அழைப்புகள் {fts(rs[0]['ts'])} முதல் {fts(rs[-1]['ts'])} வரை {o} க்கு மாற்றி அனுப்பப்பட்டன.")
    finding = {"kind": "indicator", "title": T("Forwarded calls", "மாற்றி அனுப்பிய அழைப்புகள்"),
               "text": T("Forwarding lets one person answer calls made to another SIM.",
                         "ஒரு SIM-க்கு வரும் அழைப்புகளை வேறொருவர் பெற அழைப்பு மாற்றி அனுப்புதல் உதவும்."),
               "table": {"columns": [col("Time", "நேரம்"), col("SIM", "SIM", mono=True), col("Forwarded to", "மாற்றி அனுப்பியது", mono=True),
                                     col("Duration", "நேரம்")],
                         "rows": [{"cells": [cell(fts(r["ts"]), cite=run.cite("cdr", r)), cell(r["target"], mono=True),
                                             cell(r["other"], mono=True, tone="risk"),
                                             cell(T(fdur(r["duration_s"]), fdur(r["duration_s"], "ta")))]} for r in rows]}}
    (t, o), rs = max(groups.items(), key=lambda kv: len(kv[1]))
    return pack(run, plan, "answered", T(" ".join(en), " ".join(ta)), [finding],
                headline=T(f"{len(rs)} calls to {t} forwarded to {o}", f"{t} அழைப்புகள் {o} க்கு — {len(rs)} முறை"),
                count=len(rows), followups=[T(f"Profile of {o}", f"{o} பற்றிய விவரம்"),
                                            T("What should I do next?", "அடுத்து என்ன செய்ய வேண்டும்?")])


def h_night(run: Run, plan: dict) -> dict:
    a = args(plan)
    h1, h2 = a["hours"] or (2, 4)
    hrs = list(range(h1, h2))
    number = a["number"]
    sql = ("select id, file_id, src_row, target, other, a_party, b_party, kind, direction, ts, duration_s from cdr"
           " where case_id = %s and extract(hour from ts)::int = any(%s)")
    params = [run.cid, hrs]
    if number:
        sql += " and (target = %s or other = %s)"
        params += [number, number]
    rows = run.q("cdr.by_hour_window", sql + " order by ts", params, hours=f"{h1:02d}:00-{h2:02d}:00", number=number or "all")
    where = {"hour_in": hrs, **({"party": number} if number else {})}
    total = run.fig(f"Records between {h1} and {h2} am", f"இரவு {h1}–{h2} மணி பதிவுகள்", len(rows), op="agg", table="cdr",
                    agg="count", where=where)
    if not rows:
        return pack(run, plan, "answered", T(f"No calls or SMS between {h1} and {h2} am{' for ' + number if number else ''}.",
                                             f"இரவு {h1}–{h2} மணிக்குள் {number + ' தொடர்பான ' if number else ''}அழைப்போ SMS-ஓ இல்லை."),
                    headline=T("No night-time calls", "இரவு நேர அழைப்புகள் இல்லை"), count=0)

    def party(r):
        return r["other"] if not number or r["target"] == number else r["target"]
    by = defaultdict(list)
    for r in rows:
        by[party(r)].append(r)
    ranked = sorted(by.items(), key=lambda kv: -len(kv[1]))
    top, top_rows = ranked[0]
    flags = run.elsewhere("phone", [p for p, _ in ranked[:10]])
    k = run.fig(f"Night records with {top}", f"{top} உடன் இரவுப் பதிவுகள்", len(top_rows), op="count", table="cdr",
                ids=[r["id"] for r in top_rows])
    targets = sorted({r["target"] for r in rows})
    role = run.roles(top)
    en = (f"{ig(total)} calls and SMS between {h1} and {h2} am{' involving ' + number if number else ''}, from "
          f"{len(targets)} CDR(s). {top} is in {ig(k)} of them{' (' + role['en'] + ')' if role['en'] else ''}.")
    ta = (f"இரவு {h1}–{h2} மணிக்குள் {number + ' தொடர்பான ' if number else ''}{ig(total)} அழைப்பு/SMS ({len(targets)} CDR). "
          f"அவற்றில் {ig(k)}, {top} உடன்{' (' + role['ta'] + ')' if role['ta'] else ''}.")
    if flags.get(top):
        en += f" {top} also appears in Cr. No. {', '.join(flags[top])}."
        ta += f" {top} எண் Cr. No. {', '.join(flags[top])} வழக்கிலும் உள்ளது."
    grouped = {"kind": "indicator", "title": T(f"Who was in touch between {h1} and {h2} am", f"இரவு {h1}–{h2} மணிக்குள் தொடர்பு கொண்டவர்கள்"),
               "table": {"columns": [col("Number", "எண்", mono=True), col("Known as", "அடையாளம்"), col("Records", "பதிவுகள்", num=True),
                                     col("With", "யாருடன்", mono=True), col("First", "முதல்"), col("Last", "கடைசி"),
                                     col("Other cases", "பிற வழக்குகள்")],
                         "rows": [{"cells": [cell(p, mono=True, tone="risk" if i == 0 else None), cell(run.roles(p)),
                                             cell(ig(len(rs)), num=True), cell(", ".join(sorted({r["target"] if r["target"] != p else r["other"] for r in rs})), mono=True),
                                             cell(fts(rs[0]["ts"]), cite=run.cite("cdr", rs[0])),
                                             cell(fts(rs[-1]["ts"]), cite=run.cite("cdr", rs[-1])),
                                             cell(", ".join(flags.get(p, [])) or "—", tone="risk" if flags.get(p) else None)]}
                                  for i, (p, rs) in enumerate(ranked[:10])]}}
    detail = {"kind": "fact", "title": T(f"All {len(rows)} records" if len(rows) <= 40 else f"First 40 of {len(rows)} records",
                                         f"அனைத்து {len(rows)} பதிவுகள்" if len(rows) <= 40 else f"{len(rows)} பதிவுகளில் முதல் 40"),
              "table": {"columns": [col("Time", "நேரம்"), col("What", "விவரம்")],
                        "rows": [{"cells": [cell(fts(r["ts"]), cite=run.cite("cdr", r)), cell(describe(r))]} for r in rows[:40]]}}
    return pack(run, plan, "answered", T(en, ta), [grouped, detail],
                headline=T(f"{total} night calls; {k} with {top}", f"{total} இரவு அழைப்புகள்; {k} {top} உடன்"), count=total,
                followups=[T(f"Profile of {top}", f"{top} பற்றிய விவரம்"),
                           T(f"First and last contact between {number or run.facts['main']} and {top}",
                             f"{number or run.facts['main']} – {top} முதல் மற்றும் கடைசி தொடர்பு")])


def h_imei(run: Run, plan: dict) -> dict:
    a = args(plan)
    rows = run.q("cdr.imei_by_sim", """
        select imei, target, count(*) n, min(ts) first_ts, max(ts) last_ts,
               (array_agg(id order by ts))[1] first_id, (array_agg(id order by ts desc))[1] last_id
        from cdr where case_id = %s and imei is not null group by imei, target order by imei, n desc""", (run.cid,))
    by = defaultdict(list)
    for r in rows:
        by[r["imei"]].append(r)
    if a["imei"]:
        chosen = {a["imei"]: by.get(a["imei"], [])}
    elif a["number"]:
        chosen = {i: rs for i, rs in by.items() if any(r["target"] == a["number"] for r in rs)}
    else:
        chosen = {i: rs for i, rs in by.items() if len(rs) > 1}
    if not any(chosen.values()):
        return pack(run, plan, "answered", T("No handset was used with more than one SIM in these CDRs.",
                                             "இந்த CDR களில் எந்தக் கைபேசியிலும் ஒன்றுக்கு மேற்பட்ட SIM பயன்படவில்லை."),
                    headline=T("No shared handset", "பகிர்ந்த கைபேசி இல்லை"), count=0)
    src = run.fetch("cdr", [r["first_id"] for rs in chosen.values() for r in rs] + [r["last_id"] for rs in chosen.values() for r in rs])
    en, ta, trows = [], [], []
    for imei, rs in chosen.items():
        for r in rs:
            run.fig(f"Records of {r['target']} on IMEI {imei}", f"IMEI {imei} இல் {r['target']} பதிவுகள்", r["n"], op="agg",
                    table="cdr", agg="count", where={"imei": imei, "target": r["target"]})
            trows.append({"cells": [cell(imei, mono=True, tone="risk" if len(rs) > 1 else None), cell(r["target"], mono=True),
                                    cell(ig(r["n"]), num=True), cell(fts(r["first_ts"]), cite=run.cite("cdr", src[r["first_id"]])),
                                    cell(fts(r["last_ts"]), cite=run.cite("cdr", src[r["last_id"]]))]})
        sims_en = "; ".join(f"{r['target']} ({ig(r['n'])} records, {fday(r['first_ts'])} to {fday(r['last_ts'])})" for r in rs)
        sims_ta = "; ".join(f"{r['target']} ({ig(r['n'])} பதிவுகள், {fday(r['first_ts'])} – {fday(r['last_ts'])})" for r in rs)
        en.append(f"Handset IMEI {imei} was used with {len(rs)} SIM(s): {sims_en}.")
        ta.append(f"IMEI {imei} கொண்ட கைபேசியில் {len(rs)} SIM(கள்) பயன்பட்டன: {sims_ta}.")
    shared = sum(1 for rs in chosen.values() if len(rs) > 1)
    return pack(run, plan, "answered", T(" ".join(en), " ".join(ta)),
                [{"kind": "indicator", "title": T("Handsets and SIMs", "கைபேசிகளும் SIM களும்"),
                  "text": T("One handset used with several SIMs usually means one person controls those numbers.",
                            "ஒரே கைபேசியில் பல SIM கள் பயன்பட்டால், அந்த எண்களை ஒருவரே கையாள்வதாக இருக்கலாம்."),
                  "table": {"columns": [col("IMEI", "IMEI", mono=True), col("SIM", "SIM", mono=True), col("Records", "பதிவுகள்", num=True),
                                        col("First", "முதல்"), col("Last", "கடைசி")], "rows": trows}}],
                headline=T(f"{shared} handset(s) used with more than one SIM", f"{shared} கைபேசி(கள்) பல SIM களுடன்"),
                count=shared, followups=[T("What should I do next?", "அடுத்து என்ன செய்ய வேண்டும்?")])


def h_spikes(run: Run, plan: dict) -> dict:
    a = args(plan)
    number = a["number"] if a["number"] in run.facts["targets"] else run.facts["main"]
    days = run.q("cdr.daily_counts", "select ts::date d, count(*) n from cdr where case_id = %s and target = %s group by 1 order by 1",
                 (run.cid, number), target=number)
    counts = [r["n"] for r in days]
    if len(counts) < 7:
        return pack(run, plan, "answered", T("Too few days of records to judge unusual activity.",
                                             "வழக்கத்துக்கு மாறானதை மதிப்பிட போதுமான நாட்கள் இல்லை."), count=0)
    med = statistics.median(counts)
    mad = statistics.median(abs(c - med) for c in counts) or 1
    spikes = [r for r in days if (r["n"] - med) / (1.4826 * mad) >= 6 and r["n"] >= 1.25 * med]
    if not spikes:
        return pack(run, plan, "answered", T(f"No unusual days for {number}: daily records stay near {ig(int(med))}.",
                                             f"{number} க்கு வழக்கத்துக்கு மாறான நாள் இல்லை: தினசரி பதிவுகள் சுமார் {ig(int(med))}."),
                    headline=T("No unusual days", "வழக்கத்துக்கு மாறான நாள் இல்லை"), count=0)
    for r in spikes:
        run.fig(f"Records of {number} on {fday(r['d'])}", f"{fday(r['d'])} அன்று {number} பதிவுகள்", r["n"], op="agg",
                table="cdr", agg="count", where={"target": number, "day": r["d"].isoformat()})
    en = (f"{number} had unusually high activity on {len(spikes)} day(s): "
          + ", ".join(f"{fday(r['d'])} ({ig(r['n'])} records)" for r in spikes) + f". A typical day has about {ig(int(med))}.")
    ta = (f"{number} இல் {len(spikes)} நாள்(கள்) வழக்கத்தை விட மிக அதிக செயல்பாடு: "
          + ", ".join(f"{fday(r['d'])} ({ig(r['n'])} பதிவுகள்)" for r in spikes) + f". வழக்கமான நாளில் சுமார் {ig(int(med))}.")
    peak = max(r["n"] for r in days)
    return pack(run, plan, "answered", T(en, ta),
                [{"kind": "indicator", "title": T(f"Records per day · {number}", f"நாள்தோறும் பதிவுகள் · {number}"),
                  "bars": [{"label": r["d"].strftime("%d-%m"), "value": r["n"], "hot": r in spikes} for r in days],
                  "text": T(f"Peak {ig(peak)} records in a day; typical {ig(int(med))}.",
                            f"ஒரு நாளில் அதிகபட்சம் {ig(peak)} பதிவுகள்; வழக்கமாக {ig(int(med))}.")}],
                headline=T(f"{len(spikes)} day(s) with unusual activity", f"{len(spikes)} நாள்(கள்) வழக்கத்துக்கு மாறான செயல்பாடு"),
                count=len(spikes), followups=[T(f"Top contacts of {number}", f"{number} யாருடன் அதிகம் தொடர்பு கொண்டது?")])


def h_top_contacts(run: Run, plan: dict, limit: int = 10) -> dict:
    a = args(plan)
    F = run.facts
    number = a["number"] or F["main"]
    if number not in F["targets"]:
        return h_profile(run, plan)
    prov = F["targets"][number]["provider"]
    rows = run.q("cdr.top_contacts", """
        select other, count(*) n, count(*) filter (where kind <> 'sms') calls, count(*) filter (where kind = 'sms') sms,
               coalesce(sum(duration_s), 0) dur, count(*) filter (where extract(hour from ts)::int in (2, 3)) night,
               min(ts) first_ts, max(ts) last_ts,
               (array_agg(id order by ts))[1] first_id, (array_agg(id order by ts desc))[1] last_id
        from cdr where case_id = %s and target = %s group by other order by n desc, other limit %s""",
        (run.cid, number, limit), target=number, limit=limit)
    src = run.fetch("cdr", [r["first_id"] for r in rows] + [r["last_id"] for r in rows])
    flags = run.elsewhere("phone", [r["other"] for r in rows])
    trows = []
    for i, r in enumerate(rows, 1):
        run.fig(f"Records {number}–{r['other']}", f"{number}–{r['other']} பதிவுகள்", r["n"], op="agg", table="cdr", agg="count",
                where={"target": number, "other": r["other"]})
        if r["night"]:
            run.fig(f"2–4 am records {number}–{r['other']}", f"இரவு 2–4 {number}–{r['other']}", r["night"], op="agg",
                    table="cdr", agg="count", where={"target": number, "other": r["other"], "hour_in": [2, 3]})
        trows.append({"cells": [cell(str(i), num=True), cell(r["other"], mono=True, tone="risk" if i == 1 else None),
                                cell(run.roles(r["other"])), cell(ig(r["n"]), num=True), cell(ig(r["calls"]), num=True),
                                cell(ig(r["sms"]), num=True), cell(fhm(r["dur"]), num=True),
                                cell(ig(r["night"]), num=True, tone="risk" if r["night"] else None),
                                cell(fts(r["first_ts"]), cite=run.cite("cdr", src[r["first_id"]])),
                                cell(fts(r["last_ts"]), cite=run.cite("cdr", src[r["last_id"]])),
                                cell(", ".join(flags.get(r["other"], [])) or "—", tone="risk" if flags.get(r["other"]) else None)]})
    top = rows[0]
    role = run.roles(top["other"])
    en = f"{number} ({prov} CDR) was in touch most with {top['other']}: {ig(top['n'])} calls and SMS"
    ta = f"{number} ({prov} CDR) அதிகம் தொடர்பு கொண்ட எண் {top['other']}: {ig(top['n'])} அழைப்பு மற்றும் SMS"
    if top["night"]:
        en += f", {ig(top['night'])} of them between 2 and 4 am"
        ta += f"; அவற்றில் {ig(top['night'])} இரவு 2–4 மணிக்குள்"
    if role["en"]:
        en += f" ({role['en']})"
        ta += f" ({role['ta']})"
    en, ta = en + ".", ta + "."
    if len(rows) > 1:
        en += f" Next is {rows[1]['other']} with {ig(rows[1]['n'])}."
        ta += f" அடுத்து {rows[1]['other']}: {ig(rows[1]['n'])}."
    if flags.get(top["other"]):
        en += f" {top['other']} also appears in Cr. No. {', '.join(flags[top['other']])}."
        ta += f" {top['other']} எண் Cr. No. {', '.join(flags[top['other']])} வழக்கிலும் உள்ளது."
    return pack(run, plan, "answered", T(en, ta),
                [{"kind": "fact", "title": T(f"Top {len(rows)} contacts of {number}", f"{number} இன் முதல் {len(rows)} தொடர்புகள்"),
                  "table": {"columns": [col("#", "#", num=True), col("Number", "எண்", mono=True), col("Known as", "அடையாளம்"),
                                        col("Records", "பதிவுகள்", num=True), col("Calls", "அழைப்புகள்", num=True),
                                        col("SMS", "SMS", num=True), col("Talk time", "பேச்சு நேரம்", num=True),
                                        col("2–4 am", "இரவு 2–4", num=True), col("First", "முதல்"), col("Last", "கடைசி"),
                                        col("Other cases", "பிற வழக்குகள்")], "rows": trows}}],
                followups=[T(f"Calls between 2 and 4 am for {number}", f"{number} இரவு 2–4 மணி அழைப்புகள்"),
                           T(f"Profile of {top['other']}", f"{top['other']} பற்றிய விவரம்"),
                           T(f"First and last contact between {number} and {top['other']}",
                             f"{number} – {top['other']} முதல் மற்றும் கடைசி தொடர்பு")])


def h_profile(run: Run, plan: dict) -> dict:
    a = args(plan)
    F = run.facts
    if a["imei"] and not a["number"]:
        return h_imei(run, plan)
    if a["account"] and not a["number"]:
        return h_account(run, plan, a["account"])
    number = a["number"] or F["main"]
    if number in F["targets"]:
        f = F["targets"][number]
        s = run.q("cdr.target_profile", """
            select count(*) n, count(*) filter (where kind = 'call' and direction = 'out') c_out,
                   count(*) filter (where kind = 'call' and direction = 'in') c_in, count(*) filter (where kind = 'sms') sms,
                   count(*) filter (where kind = 'fwd') fwd, count(distinct other) contacts, min(ts) first_ts, max(ts) last_ts
            from cdr where case_id = %s and target = %s""", (run.cid, number), target=number)[0]
        imeis = run.q("cdr.imeis_of_target", """
            select imei, count(*) n, min(ts) first_ts, max(ts) last_ts, (array_agg(id order by ts))[1] first_id
            from cdr where case_id = %s and target = %s and imei is not null group by imei order by n desc""",
            (run.cid, number), target=number)
        cells_ = run.q("cdr.top_cells", "select cell_addr, count(*) n from cdr where case_id = %s and target = %s"
                       " and cell_addr is not null group by cell_addr order by n desc limit 3", (run.cid, number), target=number)
        n = run.fig(f"Records of {number}", f"{number} பதிவுகள்", s["n"], op="agg", table="cdr", agg="count", where={"target": number})
        src = run.fetch("cdr", [i["first_id"] for i in imeis])
        fwd_en = f", {ig(s['fwd'])} forwarded" if s["fwd"] else ""
        fwd_ta = f", {ig(s['fwd'])} மாற்றி அனுப்பியவை" if s["fwd"] else ""
        imei_txt = ", ".join(f"{i['imei']} ({ig(i['n'])})" for i in imeis) or "—"
        cell_txt = cells_[0]["cell_addr"] if cells_ else "—"
        en = (f"{number} — {f['provider']} CDR, {fts(s['first_ts'])} to {fts(s['last_ts'])}: {ig(n)} records "
              f"({ig(s['c_out'])} outgoing calls, {ig(s['c_in'])} incoming, {ig(s['sms'])} SMS{fwd_en}) with "
              f"{ig(s['contacts'])} different numbers. Handset IMEI: {imei_txt}. Most used cell: {cell_txt}.")
        ta = (f"{number} — {f['provider']} CDR, {fts(s['first_ts'])} முதல் {fts(s['last_ts'])} வரை: {ig(n)} பதிவுகள் "
              f"({ig(s['c_out'])} வெளிச்செல்லும் அழைப்புகள், {ig(s['c_in'])} உள்வரும், {ig(s['sms'])} SMS{fwd_ta}); "
              f"{ig(s['contacts'])} வெவ்வேறு எண்களுடன். கைபேசி IMEI: {imei_txt}. அதிகம் பயன்பட்ட செல் கோபுரம்: {cell_txt}.")
        findings = [{"kind": "fact", "title": T("Handsets used", "பயன்பட்ட கைபேசிகள்"),
                     "table": {"columns": [col("IMEI", "IMEI", mono=True), col("Records", "பதிவுகள்", num=True),
                                           col("First seen", "முதலில்"), col("Last seen", "கடைசியாக")],
                               "rows": [{"cells": [cell(i["imei"], mono=True), cell(ig(i["n"]), num=True),
                                                   cell(fts(i["first_ts"]), cite=run.cite("cdr", src[i["first_id"]])),
                                                   cell(fts(i["last_ts"]))]} for i in imeis]}},
                    {"kind": "fact", "title": T("Most used cell sites", "அதிகம் பயன்பட்ட செல் கோபுரங்கள்"),
                     "table": {"columns": [col("Cell address", "செல் முகவரி"), col("Records", "பதிவுகள்", num=True)],
                               "rows": [{"cells": [cell(c["cell_addr"]), cell(ig(c["n"]), num=True)]} for c in cells_]}}]
        return pack(run, plan, "answered", T(en, ta), findings,
                    followups=[T(f"Top contacts of {number}", f"{number} யாருடன் அதிகம் தொடர்பு கொண்டது?"),
                               T(f"Calls between 2 and 4 am for {number}", f"{number} இரவு 2–4 மணி அழைப்புகள்"),
                               T(f"Which days had unusual activity for {number}?", f"{number} எந்த நாட்களில் வழக்கத்துக்கு மாறான செயல்பாடு?")])
    rows = run.q("cdr.contact_profile", """
        select target, count(*) n, count(*) filter (where extract(hour from ts)::int in (2, 3)) night,
               min(ts) first_ts, max(ts) last_ts, (array_agg(id order by ts))[1] first_id,
               (array_agg(id order by ts desc))[1] last_id
        from cdr where case_id = %s and other = %s group by target order by n desc""", (run.cid, number), number=number)
    bank = run.q("txn.by_phone", """
        select account, count(*) n, coalesce(sum(debit), 0) debit, coalesce(sum(credit), 0) credit,
               array_agg(id order by ts) ids from txn where case_id = %s and cp_phone = %s group by account""",
                 (run.cid, number), number=number)
    role = run.roles(number)
    flags = run.elsewhere("phone", [number])
    if not rows and not bank and not role["en"]:
        en = f"{number} does not appear in any imported record of this case."
        ta = f"{number} இந்த வழக்கின் இறக்குமதி செய்யப்பட்ட எந்தப் பதிவிலும் இல்லை."
        if flags.get(number):
            en += f" It does appear in Cr. No. {', '.join(flags[number])}; contact that case's IO."
            ta += f" ஆனால் Cr. No. {', '.join(flags[number])} வழக்கில் உள்ளது; அந்த வழக்கின் IO-வைத் தொடர்பு கொள்ளுங்கள்."
        return pack(run, plan, "empty", T(en, ta), followups=suggestions(run)[:2])
    src = run.fetch("cdr", [r["first_id"] for r in rows] + [r["last_id"] for r in rows])
    total = sum(r["n"] for r in rows)
    bits_en, bits_ta, trows = [], [], []
    for r in rows:
        run.fig(f"Records {r['target']}–{number}", f"{r['target']}–{number} பதிவுகள்", r["n"], op="agg", table="cdr", agg="count",
                where={"target": r["target"], "other": number})
        night_en = f" ({ig(r['night'])} between 2 and 4 am)" if r["night"] else ""
        night_ta = f" (இரவு 2–4 மணிக்குள் {ig(r['night'])})" if r["night"] else ""
        bits_en.append(f"{ig(r['n'])} with {r['target']}{night_en}")
        bits_ta.append(f"{r['target']} உடன் {ig(r['n'])}{night_ta}")
        trows.append({"cells": [cell(r["target"], mono=True), cell(ig(r["n"]), num=True),
                                cell(ig(r["night"]), num=True, tone="risk" if r["night"] else None),
                                cell(fts(r["first_ts"]), cite=run.cite("cdr", src[r["first_id"]])),
                                cell(fts(r["last_ts"]), cite=run.cite("cdr", src[r["last_id"]]))]})
    if rows:
        en = f"{number} is not a CDR target in this case, but appears in {ig(total)} records: " + "; ".join(bits_en) + "."
        ta = f"{number} இந்த வழக்கில் CDR இலக்கு எண் அல்ல; ஆனால் {ig(total)} பதிவுகளில் உள்ளது: " + "; ".join(bits_ta) + "."
    else:
        en, ta = f"{number} is not in any CDR of this case.", f"{number} இந்த வழக்கின் எந்த CDR-இலும் இல்லை."
    for b in bank:
        al = run.acc_label(b["account"])
        run.fig(f"UPI entries of {number} in {b['account']}", f"{b['account']} இல் {number} UPI பதிவுகள்", b["n"], op="count",
                table="txn", ids=b["ids"])
        rec = run.fig(f"Received from {number} in {b['account']}", f"{b['account']} இல் {number} இலிருந்து வரவு", b["credit"],
                      op="sum", table="txn", field="credit", ids=b["ids"])
        sent = run.fig(f"Sent to {number} from {b['account']}", f"{b['account']} இலிருந்து {number} க்கு", b["debit"],
                       op="sum", table="txn", field="debit", ids=b["ids"])
        en += f" In {al['en']}: {b['n']} UPI entries with {number}'s UPI ID (received {inr(rec)}, sent {inr(sent)})."
        ta += f" {al['ta']} இல் {number} UPI முகவரியுடன் {b['n']} பதிவுகள் (வரவு {inr(rec)}, அனுப்பியது {inr(sent)})."
    if role["en"]:
        en += f" Known as: {role['en']}."
        ta += f" அடையாளம்: {role['ta']}."
    if flags.get(number):
        en += f" Also appears in Cr. No. {', '.join(flags[number])}."
        ta += f" Cr. No. {', '.join(flags[number])} வழக்கிலும் உள்ளது."
    findings = [{"kind": "fact", "title": T(f"Where {number} appears", f"{number} இடம்பெறும் பதிவுகள்"),
                 "table": {"columns": [col("CDR of", "யாருடைய CDR", mono=True), col("Records", "பதிவுகள்", num=True),
                                       col("2–4 am", "இரவு 2–4", num=True), col("First", "முதல்"), col("Last", "கடைசி")],
                           "rows": trows}}] if rows else []
    return pack(run, plan, "answered", T(en, ta), findings,
                followups=[T(f"First and last contact between {rows[0]['target']} and {number}",
                             f"{rows[0]['target']} – {number} முதல் மற்றும் கடைசி தொடர்பு") if rows else None,
                           T(f"Who owns {number}?", f"{number} யாருடைய எண்?")])


def h_account(run: Run, plan: dict, account: str) -> dict:
    F = run.facts
    if account in F["accounts"]:
        f = F["accounts"][account]
        s = run.q("txn.statement_profile", "select count(*) n, coalesce(sum(debit), 0) d, coalesce(sum(credit), 0) c,"
                  " min(ts) first_ts, max(ts) last_ts from txn where case_id = %s and account = %s", (run.cid, account),
                  account=account)[0]
        n = run.fig(f"Rows of {account}", f"{account} வரிகள்", s["n"], op="agg", table="txn", agg="count", where={"account": account})
        d = run.fig(f"Debits of {account}", f"{account} பற்றுகள்", s["d"], op="agg", table="txn", agg="sum:debit", where={"account": account})
        c = run.fig(f"Credits of {account}", f"{account} வரவுகள்", s["c"], op="agg", table="txn", agg="sum:credit", where={"account": account})
        al = run.acc_label(account)
        return pack(run, plan, "answered", T(
            f"{al['en']}, registered mobile {f['reg_mobile']}: {ig(n)} transactions from {fts(s['first_ts'])} to "
            f"{fts(s['last_ts'])}; {inr(c)} credited and {inr(d)} debited.",
            f"{al['ta']}, பதிவு கைபேசி {f['reg_mobile']}: {fts(s['first_ts'])} முதல் {fts(s['last_ts'])} வரை {ig(n)} "
            f"பரிவர்த்தனைகள்; வரவு {inr(c)}, பற்று {inr(d)}."),
            followups=[T(f"Rapid credit then debit in {account}", f"{account} வந்த உடனே வெளியேறிய பணம்")])
    rows = run.q("txn.as_counterparty", "select * from txn where case_id = %s and cp_account = %s order by ts",
                 (run.cid, account), account=account)
    flags = run.elsewhere("account", [account])
    if not rows:
        en = f"Account {account} does not appear in any imported statement of this case."
        ta = f"கணக்கு {account} இந்த வழக்கின் இறக்குமதி செய்யப்பட்ட எந்த அறிக்கையிலும் இல்லை."
        if flags.get(account):
            en += f" It does appear in Cr. No. {', '.join(flags[account])}."
            ta += f" ஆனால் Cr. No. {', '.join(flags[account])} வழக்கில் உள்ளது."
        return pack(run, plan, "empty", T(en, ta))
    ids = [r["id"] for r in rows]
    rec = run.fig(f"Paid to {account}", f"{account} க்குச் சென்றது", sum(r["debit"] for r in rows), op="sum", table="txn",
                  field="debit", ids=ids)
    name = rows[0]["cp_name"] or "?"
    return pack(run, plan, "answered", T(
        f"Account {account} ({name}) is not a statement in this folder. It received {inr(rec)} in {len(rows)} transfer(s) "
        f"from {run.acc_label(rows[0]['account'])['en']}.",
        f"கணக்கு {account} ({name}) இன் அறிக்கை இந்தக் கோப்புறையில் இல்லை. {run.acc_label(rows[0]['account'])['ta']} "
        f"இலிருந்து {len(rows)} பரிமாற்றங்களில் {inr(rec)} பெற்றுள்ளது."),
        [{"kind": "fact", "title": T("Transfers", "பரிமாற்றங்கள்"),
          "table": {"columns": [col("Date", "தேதி"), col("Amount", "தொகை", num=True), col("Description", "விவரம்", mono=True)],
                    "rows": [{"cells": [cell(fts(r["ts"]), cite=run.cite("txn", r)), cell(inr(r["debit"] or r["credit"]), num=True),
                                        cell(r["description"], mono=True)]} for r in rows]}}])


def h_first_last(run: Run, plan: dict) -> dict:
    a = args(plan)
    F = run.facts
    n1, n2 = a["number"], a["number2"]
    if not n1:
        n1 = F["main"]
    if n2:
        rows = run.q("cdr.pair_history", "select * from cdr where case_id = %s and ((target = %s and other = %s) or"
                     " (target = %s and other = %s)) order by ts", (run.cid, n1, n2, n2, n1), a=n1, b=n2)
        if not rows:
            return pack(run, plan, "empty", T(f"No record links {n1} and {n2}.", f"{n1} மற்றும் {n2} இடையே எந்தப் பதிவும் இல்லை."))
        n = run.fig(f"Records between {n1} and {n2}", f"{n1} – {n2} பதிவுகள்", len(rows), op="count", table="cdr",
                    ids=[r["id"] for r in rows])
        f_, l_ = rows[0], rows[-1]
        fd, ld = describe(f_), describe(l_)
        return pack(run, plan, "answered", T(
            f"First contact between {n1} and {n2}: {fts(f_['ts'])}, {fd['en']}. Last: {fts(l_['ts'])}, {ld['en']}. {ig(n)} contacts in all.",
            f"{n1} – {n2} இடையே முதல் தொடர்பு: {fts(f_['ts'])}, {fd['ta']}. கடைசி: {fts(l_['ts'])}, {ld['ta']}. மொத்தம் {ig(n)} தொடர்புகள்."),
            [{"kind": "fact", "title": T(f"Contacts between {n1} and {n2}" if len(rows) <= 40 else f"First 40 of {len(rows)} contacts",
                                         f"{n1} – {n2} தொடர்புகள்" if len(rows) <= 40 else f"{len(rows)} தொடர்புகளில் முதல் 40"),
              "table": {"columns": [col("Time", "நேரம்"), col("What", "விவரம்")],
                        "rows": [{"cells": [cell(fts(r["ts"]), cite=run.cite("cdr", r)), cell(describe(r))]} for r in rows[:40]]}}],
            followups=[T(f"Profile of {n2}", f"{n2} பற்றிய விவரம்")])
    if n1 in F["targets"]:
        ends = run.q("cdr.first_last_of_target", "(select * from cdr where case_id = %s and target = %s order by ts limit 1)"
                     " union all (select * from cdr where case_id = %s and target = %s order by ts desc limit 1)",
                     (run.cid, n1, run.cid, n1), target=n1)
        f_, l_ = ends[0], ends[-1]
        fd, ld = describe(f_), describe(l_)
        return pack(run, plan, "answered", T(
            f"First record of {n1}: {fts(f_['ts'])}, {fd['en']}. Last: {fts(l_['ts'])}, {ld['en']}.",
            f"{n1} இன் முதல் பதிவு: {fts(f_['ts'])}, {fd['ta']}. கடைசி: {fts(l_['ts'])}, {ld['ta']}."),
            [{"kind": "fact", "title": T("First and last record", "முதல் மற்றும் கடைசிப் பதிவு"),
              "table": {"columns": [col("Time", "நேரம்"), col("What", "விவரம்")],
                        "rows": [{"cells": [cell(fts(r["ts"]), cite=run.cite("cdr", r)), cell(describe(r))]} for r in (f_, l_)]}}])
    plan = {**plan, "entities": {**(plan.get("entities") or {}), "phones": [n1]}}
    return h_profile(run, plan)


KIND_RANK = {"imei": 0, "account": 1, "phone": 2}
LIST_MAX = 4      # identifiers named in a sentence; the table keeps all of them


def shared_ids(run: Run) -> list:
    """Identifiers of this case that other cases also hold, strongest first: most records on both sides, then handset,
    account, number."""
    rows = run.q("index.shared_identifiers", """
        with here as (select kind, value, sum(hits) hits from entities where case_id = %(c)s group by kind, value),
             there as (select case_id, kind, value, sum(hits) hits from entities where case_id <> %(c)s group by case_id, kind, value)
        select h.kind, h.value, h.hits here_hits, t.case_id, t.hits there_hits, c.cr_no, c.station, u.display_name io
        from here h join there t on t.kind = h.kind and t.value = h.value
        join cases c on c.id = t.case_id join users u on u.id = c.owner_id""", {"c": run.cid})
    return sorted(rows, key=lambda r: (-min(r["here_hits"], r["there_hits"]), KIND_RANK[r["kind"]], r["value"]))


def short_list(items: list, more_en: str, more_ta: str) -> dict:
    """Name the first LIST_MAX items and count the rest."""
    head, rest = items[:LIST_MAX], len(items) - LIST_MAX
    en, ta = ", ".join(i["en"] for i in head), ", ".join(i["ta"] for i in head)
    if rest > 0:
        en += f" and {rest} more" + (f" {more_en}" if more_en else "")
        ta += f" மற்றும் மேலும் {rest}" + (f" {more_ta}" if more_ta else "")
    return T(en, ta)


def h_cross_case(run: Run, plan: dict) -> dict:
    rows = shared_ids(run)
    if not rows:
        return pack(run, plan, "answered", T("No number, account or handset in this case appears in any other case on this system.",
                                             "இந்த வழக்கின் எந்த எண், கணக்கு அல்லது கைபேசியும் இந்த அமைப்பில் உள்ள வேறு வழக்கில் இல்லை."),
                    headline=T("No links to other cases", "பிற வழக்குகளுடன் தொடர்பு இல்லை"), count=0)
    names = {r["cp_account"]: r["cp_name"] for r in run.q("txn.counterparty_names", "select distinct cp_account, cp_name from txn"
             " where case_id = %s and cp_name is not null and cp_account = any(%s)",
             (run.cid, [r["value"] for r in rows if r["kind"] == "account"]))}
    kind_l = {"phone": T("number", "எண்"), "account": T("account", "கணக்கு"), "imei": T("handset IMEI", "கைபேசி IMEI")}
    by_case = defaultdict(list)
    trows = []
    for r in rows:
        run.fig(f"Occurrences of {r['value']} here", f"இங்கே {r['value']}", r["here_hits"], op="hits", kind=r["kind"], value=r["value"])
        run.fig(f"Occurrences of {r['value']} in Cr. No. {r['cr_no']}", f"Cr. No. {r['cr_no']} இல் {r['value']}", r["there_hits"],
                op="hits", kind=r["kind"], value=r["value"], case_id=r["case_id"])
        by_case[(r["cr_no"], r["station"], r["io"])].append(r)
        if r["kind"] == "phone":
            known = run.roles(r["value"])
        elif r["kind"] == "account":
            known = run.acc_label(r["value"]) if r["value"] in run.facts["accounts"] else \
                T(f"a/c of {names.get(r['value'], '?')}", f"{names.get(r['value'], '?')} கணக்கு")
        else:
            known = T("handset", "கைபேசி")
        trows.append({"cells": [cell(r["value"], mono=True, tone="risk"), cell(kind_l[r["kind"]]), cell(known),
                                cell(ig(r["here_hits"]), num=True), cell(f"Cr. No. {r['cr_no']}", tone="risk"),
                                cell(ig(r["there_hits"]), num=True)]})
    en = f"{len(rows)} identifier(s) in this case also appear in {len(by_case)} other case(s)."
    ta = f"இந்த வழக்கில் உள்ள {len(rows)} அடையாளம்(கள்) வேறு {len(by_case)} வழக்கு(களி)லும் உள்ளன."
    for (cr, station, io), rs in by_case.items():
        named = short_list([T(f"{kind_l[r['kind']]['en']} {r['value']}", f"{kind_l[r['kind']]['ta']} {r['value']}") for r in rs],
                           "(see the table)", "(அட்டவணையில் காண்க)")
        en += f" Cr. No. {cr} ({station}; IO: {io}): {named['en']}."
        ta += f" Cr. No. {cr} ({station}; IO: {io}): {named['ta']}."
    en += " The other case's records are not shown here; contact its IO."
    ta += " அந்த வழக்கின் பதிவுகள் இங்கே காட்டப்படாது; அதன் IO-வைத் தொடர்பு கொள்ளுங்கள்."
    return pack(run, plan, "answered", T(en, ta),
                [{"kind": "indicator", "title": T("Shared identifiers", "பொதுவான அடையாளங்கள்"),
                  "table": {"columns": [col("Identifier", "அடையாளம்", mono=True), col("Type", "வகை"), col("Known as", "விவரம்"),
                                        col("Here", "இங்கே", num=True), col("Other case", "பிற வழக்கு"),
                                        col("There", "அங்கே", num=True)], "rows": trows}}],
                headline=T(f"{len(rows)} identifiers shared with {len(by_case)} other case(s)",
                           f"{len(rows)} அடையாளங்கள் {len(by_case)} பிற வழக்குடன் பொதுவானவை"),
                count=len(rows), followups=[T("What should I do next?", "அடுத்து என்ன செய்ய வேண்டும்?")])


def h_what_next(run: Run, plan: dict) -> dict:
    F = run.facts
    acts = []

    def act(priority, title, text, cites=(), doc=None):
        acts.append({"kind": "action", "priority": priority, "title": title, "text": text, "cites": list(cites)[:8], "doc": doc})

    data = trail_data(run)
    if data:
        for dst in data["dsts"]:
            eps = [e for e in data["episodes"] if e["dst"] == dst]
            f = F["accounts"].get(dst) or {}
            total = sum(e["link"]["amount"] for e in eps)
            onward = sum((u["debit"] for e in eps for u in e["onward"] if u["ref"] not in e["back"]), Decimal(0))
            sl = run.acc_label(data["src"])
            act(1, T(f"Send a notice to {f.get('provider', 'the bank')} for a/c {dst} ({f.get('holder', '?')})",
                     f"{f.get('provider', 'வங்கி')} க்கு கணக்கு {dst} ({f.get('holder', '?')}) தொடர்பாக அறிவிப்பு அனுப்புங்கள்"),
                T(f"It received {inr(total)} from {sl['en']} in {len(eps)} transfers and sent {inr(onward)} onward within "
                  "2 hours. Ask for KYC, account-opening form, linked mobile and e-mail, login IP logs and a debit freeze.",
                  f"இது {sl['ta']} இலிருந்து {len(eps)} பரிமாற்றங்களில் {inr(total)} பெற்று, 2 மணி நேரத்துக்குள் {inr(onward)} "
                  "வெளியே அனுப்பியுள்ளது. KYC, கணக்கு தொடக்கப் படிவம், இணைக்கப்பட்ட கைபேசி மற்றும் மின்னஞ்சல், உள்நுழைவு IP "
                  "பதிவுகள், பற்று முடக்கம் (debit freeze) ஆகியவற்றைக் கோருங்கள்."),
                [run.cite("txn", e["credit"]) for e in eps], doc="bank_request")
            recips, cash = defaultdict(list), []
            for e in eps:
                for u in e["onward"]:
                    kind, key, label = recipient(u, e["back"])
                    if kind == "transfer" and key not in F["accounts"]:
                        recips[(key, label["en"], label["ta"])].append(u)
                    elif kind == "cash":
                        cash.append(u)
            for (key, len_, lta), us in sorted(recips.items(), key=lambda kv: -sum(u["debit"] for u in kv[1])):
                act(3, T(f"Get the statement and KYC of {len_}", f"{lta} அறிக்கை மற்றும் KYC பெறுங்கள்"),
                    T(f"Received {inr(sum(u['debit'] for u in us))} from a/c {dst} in {len(us)} transfer(s).",
                      f"கணக்கு {dst} இலிருந்து {len(us)} பரிமாற்றங்களில் {inr(sum(u['debit'] for u in us))} பெற்றுள்ளது."),
                    [run.cite("txn", u) for u in us])
            if cash:
                place = ", ".join(p.strip() for p in cash[0]["description"].split("/")[1:]) or "the ATM"
                day = fday(cash[0]["ts"])
                act(2, T(f"Ask for CCTV footage of {place} on {day}, {cash[0]['ts']:%H:%M}–{cash[-1]['ts']:%H:%M}",
                         f"{day} அன்று {cash[0]['ts']:%H:%M}–{cash[-1]['ts']:%H:%M} நேரத்துக்கான {place} CCTV பதிவைக் கோருங்கள்"),
                    T(f"{len(cash)} cash withdrawals totalling {inr(sum(u['debit'] for u in cash))} soon after the account received money.",
                      f"பணம் வந்த சிறிது நேரத்தில் {inr(sum(u['debit'] for u in cash))} மதிப்பில் {len(cash)} ரொக்கப் பணம் எடுப்புகள்."),
                    [run.cite("txn", u) for u in cash])
    if F["main"]:
        known = set(F["targets"]) | {f["reg_mobile"] for f in F["accounts"].values()} | {F["complainant"]}
        tops = run.q("cdr.top_contacts", """
            select other, count(*) n, count(*) filter (where extract(hour from ts)::int in (2, 3)) night,
                   (array_agg(id order by ts))[1] first_id
            from cdr where case_id = %s and target = %s group by other order by n desc limit 5""", (run.cid, F["main"]),
                     target=F["main"], limit=5)
        fwd = {(r["other"]): r for r in run.q("cdr.forward_targets", "select other, count(*) n, min(target) target,"
               " (array_agg(id order by ts))[1] first_id from cdr where case_id = %s and kind = 'fwd' group by other", (run.cid,))}
        cand = next((r for r in tops if r["other"] not in known and (r["night"] or r["other"] in fwd)), None)
        if cand:
            o = cand["other"]
            src = run.fetch("cdr", [cand["first_id"]] + ([fwd[o]["first_id"]] if o in fwd else []))
            extra_en = f"; calls to {fwd[o]['target']} were forwarded to it {fwd[o]['n']} times" if o in fwd else ""
            extra_ta = f"; {fwd[o]['target']} க்கு வந்த அழைப்புகள் {fwd[o]['n']} முறை இதற்கு மாற்றி அனுப்பப்பட்டன" if o in fwd else ""
            act(1, T(f"Request CDR, CAF and IPDR for {o}", f"{o} க்கான CDR, CAF, IPDR கோருங்கள்"),
                T(f"Top contact of {F['main']} ({ig(cand['n'])} records, {ig(cand['night'])} between 2 and 4 am){extra_en}. "
                  "No records for this number are in the folder.",
                  f"{F['main']} இன் முதன்மைத் தொடர்பு ({ig(cand['n'])} பதிவுகள், இரவு 2–4 மணிக்குள் {ig(cand['night'])}){extra_ta}. "
                  "இந்த எண்ணின் பதிவுகள் கோப்புறையில் இல்லை."),
                [run.cite("cdr", r) for r in src.values()])
    shared = run.q("cdr.shared_handsets", "select imei, array_agg(distinct target) sims, min(id) first_id from cdr"
                   " where case_id = %s and imei is not null group by imei having count(distinct target) > 1", (run.cid,))
    for s_ in shared:
        src = run.fetch("cdr", [s_["first_id"]])
        act(2, T(f"Request IMEI-wise records for handset {s_['imei']}", f"கைபேசி {s_['imei']} க்கான IMEI வாரியான பதிவுகளைக் கோருங்கள்"),
            T(f"Used here with {len(s_['sims'])} SIMs ({', '.join(s_['sims'])}). Other SIMs used in it may help the investigation.",
              f"இங்கே {len(s_['sims'])} SIM களுடன் பயன்பட்டது ({', '.join(s_['sims'])}). அதில் பயன்பட்ட பிற SIM கள் விசாரணைக்கு உதவலாம்."),
            [run.cite("cdr", r) for r in src.values()])
    links = defaultdict(list)
    for r in shared_ids(run):
        links[(r["cr_no"], r["station"], r["io"])].append(r)
    for (cr, station, io), rs in links.items():
        named = short_list([T(r["value"], r["value"]) for r in rs], "", "")
        act(1, T(f"Contact {io}, {station} (Cr. No. {cr})", f"{io}, {station} (Cr. No. {cr}) ஐத் தொடர்பு கொள்ளுங்கள்"),
            T(f"Shares {len(rs)} identifier(s) with this case, strongest first: {named['en']}.",
              f"இந்த வழக்குடன் {len(rs)} அடையாளம்(கள்) பொதுவாக உள்ளன (வலுவானவை முதலில்): {named['ta']}."))
    no_caf = sorted(F["targets"])
    if no_caf:
        act(3, T(f"Request CAF (subscriber details) for {', '.join(no_caf)}", f"{', '.join(no_caf)} க்கான CAF (சந்தாதாரர் விவரம்) கோருங்கள்"),
            T("No subscriber records are in the case folder, so the owners of these numbers are not known.",
              "வழக்குக் கோப்புறையில் சந்தாதாரர் பதிவுகள் இல்லை; எனவே இந்த எண்களின் உரிமையாளர்கள் தெரியவில்லை."))
    for f in F["files"].values():
        summ = f["summary"] or {}
        for b in summ.get("balance_breaks", [])[:1]:
            row = run.q("txn.row_at", "select * from txn where case_id = %s and file_id = %s and src_row = %s",
                        (run.cid, f["id"], b["row"]), row=b["row"])
            act(3, T(f"Ask {f['provider']} for a complete, certified statement of a/c {f['target']}",
                     f"கணக்கு {f['target']} இன் முழுமையான, சான்றளிக்கப்பட்ட அறிக்கையை {f['provider']} இடம் கோருங்கள்"),
                T(f"The running balance breaks at row {b['row']}: {inr(abs(Decimal(b['gap'])))} is unexplained, so a "
                  "transaction may be missing from this copy.",
                  f"வரி {b['row']} இல் இருப்புத் தொகையின் தொடர்ச்சி உடைகிறது: {inr(abs(Decimal(b['gap'])))} விளக்கமின்றி உள்ளது; "
                  "இந்த நகலில் ஒரு பரிவர்த்தனை விடுபட்டிருக்கலாம்."), [run.cite("txn", r) for r in row])
        if summ.get("rejected_count"):
            rej = summ["rejected"][:3]
            act(3, T(f"Ask {f['provider']} to re-send {summ['rejected_count']} unreadable row(s) of {f['rel_path']}",
                     f"{f['rel_path']} இல் படிக்க முடியாத {summ['rejected_count']} வரி(களை) மீண்டும் அனுப்ப {f['provider']} இடம் கோருங்கள்"),
                T("Rows " + "; ".join(f"{r['row']} ({r['reason']})" for r in rej) + ".",
                  "வரிகள் " + "; ".join(f"{r['row']} ({r.get('reason_ta', r['reason'])})" for r in rej) + "."))
    acts.sort(key=lambda x: x["priority"])
    for i, x in enumerate(acts, 1):
        x["n"] = i
    return pack(run, plan, "answered", T(
        f"{len(acts)} suggested steps, most important first. Each one is based on records you can open.",
        f"முக்கியமானது முதலில் — {len(acts)} பரிந்துரைக்கப்பட்ட நடவடிக்கைகள். ஒவ்வொன்றும் நீங்கள் திறந்து பார்க்கக்கூடிய பதிவுகளின் அடிப்படையில்."),
        acts, followups=[T("Which sections may apply? (advisory)", "எந்தச் சட்டப் பிரிவுகள் பொருந்தக்கூடும்? (ஆலோசனை)")])


def h_legal(run: Run, plan: dict) -> dict:
    text = T("Advisory only — confirm with your legal officer or the Assistant Public Prosecutor before use. In online "
             "financial frauds like this one, FIRs commonly invoke: BNS s.318(4) (cheating and dishonestly inducing delivery "
             "of property), BNS s.319(2) (cheating by personation), BNS s.61(2) (criminal conspiracy) and IT Act s.66D "
             "(cheating by personation using a computer resource). Whether each applies depends on the evidence.",
             "ஆலோசனை மட்டுமே — பயன்படுத்தும் முன் சட்ட அலுவலர் அல்லது உதவி அரசு வழக்கறிஞரிடம் உறுதிசெய்யுங்கள். இத்தகைய "
             "இணைய நிதி மோசடிகளில் FIR களில் பொதுவாகக் குறிப்பிடப்படுபவை: BNS பிரிவு 318(4) (ஏமாற்றி சொத்தை ஒப்படைக்கச் "
             "செய்தல்), BNS பிரிவு 319(2) (ஆள்மாறாட்டம் மூலம் ஏமாற்றுதல்), BNS பிரிவு 61(2) (குற்றச் சதி), IT சட்டம் பிரிவு "
             "66D (கணினி வளத்தைப் பயன்படுத்தி ஆள்மாறாட்டம் மூலம் ஏமாற்றுதல்). ஒவ்வொன்றும் பொருந்துமா என்பது ஆதாரங்களைப் பொறுத்தது.")
    return pack(run, plan, "advisory", text, [{"kind": "advisory", "title": T("Not legal advice", "சட்ட அறிவுரை அல்ல"),
                                               "text": text}])


def h_guilt(run: Run, plan: dict) -> dict:
    return refuse(run, plan, "PulanAI does not decide who is guilty. It shows indicators from the records, with their sources, "
                  "for the investigating officer to assess.",
                  "யார் குற்றவாளி என்று PulanAI முடிவு செய்யாது. பதிவுகளில் உள்ள சுட்டிக்காட்டல்களை ஆதாரத்துடன் காட்டும்; "
                  "மதிப்பீடு விசாரணை அதிகாரியுடையது.", followups=suggestions(run)[:2],
                  title=T("Outside PulanAI's role", "PulanAI-யின் பணிக்கு அப்பாற்பட்டது"))


def h_owner(run: Run, plan: dict) -> dict:
    a = args(plan)
    number = a["number"] or run.facts["main"]
    role = run.roles(number)
    prov = run.facts["targets"].get(number, {}).get("provider")
    en = f"There is no subscriber (CAF) record for {number} in this case folder, so PulanAI cannot say who owns it."
    ta = f"இந்த வழக்குக் கோப்புறையில் {number} க்கான சந்தாதாரர் (CAF) பதிவு இல்லை; எனவே உரிமையாளர் யார் என்று PulanAI சொல்ல முடியாது."
    if role["en"]:
        en += f" What the records do show: {role['en']}."
        ta += f" பதிவுகளில் தெரிவது: {role['ta']}."
    en += f" Request the CAF from {prov or 'the operator'}."
    ta += f" {prov or 'தொலைத்தொடர்பு நிறுவனம்'} இடம் CAF கோருங்கள்."
    return refuse(run, plan, en, ta, followups=[T(f"Profile of {number}", f"{number} பற்றிய விவரம்")],
                  title=T("Not in the records", "பதிவுகளில் இல்லை"))


def h_unknown(run: Run, plan: dict) -> dict:
    return refuse(run, plan, "PulanAI answers only from this case's records, and did not understand this question. Try one of these.",
                  "இந்த வழக்கின் பதிவுகளில் இருந்து மட்டுமே PulanAI பதில் தரும்; இந்தக் கேள்வி புரியவில்லை. இவற்றில் ஒன்றை முயலுங்கள்.",
                  followups=suggestions(run), title=T("Not understood", "புரியவில்லை"))


HANDLERS = {"money_trail": h_money_trail, "before_payment": h_before_payment, "pass_through": h_pass_through,
            "round": h_round, "forwarding": h_forwarding, "night": h_night, "imei": h_imei, "spikes": h_spikes,
            "top_contacts": h_top_contacts, "profile": h_profile, "first_last": h_first_last, "cross_case": h_cross_case,
            "what_next": h_what_next, "legal": h_legal, "guilt": h_guilt, "owner": h_owner, "unknown": h_unknown}

BOARD = [("before_payment", "high", T("Which calls came just before each payment?", "ஒவ்வொரு பணப் பரிமாற்றத்துக்கும் முன் வந்த அழைப்புகள் எவை?")),
         ("pass_through", "high", T("Show money that came in and went out quickly", "வந்த உடனே வெளியேறிய பணத்தைக் காட்டு")),
         ("cross_case", "high", T("Common data with other cases", "பிற வழக்குகளுடன் பொதுவான தகவல்")),
         ("forwarding", "medium", T("Were any calls forwarded?", "ஏதேனும் அழைப்புகள் மாற்றி அனுப்பப்பட்டனவா?")),
         ("imei", "medium", T("Was the same handset used with more than one SIM?", "ஒரே கைபேசியில் ஒன்றுக்கு மேற்பட்ட SIM பயன்பட்டதா?")),
         ("night", "medium", T("Calls between 2 and 4 am", "இரவு 2–4 மணி அழைப்புகள்")),
         ("spikes", "low", T("Which days had unusual activity?", "எந்த நாட்களில் வழக்கத்துக்கு மாறான செயல்பாடு?")),
         ("round", "low", T("Round-figure transactions", "முழு ஆயிரங்களில் உள்ள பரிவர்த்தனைகள்"))]


def ask(conn, case: dict, question: str) -> dict:
    t0 = time.perf_counter()
    run = Run(conn, case)
    ctx = {k[4:]: v for k, v in run.facts["memory"].items() if k.startswith("ctx.")}
    plan = planner.plan(question, ctx)
    if not run.facts["files"]:
        ans = refuse(run, plan, "No records have been imported for this case yet. Link the case folder, scan it, confirm the "
                     "file types and import first.",
                     "இந்த வழக்கில் இன்னும் பதிவுகள் இறக்குமதி செய்யப்படவில்லை. முதலில் கோப்புறையை இணைத்து, ஸ்கேன் செய்து, "
                     "கோப்பு வகைகளை உறுதிசெய்து இறக்குமதி செய்யுங்கள்.")
    else:
        ans = HANDLERS[plan["intent"]](run, plan)
        e = plan["entities"]
        new_ctx = {"intent": plan["intent"]}
        if e.get("phones"):
            new_ctx["number"] = e["phones"][0]
        for k, v in new_ctx.items():
            conn.execute("insert into memory (case_id, key, value, source) values (%s, %s, %s, 'conversation')"
                         " on conflict (case_id, key) do update set value = excluded.value, updated_at = now()",
                         (case["id"], f"ctx.{k}", v))
    ans["question"] = question
    ans["trace"]["total_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return ans


def indicators(conn, case: dict) -> list[dict]:
    out = []
    for intent, severity, q in BOARD:
        run = Run(conn, case)
        if not run.facts["files"]:
            return []
        ans = HANDLERS[intent](run, {"intent": intent, "entities": {}, "planner": "board"})
        out.append({"intent": intent, "severity": severity if ans.get("count") else "none", "count": ans.get("count") or 0,
                    "headline": ans.get("headline") or ans["summary"], "summary": ans["summary"], "question": q,
                    "verified": f"{ans['verification']['passed']}/{ans['verification']['checked']}"})
    return out


def trail(conn, case: dict) -> dict:
    run = Run(conn, case)
    if not run.facts["files"]:
        return {"episodes": []}
    data = trail_data(run)
    if not data:
        return {"episodes": []}
    pairs = {p["t_id"]: p for p in payment_pairs(run)}
    src_f = run.facts["accounts"].get(data["src"], {})
    mobile = src_f.get("reg_mobile")
    eps = []
    for e in data["episodes"]:
        link, credit = e["link"], e["credit"]
        p = pairs.get(link["d_id"])
        onward = []
        for u in e["onward"]:
            kind, key, label = recipient(u, e["back"])
            onward.append({"ts": fts(u["ts"]), "amount": inr(u["debit"]), "raw": str(u["debit"]), "kind": kind,
                           "label": label, "mode": u["mode"],
                           "after_min": str(verifier._minutes((u["ts"] - credit["ts"]).total_seconds())),
                           "cite": run.cite("txn", u)})
        eps.append({
            "call": {"ts": fts(p["k_ts"]), "from": p["a_party"], "to": p["b_party"],
                     "dur": T(fdur(p["duration_s"]), fdur(p["duration_s"], "ta")), "gap_min": str(p["gap_min"]),
                     "cite": run.cite_raw("cdr", p["k_id"], p["k_file"], p["k_row"])} if p else None,
            "pay": {"ts": fts(link["d_ts"]), "amount": inr(link["amount"]), "raw": str(link["amount"]), "mode": link["mode"],
                    "ref": link["ref"], "cite": run.cite_raw("txn", link["d_id"], link["d_file"], link["d_row"])},
            "credit": {"ts": fts(link["c_ts"]), "delay_s": int((link["c_ts"] - link["d_ts"]).total_seconds()),
                       "cite": run.cite_raw("txn", link["c_id"], link["c_file"], link["c_row"])},
            "onward": onward})
    calls = []
    if mobile:
        for r in run.q("cdr.contacts_with_mobile", "select * from cdr where case_id = %s and other = %s order by ts",
                       (run.cid, mobile), mobile=mobile):
            calls.append({"ts": fts(r["ts"]), "what": describe(r), "cite": run.cite("cdr", r),
                          "linked": any(x["call"] and x["call"]["cite"]["id"] == r["id"] for x in eps)})
    return {"src": run.acc_label(data["src"]), "src_mobile": mobile,
            "dst": [run.acc_label(d) for d in data["dsts"]], "episodes": eps, "calls": calls,
            "total": inr(sum(e["link"]["amount"] for e in data["episodes"])),
            "onward_total": inr(sum((u["debit"] for e in data["episodes"] for u in e["onward"] if u["ref"] not in e["back"]),
                                    Decimal(0)))}
