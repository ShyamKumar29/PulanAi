"""Synthetic case folders for the PulanAI demo.

Every person, phone number, IMEI, account and bank in these files is invented.
Regenerate with:  backend/.venv/Scripts/python demo-data/generate.py

Cr. No. 412/2026 (Coimbatore, part-time job scam) is the live demo case.
Cr. No. 388/2026 (Tiruppur, investment app fraud) shares a mule account, a handler
number and a handset IMEI with it, so the cross-case link has something to find.
"""
from __future__ import annotations

import csv
import datetime as dt
import random
import shutil
import struct
import zipfile
import zlib
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
MAIN = HERE / "CR-412-2026-part-time-job-scam"
LINKED = HERE / "CR-388-2026-investment-app-fraud"
R = random.Random(412)

# Actors (all fictional)
S1 = "9361847205"       # telecaller SIM, Nila Telecom (CDR obtained)
S2 = "8754120963"       # second caller SIM, Megha Mobile (CDR obtained)
V = "9443617820"        # victim, Cr 412
V2 = "9655012478"       # victim, Cr 388
MULE_PH = "7010245836"  # registered mobile of the mule account
L2 = "6380917452"       # handler: top contact, night calls, forwarding target
S3 = "9786543120"       # caller SIM in Cr 388
ACTORS = {S1, S2, V, V2, MULE_PH, L2, S3}

MULE_AC, MULE_NAME = "50100482134821", "ARUN M"
VICTIM_AC, VICTIM_NAME = "20187465230011", "LAKSHMI S"
L2A = ("39874561200", "NAVEEN R", "SANGAM BANK")
L2B = ("77120045893", "SURESH K", "PONNI BANK")


def luhn(body: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(body)):
        d = int(ch)
        if i % 2 == 0:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return body + str((10 - total % 10) % 10)


IMEI_S1 = luhn("35847211048213")
IMEI_S2 = luhn("86209305512744")
IMEI_S3 = luhn("35190876220451")
IMSI = {S1: "404870311284519", S2: "404920754120963", S3: "404870786543120"}

NILA_CELLS = [("404-87-1203-31", "Gandhipuram, Coimbatore"), ("404-87-1203-32", "Gandhipuram, Coimbatore"),
              ("404-87-1342-12", "Ukkadam, Coimbatore"), ("404-87-1210-21", "Peelamedu, Coimbatore"),
              ("404-87-1199-23", "Saibaba Colony, Coimbatore"), ("404-87-1187-11", "R.S. Puram, Coimbatore")]
NILA_CELL_W = [30, 22, 18, 12, 10, 8]
TPR_CELLS = [("404-87-2214-31", "Avinashi Road, Tiruppur"), ("404-87-2230-11", "Palladam, Tiruppur")]
MEGHA_CELLS = [("40492-5501-2231", "Ukkadam Main Rd, Coimbatore"), ("40492-5501-2232", "Town Hall, Coimbatore"),
               ("40492-5507-1180", "Singanallur, Coimbatore")]
HOUR_W = [0.02, 0.01, 0.0015, 0.0015, 0.01, 0.05, 0.3, 0.8, 1.6, 2.4, 2.8, 2.9,
          2.6, 2.5, 2.7, 2.8, 2.6, 2.3, 1.9, 1.6, 1.2, 0.8, 0.4, 0.1]


