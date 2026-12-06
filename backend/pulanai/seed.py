"""Demo accounts and a second, already-imported case (Cr. No. 388/2026) so cross-case links have
something to find. All people, numbers and accounts are fictional. These passwords are demo values."""
from __future__ import annotations

from . import audit, auth, db, intake

USERS = [
    ("meena", "Insp. K. Meena", "Inspector of Police", "Coimbatore City Cyber Crime PS", "io", "Meena@412"),
    ("karthik", "SI R. Karthik", "Sub-Inspector of Police", "Tiruppur City Cyber Crime PS", "io", "Karthik@388"),
    ("admin", "System Administrator", "Administrator", "District Cyber Cell, Coimbatore", "admin", "Admin@2026"),
]
DEMO_412 = {"cr_no": "412/2026", "title": "Part-time job (task) fraud on complainant LAKSHMI S",
            "station": "Coimbatore City Cyber Crime PS", "complainant_name": "LAKSHMI S",
            "complainant_mobile": "9443617820", "folder": str(db.DEMO_DATA / "CR-412-2026-part-time-job-scam")}


def ensure() -> None:
    with db.connect() as c:
        if c.execute("select count(*) n from users").fetchone()["n"]:
            return
        for username, name, rank, station, role, pw in USERS:
            c.execute("insert into users (username, display_name, rank_title, station, role, pw_hash)"
                      " values (%s, %s, %s, %s, %s, %s)", (username, name, rank, station, role, auth.hash_pw(pw)))
        audit.log(c, None, "system.seed_users", users=[u[0] for u in USERS])
        karthik = c.execute("select * from users where username = 'karthik'").fetchone()
    folder = db.DEMO_DATA / "CR-388-2026-investment-app-fraud"
    if not folder.exists():
        return
    with db.connect() as c:
        case = intake.create_case(c, karthik, "388/2026", "Investment app fraud on complainant (mobile 9655012478)",
                                  "Tiruppur City Cyber Crime PS", "", "9655012478")
        case = intake.link_folder(c, karthik, case, str(folder))
    for _ in intake.scan(case, karthik):
        pass
    intake.confirm(case, karthik, {})
    for _ in intake.import_all(case, karthik):
        pass
