"""Ways to ask a question without a database connection being handed back."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from grizzly.cache import ResultCache
from grizzly.catalog import Catalog
from grizzly.compile import compile_query
from grizzly.execute import QueryResult
from grizzly.query import QueryObject, query_from_dict


def list_metrics(catalog: Catalog) -> tuple[dict[str, Any], ...]:
    """Names, descriptions, formats, and the dimensions each metric allows."""
    return tuple(
        {
            "name": metric.name,
            "description": metric.description,
            "format": metric.format,
            "grain": tuple(sorted(metric.grain)),
            "synonyms": metric.synonyms,
        }
        for metric in catalog.metrics
    )


def list_dimensions(catalog: Catalog) -> tuple[dict[str, Any], ...]:
    """Names and time grains for the dimensions in the catalog."""
    return tuple(
        {
            "name": dimension.name,
            "description": dimension.description,
            "table": dimension.table,
            "time_grains": dimension.time_grains,
        }
        for dimension in catalog.dimensions
    )


def ask(
    catalog: Catalog,
    connection: Any,
    question: QueryObject | Mapping[str, Any],
    cache: ResultCache,
) -> QueryResult:
    """Run a question and return the cached result when the key matches.

    A mapping is read with the same rules as any saved question. A SQL string
    is not a field on that mapping. The connection is an argument, not a
    return value.
    """
    query = question if isinstance(question, QueryObject) else query_from_dict(question)
    return cache.run(query, catalog, connection)


def explain(catalog: Catalog, question: QueryObject | Mapping[str, Any]) -> str:
    """Describe a question and show the SQL. This does not run it."""
    query = question if isinstance(question, QueryObject) else query_from_dict(question)
    sql = compile_query(query, catalog)
    lines = [f"metrics: {', '.join(query.metrics)}"]
    if query.dimensions:
        lines.append(f"grouped by: {', '.join(query.dimensions)}")
    if query.time_range is not None:
        when = query.time_range.expression or f"{query.time_range.start} to {query.time_range.end}"
        lines.append(f"time: {when}")
    if catalog.policies:
        lines.append("policies: " + ", ".join(policy.name for policy in catalog.policies))
    lines.append("")
    lines.append(sql)
    return "\n".join(lines)