def T(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%d-%m-%Y %H:%M:%S")


def mobile() -> str:
    while True:
        n = R.choice("6789") + f"{R.randrange(10**9):09d}"
        if n not in ACTORS:
            return n


def rand_ts(start: dt.date, days: int, night: bool = False) -> dt.datetime:
    d = start + dt.timedelta(days=R.randrange(days))
    h = R.choice([2, 3]) if night else R.choices(range(24), HOUR_W)[0]
    return dt.datetime(d.year, d.month, d.day, h, R.randrange(60), R.randrange(60))


def call_dur() -> int:
    x = R.random()
    if x < .55:
        return R.randint(0, 25)
    if x < .88:
        return R.randint(26, 150)
    return R.randint(151, 900)


def ev(ts, a, b, kind="call", dur=None):
    """One telecom event: a originates, b receives. kind: call | sms | fwd."""
    return {"ts": ts, "a": a, "b": b, "kind": kind, "dur": 0 if kind == "sms" else (call_dur() if dur is None else dur)}


# ---------------------------------------------------------------- telecom events
OCT1, NOV1 = dt.date(2026, 10, 1), dt.date(2026, 11, 1)

shared_s1_s2 = [ev(rand_ts(OCT1, 61), *R.choice([(S1, S2), (S2, S1)])) for _ in range(172)]

story_calls = [  # calls with the victim; each transfer follows one of them
    ev(T("02-11-2026 19:05:12"), S1, V, dur=145),
    ev(T("03-11-2026 10:58:00"), S1, V, dur=412),   # registration fee, paid 14 min after the call ends
    ev(T("04-11-2026 10:15:00"), S1, V, dur=655),
    ev(T("04-11-2026 18:40:31"), S2, V, dur=220),
    ev(T("05-11-2026 14:25:05"), S2, V, dur=318),
    ev(T("05-11-2026 16:02:00"), S1, V, dur=498),
    ev(T("06-11-2026 09:31:00"), S2, V, dur=402),
    ev(T("06-11-2026 12:58:00"), S1, V, dur=362),
    ev(T("07-11-2026 11:00:40"), V, S1, dur=95),     # victim asks for a refund
]


def s1_events() -> list[dict]:
    evs = list(shared_s1_s2) + [e for e in story_calls if S1 in (e["a"], e["b"])]
    evs += [ev(rand_ts(OCT1, 61), *R.choice([(S1, L2), (L2, S1)])) for _ in range(452)]
    evs += [ev(rand_ts(NOV1, 30, night=True), *R.choice([(S1, L2), (L2, S1)]), dur=R.randint(40, 300)) for _ in range(14)]
    evs += [ev(rand_ts(OCT1, 61), *R.choice([(S1, MULE_PH), (MULE_PH, S1)])) for _ in range(23)]
    assoc = [(mobile(), R.randint(20, 150)) for _ in range(30)]
    for num, n in assoc:
        evs += [ev(rand_ts(OCT1, 61), *R.choice([(S1, num), (num, S1)])) for _ in range(n)]
    # dialling campaign on 05-06 Nov: short calls to fresh numbers (the activity spike)
    evs += [ev(rand_ts(dt.date(2026, 11, 5), 2), S1, mobile(), dur=R.randint(0, 40)) for _ in range(1400)]
    pool = list({mobile() for _ in range(38000)})
    remaining = 100_000 - 3 - len(evs)
    for _ in range(remaining):
        kind = R.choices(["out", "in", "smso", "smsi"], [70, 15, 5, 10])[0]
        other = R.choice(pool)
        ts = rand_ts(OCT1, 61)
        if kind == "out":
            evs.append(ev(ts, S1, other))
        elif kind == "in":
            evs.append(ev(ts, other, S1))
        elif kind == "smso":
            evs.append(ev(ts, S1, other, "sms"))
        else:
            evs.append(ev(ts, other, S1, "sms"))
    return evs


def s2_events() -> list[dict]:
    evs = list(shared_s1_s2) + [e for e in story_calls if S2 in (e["a"], e["b"])]
    evs += [ev(rand_ts(OCT1, 61), *R.choice([(S2, L2), (L2, S2)])) for _ in range(86)]
    evs += [ev(rand_ts(NOV1, 30, night=True), *R.choice([(S2, L2), (L2, S2)]), dur=R.randint(40, 240)) for _ in range(9)]
    for t in ["05-11-2026 17:12:40", "05-11-2026 19:48:02", "06-11-2026 15:20:11",
              "06-11-2026 18:05:37", "07-11-2026 10:41:09", "07-11-2026 11:03:55"]:
        evs.append(ev(T(t), S2, L2, "fwd", dur=R.randint(30, 200)))   # calls to S2 diverted to the handler
    pool = list({mobile() for _ in range(1500)})
    for _ in range(3600 - len(evs)):
        other = R.choice(pool)
        kind = R.choices(["out", "in", "smso", "smsi"], [55, 30, 5, 10])[0]
        ts = rand_ts(OCT1, 61)
        a, b = (S2, other) if kind in ("out", "smso") else (other, S2)
        evs.append(ev(ts, a, b, "sms" if kind.startswith("sms") else "call"))
    return evs


def s3_events() -> list[dict]:
    evs = [ev(rand_ts(OCT1, 31), *R.choice([(S3, L2), (L2, S3)])) for _ in range(56)]
    evs += [ev(rand_ts(OCT1, 31, night=True), S3, L2, dur=R.randint(40, 200)) for _ in range(4)]
    evs += [ev(T(t), S3, V2, dur=d) for t, d in [("11-10-2026 17:20:10", 260), ("12-10-2026 11:05:00", 540),
                                                 ("14-10-2026 19:10:44", 180), ("15-10-2026 15:42:00", 610),
                                                 ("16-10-2026 10:12:31", 75)]]
    pool = list({mobile() for _ in range(900)})
    for _ in range(1500 - len(evs)):
        other = R.choice(pool)
        a, b = R.choice([(S3, other), (other, S3)])
        evs.append(ev(rand_ts(OCT1, 31), a, b))
    return evs


# ---------------------------------------------------------------- CDR writers
NILA_TYPES = {("call", True): "MOC", ("call", False): "MTC", ("sms", True): "SMSMO", ("sms", False): "SMSMT", ("fwd", True): "CFW"}
MEGHA_TYPES = {("call", True): "Outgoing", ("call", False): "Incoming", ("sms", True): "SMS Out", ("sms", False): "SMS In", ("fwd", True): "Call Fwd"}


def write_nila_cdr(path: Path, target: str, evs: list[dict], imei_for, cells, cell_w, period: str, ref: str, bad_rows: bool):
    evs = sorted(evs, key=lambda e: e["ts"])
    rows = []
    for e in evs:
        out = e["a"] == target
        cell = R.choices(cells, cell_w)[0] if cell_w else R.choice(cells)
        rows.append([e["a"], e["b"], e["ts"].strftime("%d-%m-%Y"), e["ts"].strftime("%H:%M:%S"), e["dur"],
                     NILA_TYPES[(e["kind"], out)], imei_for(e["ts"]), IMSI[target], cell[0], cell[1], "TN"])
    if bad_rows:   # three rows a real file might carry; each must be rejected with its reason
        bad = [[S1, mobile(), "31-11-2026", "10:14:09", 37, "MOC", IMEI_S1, IMSI[S1], *NILA_CELLS[0], "TN"],
               [S1, "", "12-11-2026", "16:40:51", 64, "MOC", IMEI_S1, IMSI[S1], *NILA_CELLS[1], "TN"],
               [mobile(), S1, "21-11-2026", "12:02:33", "1O5", "MTC", IMEI_S1, IMSI[S1], *NILA_CELLS[2], "TN"]]
        for pos, row in zip(sorted(R.sample(range(5000, 95000), 3)), bad):
            rows.insert(pos, row)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["NILA TELECOM LIMITED"] + [""] * 11)
        w.writerow(["CALL DETAIL RECORD (CDR)"] + [""] * 11)
        w.writerow([f"Target Number : {target}"] + [""] * 11)
        w.writerow([f"Period : {period}"] + [""] * 11)
        w.writerow([f"Generated : 02-12-2026 11:05:22 | Ref : {ref}"] + [""] * 11)
        w.writerow([""] * 12)
        w.writerow(["Sl No", "Calling Number", "Called Number", "Call Date", "Call Time", "Duration(Sec)", "Call Type",
                    "IMEI", "IMSI", "First Cell ID", "First Cell Address", "Roaming Circle"])
        for i, row in enumerate(rows, 1):
            w.writerow([i, *row])
    return len(rows)


