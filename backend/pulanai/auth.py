"""Sign-in, sessions, the 30-minute auto-lock and role checks (FR-1), all enforced server-side."""
from __future__ import annotations

import datetime as dt
import hashlib
import secrets

import bcrypt
from fastapi import Depends, HTTPException, Request

from . import audit, db

COOKIE = "pulan_session"
IDLE_LOCK = dt.timedelta(minutes=30)
MAX_FAILS, FAIL_LOCK = 5, dt.timedelta(minutes=5)
USER_COLS = "u.id, u.username, u.display_name, u.rank_title, u.station, u.role, u.active"


def hash_pw(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(12)).decode()


def check_pw(pw: str, pw_hash: str) -> bool:
    return bcrypt.checkpw(pw.encode(), pw_hash.encode())


def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def err(status: int, code: str, en: str, ta: str) -> HTTPException:
    return HTTPException(status, {"code": code, "en": en, "ta": ta})


def public(u: dict) -> dict:
    return {k: u[k] for k in ("id", "username", "display_name", "rank_title", "station", "role")}


def login(username: str, password: str) -> tuple[str, dict]:
    with db.connect() as c:
        u = c.execute("select * from users where username = %s", (username.strip().lower(),)).fetchone()
        now = dt.datetime.now(dt.timezone.utc)
        if u and u["locked_until"] and u["locked_until"] > now:
            mins = int((u["locked_until"] - now).total_seconds() // 60) + 1
            raise err(429, "too_many_attempts", f"Too many wrong passwords. Try again in {mins} min.",
                      f"பல முறை தவறான கடவுச்சொல். {mins} நிமிடம் கழித்து முயலுங்கள்.")
        if not u or not u["active"] or not check_pw(password, u["pw_hash"]):
            if u:
                fails = u["failed_attempts"] + 1
                until = now + FAIL_LOCK if fails >= MAX_FAILS else None
                c.execute("update users set failed_attempts = %s, locked_until = %s where id = %s",
                          (0 if until else fails, until, u["id"]))
            audit.log(c, None, "auth.login_failed", username=username[:64])
            c.commit()
            raise err(401, "bad_credentials", "Wrong username or password.", "பயனர் பெயர் அல்லது கடவுச்சொல் தவறு.")
        c.execute("update users set failed_attempts = 0, locked_until = null where id = %s", (u["id"],))
        token = secrets.token_urlsafe(32)
        c.execute("insert into sessions (token_hash, user_id) values (%s, %s)", (_th(token), u["id"]))
        audit.log(c, u, "auth.login")
        return token, public(u)


def _session(request: Request) -> tuple[str, dict]:
    token = request.cookies.get(COOKIE)
    if not token:
        raise err(401, "signed_out", "Please sign in.", "உள்நுழையவும்.")
    with db.connect() as c:
        row = c.execute(f"select s.token_hash, s.last_seen, s.locked, {USER_COLS} from sessions s"
                        " join users u on u.id = s.user_id where s.token_hash = %s", (_th(token),)).fetchone()
    if not row or not row["active"]:
        raise err(401, "signed_out", "Please sign in.", "உள்நுழையவும்.")
    return row["token_hash"], row


def current_user(request: Request) -> dict:
    th, row = _session(request)
    with db.connect() as c:
        if not row["locked"] and dt.datetime.now(dt.timezone.utc) - row["last_seen"] > IDLE_LOCK:
            c.execute("update sessions set locked = true where token_hash = %s", (th,))
            audit.log(c, row, "auth.auto_lock", idle_minutes=30)
            row["locked"] = True
        if row["locked"]:
            c.commit()
            raise err(423, "locked", "Screen locked. Enter your password to continue.",
                      "திரை பூட்டப்பட்டது. தொடர கடவுச்சொல்லை உள்ளிடவும்.")
        c.execute("update sessions set last_seen = now() where token_hash = %s", (th,))
    return public(row)


def lock(request: Request) -> None:
    th, row = _session(request)
    with db.connect() as c:
        c.execute("update sessions set locked = true where token_hash = %s", (th,))
        audit.log(c, row, "auth.lock")


def unlock(request: Request, password: str) -> dict:
    th, row = _session(request)
    with db.connect() as c:
        pw_hash = c.execute("select pw_hash from users where id = %s", (row["id"],)).fetchone()["pw_hash"]
        if not check_pw(password, pw_hash):
            audit.log(c, row, "auth.unlock_failed")
            c.commit()
            raise err(401, "bad_credentials", "Wrong password.", "கடவுச்சொல் தவறு.")
        c.execute("update sessions set locked = false, last_seen = now() where token_hash = %s", (th,))
        audit.log(c, row, "auth.unlock")
    return public(row)


def logout(request: Request) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        with db.connect() as c:
            u = c.execute(f"select {USER_COLS} from sessions s join users u on u.id = s.user_id"
                          " where s.token_hash = %s", (_th(token),)).fetchone()
            c.execute("delete from sessions where token_hash = %s", (_th(token),))
            if u:
                audit.log(c, u, "auth.logout")


def require(role: str):
    def dep(request: Request, user: dict = Depends(current_user)) -> dict:
        if user["role"] != role:
            with db.connect() as c:
                audit.log(c, user, "access.denied", path=request.url.path, needs=role)
            if role == "io":
                raise err(403, "role_forbidden",
                          "Admin accounts cannot read case evidence, ask questions or generate documents. "
                          "Only the investigating officer can.",
                          "நிர்வாகி கணக்கு வழக்கு ஆதாரங்களைப் பார்க்கவோ, கேள்வி கேட்கவோ, ஆவணம் உருவாக்கவோ முடியாது. "
                          "விசாரணை அதிகாரி மட்டுமே முடியும்.")
            raise err(403, "role_forbidden", "This screen is for the administrator only.",
                      "இந்தத் திரை நிர்வாகிக்கு மட்டும்.")
        return user
    return dep
