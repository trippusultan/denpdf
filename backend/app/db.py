from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import settings

SCHEMA = """
create table if not exists documents (
  id text primary key,
  original_name text not null,
  safe_name text not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz,
  page_count integer not null default 0,
  byte_size bigint not null default 0,
  sha256 text not null,
  deleted_at timestamptz,
  kind text not null default 'pdf',
  notes text
);

create table if not exists versions (
  id text primary key,
  document_id text not null references documents(id) on delete cascade,
  operation text not null,
  output_name text not null,
  rel_path text not null,
  sha256 text not null,
  page_count integer not null default 0,
  byte_size bigint not null default 0,
  created_at timestamptz not null default now(),
  warnings jsonb not null default '[]'::jsonb,
  source_version_id text
);

create table if not exists events (
  id bigserial primary key,
  at timestamptz not null default now(),
  document_id text,
  version_id text,
  action text not null,
  actor text not null default 'local-owner',
  payload jsonb not null default '{}'::jsonb,
  document_sha256 text,
  output_sha256 text,
  delivery text not null default 'local-store'
);

create table if not exists signers (
  id text primary key,
  document_id text not null references documents(id) on delete cascade,
  name text not null,
  email text,
  token text not null unique,
  invited_at timestamptz not null default now(),
  consented_at timestamptz,
  consent_text text,
  signed_at timestamptz,
  delivery text
);

create table if not exists signature_fields (
  id text primary key,
  document_id text not null references documents(id) on delete cascade,
  signer_id text references signers(id) on delete set null,
  page integer not null,
  x real not null,
  y real not null,
  w real not null,
  h real not null,
  label text
);

create table if not exists backups (
  id text primary key,
  created_at timestamptz not null default now(),
  rel_path text not null,
  byte_size bigint not null,
  sha256 text not null
);
"""

_lock = threading.RLock()
_conn: psycopg.Connection | None = None


def connect(retries: int = 30, delay: float = 0.4) -> psycopg.Connection:
    last: Exception | None = None
    for _ in range(retries):
        try:
            conn = psycopg.connect(
                settings.denpdf_database_url,
                row_factory=dict_row,
                autocommit=True,
            )
            conn.execute("select 1")
            return conn
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(delay)
    raise RuntimeError(f"Could not connect to PostgreSQL at {settings.denpdf_database_url}: {last}")


def init_db() -> None:
    global _conn
    with _lock:
        if _conn is None or _conn.closed:
            _conn = connect()
        _conn.execute(SCHEMA)


@contextmanager
def db() -> Iterator[psycopg.Connection]:
    global _conn
    with _lock:
        if _conn is None or _conn.closed:
            init_db()
        assert _conn is not None
        yield _conn


def fetchall(sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def fetchone(sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
    with db() as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def execute(sql: str, params: tuple[Any, ...] | list[Any] = ()) -> None:
    with db() as conn:
        conn.execute(sql, params)


def jsonb(value: Any) -> Jsonb:
    if isinstance(value, Jsonb):
        return value
    return Jsonb(value)


def dump_json(value: Any) -> str:
    return json.dumps(value, default=str)