def write_megha_cdr(path: Path, evs: list[dict]):
    wb = Workbook()
    ws = wb.active
    ws.title = "CDR"
    ws.append(["Megha Mobile Private Limited"])
    ws.append([f"CDR for MSISDN {S2} from 01/10/2026 to 30/11/2026"])
    ws.append(["Prepared for : Cyber Crime Police Station, Coimbatore City | Letter No. CCW/CBE/412/2026"])
    ws.append([])
    ws.append(["Target No", "B Party No", "Date & Time", "Dur(s)", "Type", "IMEI No", "IMSI No", "Cell Global ID", "Site Address"])
    for e in sorted(evs, key=lambda e: e["ts"]):
        out = e["a"] == S2
        other = e["b"] if out else e["a"]
        imei = IMEI_S1 if e["ts"].date() in (dt.date(2026, 11, 1), dt.date(2026, 11, 2)) else IMEI_S2
        cell = R.choice(MEGHA_CELLS)
        ws.append([int(S2), int(other), e["ts"].strftime("%d/%m/%Y %H:%M:%S"), e["dur"], MEGHA_TYPES[(e["kind"], out)],
                   imei, IMSI[S2], cell[0], cell[1]])
    for col, width in zip("ABCDEFGHI", [14, 14, 21, 8, 10, 18, 18, 18, 30]):
        ws.column_dimensions[col].width = width
    wb.save(path)


