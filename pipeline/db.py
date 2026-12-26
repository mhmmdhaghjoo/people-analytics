"""Database connection. Settings come from environment variables or a local .env file (never committed)."""
from __future__ import annotations

import getpass
import os
import re
from pathlib import Path

import pandas as pd
import pymssql
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
MAX_ROWS = 1000  # SQL Server accepts at most 1,000 rows in one VALUES list
load_dotenv(ROOT / ".env")


def settings() -> dict:
    password = os.getenv("MSSQL_PASSWORD") or getpass.getpass("SQL Server password: ")
    return {
        "host": os.getenv("MSSQL_HOST", "localhost"),
        "port": int(os.getenv("MSSQL_PORT", "1433")),
        "database": os.getenv("MSSQL_DATABASE", "people_analytics"),
        "user": os.getenv("MSSQL_USER", "people_analytics"),
        "password": password,
    }


def connect() -> pymssql.Connection:
    s = settings()
    return pymssql.connect(server=s["host"], port=s["port"], user=s["user"], password=s["password"],
                           database=s["database"], autocommit=True)


def engine():
    s = settings()
    url = URL.create("mssql+pymssql", username=s["user"], password=s["password"], host=s["host"],
                     port=s["port"], database=s["database"])
    return create_engine(url)


def run_sql_file(conn: pymssql.Connection, path: Path) -> None:
    """Run a script batch by batch. GO is a separator for the client tools, not a T-SQL statement."""
    batches = re.split(r"^[ \t]*GO[ \t]*$", path.read_text(encoding="utf-8"), flags=re.MULTILINE | re.IGNORECASE)
    with conn.cursor() as cur:
        for batch in batches:
            if batch.strip():
                cur.execute(batch)


def copy_frame(conn: pymssql.Connection, table: str, df: pd.DataFrame) -> int:
    """Load a DataFrame with multi-row INSERTs. Column names must match the table."""
    cols = ", ".join(f"[{c}]" for c in df.columns)
    one_row = "(" + ", ".join(["%s"] * len(df.columns)) + ")"
    rows = [tuple(None if pd.isna(v) else v for v in row) for row in df.itertuples(index=False, name=None)]
    with conn.cursor() as cur:
        for start in range(0, len(rows), MAX_ROWS):
            part = rows[start:start + MAX_ROWS]
            cur.execute(f"INSERT INTO {table} ({cols}) VALUES " + ", ".join([one_row] * len(part)),
                        tuple(v for row in part for v in row))
    return len(df)


def query(sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine().connect() as c:
        return pd.read_sql_query(sql, c, params=params)


def fetch(conn: pymssql.Connection, sql: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(sql)
        return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
