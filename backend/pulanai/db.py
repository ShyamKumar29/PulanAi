"""Embedded PostgreSQL 16 (pgserver), bound to 127.0.0.1, plus the schema."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pgserver
import psutil
import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent.parent          # repo root (police/)
DATA_DIR = Path(os.environ.get("PULANAI_DATA", ROOT / "backend" / ".data"))
DEMO_DATA = ROOT / "demo-data"
_uri: str | None = None
_server = None

SCHEMA = r"""
create table if not exists users (
  id serial primary key,
  username text unique not null,
  display_name text not null,
  rank_title text not null default '',
  station text not null default '',
  role text not null check (role in ('io', 'admin')),
  pw_hash text not null,
  active boolean not null default true,
  failed_attempts int not null default 0,
  locked_until timestamptz,
  created_at timestamptz not null default now()
);
create table if not exists sessions (
  token_hash text primary key,
  user_id int not null references users(id),
  created_at timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  locked boolean not null default false
);
create table if not exists cases (
  id serial primary key,
  cr_no text not null,
  title text not null,
  station text not null,
  folder text,
  owner_id int not null references users(id),
  created_at timestamptz not null default now(),
  unique (cr_no, station)
);
create table if not exists files (
  id serial primary key,
  case_id int not null references cases(id),
  rel_path text not null,
  size_bytes bigint not null,
  mtime timestamptz,
  sha256 text not null,
  detected_type text not null,
  confirmed_type text,
  detect_reason jsonb not null default '{}',
  provider text, target text, holder text, reg_mobile text,
  meta jsonb not null default '{}',
  status text not null default 'scanned',
  summary jsonb,
  first_read timestamptz not null default now(),
  unique (case_id, rel_path)
);
create table if not exists cdr (
  id bigserial primary key,
  case_id int not null, file_id int not null, src_row int not null,
  target text not null, a_party text not null, b_party text not null, other text not null,
  direction text not null, kind text not null,
  ts timestamp not null, duration_s int not null,
  imei text, imsi text, cell_id text, cell_addr text
);
create index if not exists cdr_case_other on cdr (case_id, other);
create index if not exists cdr_case_target_ts on cdr (case_id, target, ts);
create table if not exists txn (
  id bigserial primary key,
  case_id int not null, file_id int not null, src_row int not null,
  account text not null, holder text, bank text,
  ts timestamp not null,
  description text not null, ref text,
  debit numeric(14, 2) not null default 0,
  credit numeric(14, 2) not null default 0,
  balance numeric(14, 2),
  mode text, cp_name text, cp_account text, cp_phone text
);
create index if not exists txn_case_account_ts on txn (case_id, account, ts);
create index if not exists txn_case_ref on txn (case_id, ref);
create table if not exists rejects (
  id bigserial primary key,
  case_id int not null, file_id int not null, src_row int not null,
  reason text not null, raw text not null
);
create table if not exists entities (
  case_id int not null, kind text not null, value text not null, file_id int not null,
  hits int not null,
  primary key (case_id, kind, value, file_id)
);
create index if not exists entities_value on entities (kind, value);
create table if not exists chat (
  id bigserial primary key,
  case_id int not null, user_id int not null,
  question text not null, answer jsonb not null,
  created_at timestamptz not null default now()
);
create table if not exists memory (
  case_id int not null, key text not null, value text not null, source text not null,
  updated_at timestamptz not null default now(),
  primary key (case_id, key)
);
create table if not exists outputs (
  id serial primary key,
  case_id int not null, kind text not null, version int not null,
  path text not null, sha256 text not null, created_by int not null,
  created_at timestamptz not null default now()
);
create table if not exists audit_log (
  seq bigint primary key,
  ts timestamptz not null,
  user_id int, username text, role text,
  action text not null, case_id int,
  detail jsonb not null,
  prev_hash text not null, hash text not null
);
create or replace function pulan_append_only() returns trigger language plpgsql as $$
begin
  raise exception 'audit_log is append-only: % blocked', tg_op;
end $$;
create or replace trigger audit_no_change before update or delete on audit_log
  for each row execute function pulan_append_only();
create or replace trigger audit_no_truncate before truncate on audit_log
  for each statement execute function pulan_append_only();
"""


def start(data_dir: Path = DATA_DIR, reset: bool = False) -> str:
    """Start (or attach to) the embedded server; create the schema. Returns the connection URI."""
    global _uri, _server
    pg = data_dir / "pg"
    if reset and pg.exists():
        _stop(pg)                           # a server left running holds the files open
        shutil.rmtree(pg)
    pg.mkdir(parents=True, exist_ok=True)
    for attempt in range(4):
        try:
            _recover_if_crashed(pg)
            _server = pgserver.get_server(pg, cleanup_mode="stop")
            _uri = _server.get_uri()
            with connect() as c:
                c.execute(SCHEMA)
            return _uri
        except (psycopg.OperationalError, subprocess.SubprocessError):
            if attempt == 3:
                raise
            # a server left behind by a run that was killed can be half-alive: stop it, then start clean
            pgserver.PostgresServer._instances.pop(pg.resolve(), None)
            _stop(pg)
            time.sleep(1)
    return _uri


def _running(pg: Path) -> bool:
    """The postmaster named in postmaster.pid is alive. (`pg_ctl status` logs an error when it is not.)"""
    try:
        pid = int((pg / "postmaster.pid").read_text().split()[0])
        return psutil.Process(pid).name().lower().startswith("postgres")      # name check: Windows reuses pids
    except (OSError, ValueError, IndexError, psutil.Error):
        return False


def _stop(pg: Path) -> None:
    """Clean shutdown (writes a checkpoint, so the next start needs no recovery); immediate only if that fails."""
    for mode in ("fast", "immediate"):
        if not _running(pg):
            return
        try:
            pgserver.pg_ctl(["-m", mode, "-w", "-t", "60", "stop"], pgdata=pg, timeout=75)
            return
        except subprocess.SubprocessError:
            pass


def _recover_if_crashed(pg: Path) -> None:
    """Finish crash recovery with the log file outside the data folder, then shut down cleanly.

    After an unclean exit Postgres re-syncs every file in its data folder. On Windows the log that pgserver
    keeps there is held open by pg_ctl, so that sync waits ~30 s on a sharing violation: longer than
    pgserver's 10 s start timeout, which then kills the start and leaves the database crashed again."""
    if not (pg / "PG_VERSION").exists() or _running(pg):
        return
    state = next((ln.split(":", 1)[1].strip() for ln in pgserver.pg_controldata([], pgdata=pg, timeout=30).splitlines()
                  if ln.startswith("Database cluster state")), "shut down")
    if state.startswith("shut down"):
        return
    # stale (its postmaster is gone); pg_ctl -w takes a pid file under 2 s old for the server it just started
    (pg / "postmaster.pid").unlink(missing_ok=True)
    with socket.socket() as s:                   # recovery needs a port; nothing connects to it
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    print("The database was not shut down cleanly last time; recovering it (this can take a minute)...", flush=True)
    pgserver.pg_ctl(["-w", "-t", "300", "-o", f"-h 127.0.0.1 -p {port}", "-l", str(pg.parent / "pg-recovery.log"),
                     "start"], pgdata=pg, timeout=320)
    _stop(pg)


def connect() -> psycopg.Connection:
    """New connection; use as `with connect() as c:` (commits on success, rolls back on error)."""
    if _uri is None:
        raise RuntimeError("database not started")
    return psycopg.connect(_uri, row_factory=dict_row)


def version() -> str:
    with connect() as c:
        return c.execute("show server_version").fetchone()["server_version"]
