"""'Ask your data': Claude writes SQL, we validate it hard, run it read-only, scoped to one client.

Safety layers:
1. The model only sees a virtual table `metrics(date, source, metric, value)`.
2. sqlglot parses the SQL: exactly one SELECT, no DML/DDL, only the `metrics`
   table (or its own CTEs), no dangerous functions.
3. We inject `metrics` as a CTE filtered by client_id — the model cannot reach
   other clients' rows or any other table.
4. Postgres: read-only transaction + 5s statement timeout. Results capped at 500 rows.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal

import sqlglot
from sqlglot import exp
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db as dbmod
from app.db import is_postgres
from app.models import AskLog, Client, DailyMetric
from app.services import llm

BLOCKED_FUNC_PREFIXES = ("pg_", "lo_", "dblink", "current_setting", "set_config", "load_extension",
                         "readfile", "writefile", "fts3_tokenizer", "query_to_xml", "txid_")
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "Command", "Merge", "Pragma",
    "Transaction", "Commit", "Rollback", "Set", "Use", "Copy", "Grant", "Attach", "Detach", "Into") if hasattr(exp, n))


class AskError(Exception):
    pass


def validate_sql(sql: str, dialect: str) -> str:
    sql = sql.strip().rstrip(";").strip()
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
    except sqlglot.errors.ParseError as exc:
        raise AskError(f"SQL did not parse: {exc}") from exc
    if len(statements) != 1:
        raise AskError("Only a single statement is allowed")
    root = statements[0]
    if not isinstance(root, (exp.Select, exp.Union, exp.Except, exp.Intersect)):
        raise AskError("Only SELECT queries are allowed")
    if any(root.find_all(*FORBIDDEN_NODES)) if FORBIDDEN_NODES else False:
        raise AskError("Query contains a forbidden operation")
    cte_names = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
    if "metrics" in cte_names:
        raise AskError("A CTE may not be named 'metrics'")
    for t in root.find_all(exp.Table):
        name = t.name.lower()
        if t.args.get("db") or t.args.get("catalog"):
            raise AskError("Schema-qualified tables are not allowed")
        if name not in cte_names and name != "metrics":
            raise AskError(f"Table '{t.name}' is not allowed — only 'metrics'")
    for f in root.find_all(exp.Func):
        fname = (f.name if isinstance(f, exp.Anonymous) else f.sql_name()).lower()
        if fname.startswith(BLOCKED_FUNC_PREFIXES):
            raise AskError(f"Function '{fname}' is not allowed")
    return sql


def _jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def run_sql(client_id: int, sql: str, limit: int = 500) -> tuple[list[str], list[list]]:
    wrapped = (
        "WITH metrics AS (SELECT date, source, metric, value FROM daily_metrics WHERE client_id = :cid) "
        f"SELECT * FROM ({sql}) AS q LIMIT {int(limit)}"
    )
    with dbmod.engine.connect() as conn:
        trans = conn.begin()
        try:
            if is_postgres():
                conn.execute(text("SET TRANSACTION READ ONLY"))
                conn.execute(text("SET LOCAL statement_timeout = 5000"))
            res = conn.execute(text(wrapped), {"cid": client_id})
            cols = list(res.keys())
            rows = [[_jsonable(v) for v in r] for r in res.fetchall()]
        finally:
            trans.rollback()  # nothing to keep — always roll back
    return cols, rows


def _schema_prompt(db: Session, client: Client) -> str:
    pairs = db.execute(
        select(DailyMetric.source, DailyMetric.metric).where(DailyMetric.client_id == client.id).distinct()
    ).all()
    by_src: dict[str, list[str]] = {}
    for s, m in pairs:
        by_src.setdefault(s, []).append(m)
    catalogue = "\n".join(f"  source='{s}': {', '.join(sorted(ms))}" for s, ms in sorted(by_src.items()))
    dialect = "PostgreSQL" if is_postgres() else "SQLite"
    date_hint = ("Use date_trunc('week', date), CURRENT_DATE - INTERVAL '7 days', EXTRACT(...)." if is_postgres()
                 else "Use date(date, '-7 days'), strftime('%Y-%m', date), date('now'). Dates are 'YYYY-MM-DD' text.")
    return f"""You translate business questions into ONE read-only {dialect} SELECT query.
Table: metrics(date DATE, source TEXT, metric TEXT, value NUMERIC) — one row per day per source per metric.
Available source/metric pairs:
{catalogue or '  (no data yet)'}
Notes: revenue/orders/refunds come from 'stripe' or 'shopify'; ad_spend/clicks/impressions/ad_purchases/ad_purchase_value
from 'meta_ads' and 'google_ads'; sessions/users/conversions from 'ga4'. Money is in {client.currency}.
ROAS = SUM(revenue) / SUM(ad_spend); never average daily ratios. Today is {date.today().isoformat()}.
{date_hint}
Return ONLY the SQL inside a ```sql code block. Keep result sets small (aggregate, ORDER BY, LIMIT 100)."""


def _extract_sql(text_: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.+?)```", text_, re.S | re.I)
    return (m.group(1) if m else text_).strip()


def ask(db: Session, client: Client, question: str, user_id: int | None = None) -> dict:
    if not llm.ai_enabled():
        raise AskError("AI is not configured. Set ANTHROPIC_API_KEY to enable 'Ask your data'.")
    log = AskLog(client_id=client.id, user_id=user_id, question=question)
    db.add(log)
    dialect = "postgres" if is_postgres() else "sqlite"
    system = _schema_prompt(db, client)
    prompt = f"Question: {question}"
    last_error = None
    try:
        for _ in range(2):  # one self-correction round on validation/execution error
            raw = llm.complete(system, prompt + (f"\n\nYour previous SQL failed: {last_error}. Fix it." if last_error else ""),
                               max_tokens=3000)
            if not raw:
                raise AskError("The AI did not return an answer. Try again.")
            sql = _extract_sql(raw)
            try:
                sql = validate_sql(sql, dialect)
                cols, rows = run_sql(client.id, sql)
                break
            except AskError as exc:
                last_error = str(exc)
            except Exception as exc:  # DB execution error
                last_error = str(exc).splitlines()[0][:300]
        else:
            raise AskError(f"Could not build a valid query: {last_error}")

        log.sql = sql
        answer = llm.complete(
            "You answer a business owner's question using ONLY the query result given. "
            "Be concise (1-3 sentences). Quote numbers exactly as they appear in the result (you may round to 2 decimals). "
            "If the result is empty, say there is no data for that question.",
            f"Question: {question}\nColumns: {cols}\nRows (first 50): {json.dumps(rows[:50])}",
            max_tokens=1500,
        ) or ""
        log.answer = answer
        return {"question": question, "sql": sql, "columns": cols, "rows": rows, "answer": answer}
    except AskError as exc:
        log.error = str(exc)
        raise
    finally:
        db.commit()
