"""Database connection. Settings come from environment variables or a local .env file (never committed)."""
from __future__ import annotations

import getpass
import os
from pathlib import Path

import pandas as pd
import psycopg
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def settings() -> dict:
    password = os.getenv("PGPASSWORD") or getpass.getpass("PostgreSQL password: ")
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "people_analytics"),
        "user": os.getenv("PGUSER", "people_analytics"),
        "password": password,
    }


def connect() -> psycopg.Connection:
    return psycopg.connect(**settings(), autocommit=True)


def engine():
    s = settings()
    url = URL.create("postgresql+psycopg", username=s["user"], password=s["password"], host=s["host"],
                     port=s["port"], database=s["dbname"])
    return create_engine(url)


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    conn.execute(path.read_text(encoding="utf-8"))


def copy_frame(conn: psycopg.Connection, table: str, df: pd.DataFrame) -> int:
    """Bulk-load a DataFrame with COPY. Column names must match the table."""
    cols = ", ".join(df.columns)
    with conn.cursor() as cur, cur.copy(f"COPY {table} ({cols}) FROM STDIN") as copy:
        for row in df.itertuples(index=False, name=None):
            copy.write_row([None if pd.isna(v) else v for v in row])
    return len(df)


def query(sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine().connect() as c:
        return pd.read_sql_query(sql, c, params=params)


def fetch(conn: psycopg.Connection, sql: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql)
        return pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