# ---------------------------------------------------------------- bank ledgers
def ref12(prefix="63") -> str:
    return prefix + f"{R.randrange(10**10):010d}"


def inr(paise: int) -> str:
    """Indian digit grouping: 15860000 -> '1,58,600.00'."""
    rupees, p = divmod(abs(paise), 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return f"{'-' if paise < 0 else ''}{s}.{p:02d}"


def rs(x: float) -> int:
    return int(round(x * 100))


mule, victim = [], []          # ledger rows: ts, desc_mule/desc_victim, ref, debit, credit (paise)


def mule_tx(ts, desc, ref, debit=0, credit=0, keep=True):
    mule.append({"ts": ts, "desc": desc, "ref": ref, "debit": debit, "credit": credit, "bg": not keep})


def victim_tx(ts, desc, ref, debit=0, credit=0):
    victim.append({"ts": ts, "desc": desc, "ref": ref, "debit": debit, "credit": credit})


def layer_out(ts, amount, to=None):
    ac, name, bank = to or R.choice([L2A, L2B])
    mule_tx(ts, f"IMPS/P2A/{(r := ref12('63'))}/{name}/{bank}/{ac}", r, debit=amount)


# Story: the victim's six transfers and the mule's onward transfers (same UPI/IMPS refs on both sides)
story = [
    ("03-11-2026 11:19:10", rs(2000), "UPI", "REGISTRATION FEE", "03-11-2026 11:19:44", []),
    ("04-11-2026 10:31:00", rs(25000), "UPI", "TASK PAYMENT", "04-11-2026 10:31:40", [("04-11-2026 10:47:05", rs(24500), L2A)]),
    ("05-11-2026 14:35:40", rs(49900), "UPI", "TASK PAYMENT", "05-11-2026 14:36:12", [("05-11-2026 14:52:30", rs(50000), L2B)]),
    ("05-11-2026 16:18:02", rs(100000), "UPI", "TASK PAYMENT", "05-11-2026 16:18:40", [("05-11-2026 16:33:15", rs(100000), L2A)]),
    ("06-11-2026 09:44:10", rs(150000), "IMPS", "TASK PAYMENT", "06-11-2026 09:44:55",
     [("06-11-2026 10:05:20", rs(90000), L2B), ("06-11-2026 10:31:02", rs(20000), "ATM"),
      ("06-11-2026 10:33:47", rs(20000), "ATM"), ("06-11-2026 10:36:15", rs(20000), "ATM")]),
    ("06-11-2026 13:11:30", rs(158600), "IMPS", "TASK PAYMENT", "06-11-2026 13:12:05", [("06-11-2026 13:29:44", rs(150000), L2A)]),
]
for v_ts, amt, mode, purpose, m_ts, outs in story:
    ref = ref12("63")
    if mode == "UPI":
        victim_tx(T(v_ts), f"UPI/DR/{ref}/{MULE_NAME}/KAVB/{MULE_PH}@kvb/{purpose}", ref, debit=amt)
        mule_tx(T(m_ts), f"UPI/{ref}/{V}@vgb/{purpose}", ref, credit=amt)
    else:
        victim_tx(T(v_ts), f"IMPS/P2A/{ref}/{MULE_NAME}/KAVERI BANK/{MULE_AC}", ref, debit=amt)
        mule_tx(T(m_ts), f"IMPS/P2A/{ref}/{VICTIM_NAME}/VAIGAI BANK/{VICTIM_AC}", ref, credit=amt)
    for o_ts, o_amt, to in outs:
        if to == "ATM":
            mule_tx(T(o_ts), "ATM WDL/KAVB ATM GANDHIPURAM/CBE", "ATM" + f"{R.randrange(10**6):06d}", debit=o_amt)
        else:
            layer_out(T(o_ts), o_amt, to)
reward = ref12("63")
victim_tx(T("03-11-2026 12:05:26"), f"UPI/CR/{reward}/{MULE_NAME}/KAVB/{MULE_PH}@kvb/TASK REWARD", reward, credit=rs(1250))
mule_tx(T("03-11-2026 12:05:20"), f"UPI/{reward}/{V}@vgb/TASK REWARD", reward, debit=rs(1250))

# Other victims' money passing through the mule account (Sep to Nov)
episodes = [("18-09-2026 15:12:40", 38000, "8124590367@sangam"), ("27-09-2026 11:40:05", 72500, "9894012736@ponni"),
            ("12-10-2026 11:21:30", 85000, f"{V2}@ponni"), ("15-10-2026 16:02:12", 120000, f"{V2}@ponni"),
            ("22-10-2026 12:44:51", 46000, "7397105248@kvb"), ("09-11-2026 13:05:33", 64000, "9003127845@sangam"),
            ("14-11-2026 17:31:09", 95000, "6382740195@vgb"), ("21-11-2026 10:52:47", 41000, "8668021457@ponni")]
for ts, amount, vpa in episodes:
    t0, ref = T(ts), ref12("63")
    mule_tx(t0, f"UPI/{ref}/{vpa}/INVESTMENT" if "@ponni" in vpa and vpa.startswith(V2) else f"UPI/{ref}/{vpa}/TASK PAYMENT", ref, credit=rs(amount))
    left, t = rs(amount * R.uniform(0.88, 1.0)), t0
    left -= left % rs(500)
    while left > 0:
        t += dt.timedelta(minutes=R.randint(6, 14), seconds=R.randint(0, 59))
        part = left if left <= rs(60000) else rs(R.choice([40000, 50000]))
        if R.random() < .25 and part <= rs(20000):
            mule_tx(t, "ATM WDL/KAVB ATM GANDHIPURAM/CBE", "ATM" + f"{R.randrange(10**6):06d}", debit=part)
        else:
            layer_out(t, part)
        left -= part

# Everyday background on the mule account
d = dt.date(2026, 9, 1)
mule_tx(dt.datetime(2026, 9, 2, 11, 5, 14), "CASH DEP/GANDHIPURAM BR", "CSH" + f"{R.randrange(10**6):06d}", credit=rs(6000), keep=False)
while d <= dt.date(2026, 11, 30):
    for _ in range(R.choice([0, 1, 1, 2])):
        t = dt.datetime(d.year, d.month, d.day, R.randint(8, 21), R.randrange(60), R.randrange(60))
        shop = R.choice(["annapoorna.stores@kvb", "sri.murugan.fuels@sangam", "nila.recharge@kvb", "kovai.medicals@ponni", "tea.stall.raju@vgb"])
        r = ref12("63")
        mule_tx(t, f"UPI/{r}/{shop}/PAYMENT", r, debit=rs(R.choice([60, 120, 149, 240, 380, 499, 650, 1200])), keep=False)
    if R.random() < .12:
        t = dt.datetime(d.year, d.month, d.day, R.randint(9, 20), R.randrange(60), R.randrange(60))
        r = ref12("63")
        mule_tx(t, f"UPI/{r}/{mobile()}@kvb/SENT", r, credit=rs(R.choice([500, 1000, 1500, 2000, 3000])), keep=False)
    d += dt.timedelta(days=1)

# Everyday background on the victim's account
for month in (10, 11):
    t = dt.datetime(2026, month, 1, 9, 12, 7)
    victim_tx(t, f"NEFT/N30{R.randrange(10**7):07d}/SALARY {'OCT' if month == 10 else 'NOV'}26/TEXCO GARMENTS PVT LTD", "N30" + f"{R.randrange(10**7):07d}", credit=rs(38500))
    for desc, amt, day in [("ELECTRICITY BILL", 1840 if month == 10 else 2115, 6), ("TERM FEE", 12500, 9), ("MOBILE RECHARGE", 299, 12)]:
        r = ref12("63")
        victim_tx(dt.datetime(2026, month, day, R.randint(9, 20), R.randrange(60), R.randrange(60)),
                  f"UPI/DR/{r}/{desc}/VGB/payee{R.randrange(100, 999)}@vgb/{desc}", r, debit=rs(amt))
victim_tx(T("05-11-2026 13:40:18"), "FD PREMAT CLOSURE/FD00412377", "FD00412377", credit=rs(200000))
victim_tx(T("06-11-2026 08:55:42"), "GOLD LOAN DISB/GL0098123", "GL0098123", credit=rs(100000))
d = dt.date(2026, 10, 1)
while d <= dt.date(2026, 11, 30):
    if R.random() < .55:
        t = dt.datetime(d.year, d.month, d.day, R.randint(8, 20), R.randrange(60), R.randrange(60))
        shop = R.choice(["RS PURAM SUPERMARKET", "KOVAI MEDICALS", "SRI KRISHNA SWEETS", "VEGETABLE MARKET", "AMMA BAKERY"])
        r = ref12("63")
        victim_tx(t, f"UPI/DR/{r}/{shop}/VGB/{shop.split()[0].lower()}@vgb/PAYMENT", r, debit=rs(R.choice([90, 140, 230, 315, 480, 720, 1150])))
    if R.random() < .07:
        t = dt.datetime(d.year, d.month, d.day, R.randint(9, 19), R.randrange(60), R.randrange(60))
        victim_tx(t, "ATM WDL/VGB ATM RS PURAM/CBE", "ATM" + f"{R.randrange(10**6):06d}", debit=rs(R.choice([2000, 3000, 5000])))
    d += dt.timedelta(days=1)


def with_balances(rows, opening: int, floor: int):
    """Sort, drop background debits that would overdraw, attach running balances."""
    out, bal = [], opening
    for r in sorted(rows, key=lambda r: r["ts"]):
        if r.get("bg") and r["debit"] and bal - r["debit"] < floor:
            continue
        bal += r["credit"] - r["debit"]
        assert bal >= 0, r
        out.append({**r, "bal": bal})
    return out


def write_kaveri(path: Path, rows, start: dt.date, end: dt.date, drop_one: bool):
    sel = [r for r in rows if start <= r["ts"].date() <= end]
    opening = sel[0]["bal"] - sel[0]["credit"] + sel[0]["debit"]
    if drop_one:   # the copy received is missing one row, so the running balance breaks once
        idx = next(i for i, r in enumerate(sel) if i > 20 and r.get("bg") and r["debit"])
        sel = sel[:idx] + sel[idx + 1:]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["KAVERI BANK LIMITED"])
        w.writerow(["Branch : Gandhipuram, Coimbatore | IFSC : KAVB0000412"])
        w.writerow([f"Statement of Account No : {MULE_AC}"])
        w.writerow([f"Account Holder : {MULE_NAME} | Registered Mobile : {MULE_PH}"])
        w.writerow([f"Statement Period : {start:%d-%m-%Y} to {end:%d-%m-%Y}"])
        w.writerow([f"Opening Balance : {inr(opening)}"])
        w.writerow([])
        w.writerow(["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"])
        for r in sel:
            w.writerow([r["ts"].strftime("%d-%m-%Y %H:%M:%S"), r["ts"].strftime("%d-%m-%Y"), r["desc"], r["ref"],
                        inr(r["debit"]) if r["debit"] else "", inr(r["credit"]) if r["credit"] else "", inr(r["bal"])])


