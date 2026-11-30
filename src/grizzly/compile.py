"""Turn a question into one DuckDB statement.

Metric expressions are copied from the catalog. Joins follow catalog
relationships, and only tables the question or a row policy needs are
included. Relative time stays as calendar expressions, so a resolved
bound does not leak into the text. The statement is not executed.
"""

from __future__ import annotations

import re
from collections import deque

from grizzly.catalog import Catalog, Dimension
from grizzly.errors import QueryValidationError
from grizzly.query import LIST_OPERATORS, Filter, QueryObject, TimeRange, validate_query

_COMPARE = {
    "eq": "=",
    "neq": "<>",
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
}

# Inclusive of today. The day count is one less than the name so the span
# ends at the close of the current day.
_RELATIVE = {
    "today": (
        "{expr} >= current_date",
        "{expr} < current_date + INTERVAL 1 DAY",
    ),
    "yesterday": (
        "{expr} >= current_date - INTERVAL 1 DAY",
        "{expr} < current_date",
    ),
    "last_7_days": (
        "{expr} >= current_date - INTERVAL 6 DAY",
        "{expr} < current_date + INTERVAL 1 DAY",
    ),
    "last_30_days": (
        "{expr} >= current_date - INTERVAL 29 DAY",
        "{expr} < current_date + INTERVAL 1 DAY",
    ),
    "last_90_days": (
        "{expr} >= current_date - INTERVAL 89 DAY",
        "{expr} < current_date + INTERVAL 1 DAY",
    ),
    "current_month": (
        "{expr} >= date_trunc('month', current_date)",
        "{expr} < date_trunc('month', current_date) + INTERVAL 1 MONTH",
    ),
    "current_year": (
        "{expr} >= date_trunc('year', current_date)",
        "{expr} < date_trunc('year', current_date) + INTERVAL 1 YEAR",
    ),
    "previous_month": (
        "{expr} >= date_trunc('month', current_date) - INTERVAL 1 MONTH",
        "{expr} < date_trunc('month', current_date)",
    ),
    "previous_year": (
        "{expr} >= date_trunc('year', current_date) - INTERVAL 1 YEAR",
        "{expr} < date_trunc('year', current_date)",
    ),
}


def compile_query(query: QueryObject, catalog: Catalog) -> str:
    """Compile one validated question into a single DuckDB statement."""
    validate_query(query, catalog)
    table_names = {table.name for table in catalog.tables}
    expressions = {name: catalog.metric(name).expression for name in query.metrics}
    required = _required_tables(query, catalog, table_names, expressions)
    if not required:
        raise QueryValidationError("The question does not reference a catalog table.")

    combined = "\n".join(expressions[name] for name in query.metrics)
    base = min(required, key=lambda name: (-_mention_count(combined, name), name))
    joins = _joins(catalog, base, required)

    selected: list[str] = []
    for name in query.dimensions:
        dimension = catalog.dimension(name)
        selected.append(f"  {_dimension_sql(query, dimension)} AS {name}")
    for name in query.metrics:
        selected.append(f"  {expressions[name]} AS {name}")

    lines = [f"SELECT\n{',\n'.join(selected)}", f"FROM {base}"]
    for table, on_clause in joins:
        lines.append(f"JOIN {table} ON {on_clause}")

    predicates = _predicates(query, catalog)
    if predicates:
        lines.append("WHERE " + predicates[0])
        lines.extend(f"  AND {item}" for item in predicates[1:])
    if query.dimensions:
        positions = ", ".join(str(index) for index in range(1, len(query.dimensions) + 1))
        lines.append(f"GROUP BY {positions}")
    if query.order_by:
        ordering = ", ".join(
            f"{item.field} {'DESC' if item.descending else 'ASC'}" for item in query.order_by
        )
        lines.append(f"ORDER BY {ordering}")
    if query.limit is not None:
        lines.append(f"LIMIT {query.limit}")
    return "\n".join(lines)


def _required_tables(
    query: QueryObject,
    catalog: Catalog,
    table_names: set[str],
    expressions: dict[str, str],
) -> set[str]:
    """Tables a correct statement has to touch.

    A row policy is included even when the question never names its table,
    because the predicate is always applied.
    """
    required: set[str] = set()
    for name in query.dimensions:
        required.add(catalog.dimension(name).table)
    for item in query.filters:
        required.add(catalog.dimension(item.dimension).table)
    if query.time_range is not None:
        required.add(catalog.dimension(query.time_range.dimension).table)
    for expression in expressions.values():
        required.update(_tables_in(expression, table_names))
    for policy in catalog.policies:
        required.update(_tables_in(policy.predicate, table_names))
    return required


