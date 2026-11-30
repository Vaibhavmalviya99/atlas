"""Hash of a question.

``last_30_days`` is part of the hash. The resolved start and end are not.
A fixed start and end are part of the hash. ``force`` and ``force_nonce``
are not. Extra parameters are sorted first.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from grizzly.catalog import Catalog
from grizzly.query import LIST_OPERATORS, QueryObject, TimeRange, validate_query


def cache_key(query: QueryObject, catalog: Catalog) -> str:
    """Return a stable hash of the question and the catalog definitions it uses."""
    validate_query(query, catalog)
    payload = {
        "catalog": catalog.fingerprint(),
        "version": query.version,
        "metrics": sorted(query.metrics),
        "dimensions": sorted(query.dimensions),
        "filters": [_filter_identity(item) for item in _sorted_filters(query)],
        "time_range": _time_identity(query.time_range),
        "time_dimension": query.time_dimension,
        "time_grain": query.time_grain,
        "order_by": [
            {"field": item.field, "descending": item.descending} for item in query.order_by
        ],
        "limit": query.limit,
        "extras": sorted(query.extras),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _sorted_filters(query: QueryObject) -> list[Any]:
    return sorted(
        query.filters,
        key=lambda item: (
            item.dimension,
            item.operator,
            json.dumps(_canonical(item.value), sort_keys=True),
        ),
    )


def _filter_identity(item: Any) -> dict[str, Any]:
    value = _canonical(item.value)
    if item.operator in LIST_OPERATORS:
        value = sorted(value, key=lambda entry: (type(entry).__name__, json.dumps(entry)))
    return {"dimension": item.dimension, "operator": item.operator, "value": value}


def _time_identity(time_range: TimeRange | None) -> dict[str, Any] | None:
    if time_range is None:
        return None
    identity: dict[str, Any] = {
        "dimension": time_range.dimension,
        "mode": time_range.mode,
    }
    if time_range.mode == "relative":
        identity["expression"] = time_range.expression
        return identity
    identity["start"] = time_range.start
    identity["end"] = time_range.end
    return identity


def _canonical(value: Any) -> Any:
    if isinstance(value, bool) or isinstance(value, str) or value is None:
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, float):
        return value
    if isinstance(value, tuple | list):
        return [_canonical(item) for item in value]
    return value