def write_vaigai(path: Path, rows, opening: int):
    wb = Workbook()
    ws = wb.active
    ws.title = "Statement"
    ws.append(["VAIGAI BANK"])
    ws.append(["Statement of Account"])
    ws.append([f"Account Name : {VICTIM_NAME}"])
    ws.append([f"Account No : {VICTIM_AC} | Registered Mobile : {V}"])
    ws.append(["Branch : R.S. Puram, Coimbatore | Period : 01/10/2026 - 30/11/2026"])
    ws.append([f"Opening Balance : {opening / 100:.2f}"])
    ws.append([])
    ws.append(["Tran Date", "Particulars", "Chq No", "Withdrawals", "Deposits", "Balance"])
    for r in rows:
        ws.append([r["ts"].strftime("%d/%m/%Y %H:%M:%S"), r["desc"], r["ref"],
                   r["debit"] / 100 if r["debit"] else None, r["credit"] / 100 if r["credit"] else None, r["bal"] / 100])
    for col, width in zip("ABCDEF", [21, 64, 16, 13, 13, 14]):
        ws.column_dimensions[col].width = width
    wb.save(path)


def write_png(path: Path, w: int = 620, h: int = 420):
    """A grey 'scanned passbook page': ruled lines, no text layer."""
    rows = []
    for y in range(h):
        line = 168 if (y % 28 in (0, 1) and 40 < y < h - 30) else 236 - (y * 7 // h)
        rows.append(b"\x00" + bytes(min(255, line + ((x * 31 + y * 17) % 9)) for x in range(w)))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


def main():
    for folder in (MAIN, LINKED):   # empty in place: the folder itself may be open in Explorer or a shell
        folder.mkdir(parents=True, exist_ok=True)
        for p in folder.iterdir():
            shutil.rmtree(p) if p.is_dir() else p.unlink()

    s1_imei = lambda ts: IMEI_S1
    n = write_nila_cdr(MAIN / f"CDR_NilaTelecom_{S1}.csv", S1, s1_events(), s1_imei, NILA_CELLS, NILA_CELL_W,
                       "01-10-2026 00:00:00 to 30-11-2026 23:59:59", "CCW/CBE/412/2026", bad_rows=True)
    write_megha_cdr(MAIN / f"CDR_MeghaMobile_{S2}.xlsx", s2_events())

    mule_rows = with_balances(mule, opening=rs(1840.20), floor=rs(150))
    write_kaveri(MAIN / f"Statement_KaveriBank_{MULE_AC}.csv", mule_rows, dt.date(2026, 10, 1), dt.date(2026, 11, 30), drop_one=True)
    victim_rows = with_balances(victim, opening=rs(312450.75), floor=rs(1000))
    write_vaigai(MAIN / f"Statement_VaigaiBank_{VICTIM_AC}.xlsx", victim_rows, rs(312450.75))

    scan = MAIN / "passbook_page_scan.png"
    write_png(scan)
    with zipfile.ZipFile(MAIN / "complaint_photos.zip", "w") as z:
        z.write(scan, "photo_01.png")

    s3_imei = lambda ts: IMEI_S1 if dt.date(2026, 10, 10) <= ts.date() <= dt.date(2026, 10, 25) else IMEI_S3
    write_nila_cdr(LINKED / f"CDR_NilaTelecom_{S3}.csv", S3, s3_events(), s3_imei, TPR_CELLS + NILA_CELLS[:2], None,
                   "01-10-2026 00:00:00 to 31-10-2026 23:59:59", "CCW/TPR/388/2026", bad_rows=False)
    write_kaveri(LINKED / f"Statement_KaveriBank_{MULE_AC}_Sep-Oct.csv", mule_rows, dt.date(2026, 9, 1), dt.date(2026, 10, 31), drop_one=False)

    print(f"S1 CDR rows: {n:,} | mule rows: {len(mule_rows)} | victim rows: {len(victim_rows)}")
    print(f"IMEI S1 {IMEI_S1} | S2 {IMEI_S2} | S3 {IMEI_S3}")


if __name__ == "__main__":
    main()