def _tables_in(text: str, table_names: set[str]) -> set[str]:
    return {name for name in table_names if _mention_count(text, name)}


def _mention_count(text: str, table: str) -> int:
    return len(re.findall(rf"(?<![A-Za-z0-9_]){re.escape(table)}\.", text))


def _graph(catalog: Catalog) -> dict[str, list[tuple[str, str]]]:
    graph: dict[str, list[tuple[str, str]]] = {table.name: [] for table in catalog.tables}
    for join in catalog.joins:
        graph[join.left].append((join.right, join.sql))
        graph[join.right].append((join.left, join.sql))
    for neighbors in graph.values():
        neighbors.sort()
    return graph


def _joins(catalog: Catalog, base: str, required: set[str]) -> list[tuple[str, str]]:
    """Shortest stable path from the base table to every required table.

    Neighbors are sorted, so two equal-length paths always pick the same one.
    Tables that sit on a path are joined even when the question does not
    group by them.
    """
    graph = _graph(catalog)
    needed: set[str] = set()
    for target in required:
        needed.update(_path(graph, base, target))

    included = {base}
    pending: deque[str] = deque([base])
    emitted: list[tuple[str, str]] = []
    while pending:
        node = pending.popleft()
        for neighbor, on_clause in graph.get(node, ()):
            if neighbor in included or neighbor not in needed:
                continue
            included.add(neighbor)
            emitted.append((neighbor, on_clause))
            pending.append(neighbor)
    return emitted


def _path(graph: dict[str, list[tuple[str, str]]], start: str, goal: str) -> list[str]:
    if start == goal:
        return [start]
    previous: dict[str, str | None] = {start: None}
    pending: deque[str] = deque([start])
    while pending:
        node = pending.popleft()
        for neighbor, _on_clause in graph.get(node, ()):
            if neighbor in previous:
                continue
            previous[neighbor] = node
            if neighbor == goal:
                chain = [goal]
                while chain[-1] != start:
                    parent = previous[chain[-1]]
                    if parent is None:
                        break
                    chain.append(parent)
                chain.reverse()
                return chain
            pending.append(neighbor)
    raise QueryValidationError(f"No join path from '{start}' to '{goal}'.")


def _dimension_sql(query: QueryObject, dimension: Dimension) -> str:
    if query.time_dimension == dimension.name:
        return f"date_trunc('{query.time_grain}', {dimension.expression})"
    return dimension.expression


def _predicates(query: QueryObject, catalog: Catalog) -> list[str]:
    clauses: list[str] = []
    if query.time_range is not None:
        expression = catalog.dimension(query.time_range.dimension).expression
        clauses.extend(_time_sql(query.time_range, expression))
    for item in query.filters:
        expression = catalog.dimension(item.dimension).expression
        clauses.append(_filter_sql(item, expression))
    for policy in catalog.policies:
        clauses.append(policy.predicate)
    return clauses


def _time_sql(time_range: TimeRange, expression: str) -> list[str]:
    if time_range.mode == "relative":
        template = _RELATIVE.get(time_range.expression or "")
        if template is None:
            raise QueryValidationError(f"Unknown relative range '{time_range.expression}'.")
        return [part.format(expr=expression) for part in template]
    if time_range.start is None or time_range.end is None:
        raise QueryValidationError("An absolute time range needs start and end")
    start = _time_literal(time_range.start)
    end = _time_literal(time_range.end)
    return [f"{expression} >= {start}", f"{expression} < {end}"]


def _time_literal(bound: str) -> str:
    if len(bound) == 10:
        return f"DATE '{bound}'"
    return f"TIMESTAMP '{bound.replace('T', ' ')}'"


def _filter_sql(item: Filter, expression: str) -> str:
    if item.operator in LIST_OPERATORS:
        values = ", ".join(_literal(value) for value in item.value)
        keyword = "IN" if item.operator == "in" else "NOT IN"
        return f"{expression} {keyword} ({values})"
    if item.operator == "like":
        return f"{expression} LIKE {_literal(item.value)}"
    symbol = _COMPARE[item.operator]
    return f"{expression} {symbol} {_literal(item.value)}"


def _literal(value: object) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise QueryValidationError(f"Cannot compile a {type(value).__name__} filter value.")
