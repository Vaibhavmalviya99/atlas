"""Run a compiled question on DuckDB."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from grizzly.catalog import Catalog, load_catalog
from grizzly.compile import compile_query
from grizzly.errors import QueryValidationError
from grizzly.query import QueryObject

# A cast written as ::TYPE is not a parameter. Parameters look like :tenant_id.
_PARAM = re.compile(r"(?<!:):([A-Za-z_][A-Za-z0-9_]*)")


@dataclass(frozen=True)
class QueryResult:
    sql: str
    catalog_version: int
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    row_count: int
    runtime_ms: float
    cached: bool = False


def connect(path: str = ":memory:") -> duckdb.DuckDBPyConnection:
    """Open a DuckDB database. The default is in memory."""
    return duckdb.connect(path)


def load_script(connection: Any, script: str) -> None:
    """Run a SQL script. Statements are separated by semicolons."""
    for statement in script.split(";"):
        if statement.strip():
            connection.execute(statement)


def open_shop(
    catalog_path: str | Path = "examples/shop.yaml",
    sql_path: str | Path = "examples/shop.sql",
) -> tuple[Catalog, duckdb.DuckDBPyConnection]:
    """Load the shop catalog and its rows into a memory database."""
    catalog = load_catalog(catalog_path)
    connection = connect()
    load_script(connection, Path(sql_path).read_text(encoding="utf-8"))
    return catalog, connection


def execute_query(query: QueryObject, catalog: Catalog, connection: Any) -> QueryResult:
    """Compile the question, bind parameters from extras, and run it.

    ``result.sql`` is the compiled statement, still written with ``:name``
    parameters. The values come from the question's extras.
    """
    sql = compile_query(query, catalog)
    runnable, params = _bind(sql, query.extras)
    started = time.perf_counter()
    cursor = connection.execute(runnable, params) if params else connection.execute(runnable)
    description = cursor.description or ()
    rows = tuple(tuple(row) for row in cursor.fetchall())
    elapsed_ms = (time.perf_counter() - started) * 1000
    columns = tuple(column[0] for column in description)
    return QueryResult(
        sql=sql,
        catalog_version=catalog.version,
        columns=columns,
        rows=rows,
        row_count=len(rows),
        runtime_ms=elapsed_ms,
    )


def _bind(sql: str, extras: tuple[tuple[str, str], ...]) -> tuple[str, dict[str, str]]:
    provided = dict(extras)
    names: list[str] = []
    seen: set[str] = set()
    for match in _PARAM.finditer(sql):
        name = match.group(1)
        if name not in seen:
            seen.add(name)
            names.append(name)
    missing = [name for name in names if name not in provided]
    if missing:
        joined = ", ".join(missing)
        raise QueryValidationError(f"Missing value for {joined}.")
    runnable = _PARAM.sub(lambda match: f"${match.group(1)}", sql)
    return runnable, {name: provided[name] for name in names}
