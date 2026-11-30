"""Versioned question against a semantic catalog."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from grizzly.catalog import Catalog
from grizzly.errors import CatalogError, GrainError, QueryValidationError

QUERY_VERSION = 1
MAX_ROW_LIMIT = 10_000
OPERATORS = frozenset(
    {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "like"}
)
LIST_OPERATORS = frozenset({"in", "not_in"})
RELATIVE_RANGES = frozenset(
    {
        "today",
        "yesterday",
        "last_7_days",
        "last_30_days",
        "last_90_days",
        "current_month",
        "current_year",
        "previous_month",
        "previous_year",
    }
)

_QUERY_FIELDS = frozenset(
    {
        "version",
        "metrics",
        "dimensions",
        "filters",
        "time_range",
        "time_dimension",
        "time_grain",
        "order_by",
        "limit",
        "extras",
        "force",
        "force_nonce",
    }
)
_FILTER_FIELDS = frozenset({"dimension", "operator", "value"})
_RANGE_FIELDS = frozenset({"dimension", "mode", "expression", "start", "end"})
_ORDER_FIELDS = frozenset({"field", "descending"})


@dataclass(frozen=True)
class Filter:
    dimension: str
    operator: str
    value: Any

    def __post_init__(self) -> None:
        if not isinstance(self.dimension, str) or not self.dimension.strip():
            raise QueryValidationError("Filter dimension must be a non-empty string")
        if self.operator not in OPERATORS:
            raise QueryValidationError(
                f"Unknown filter operator '{self.operator}'. "
                f"Use {', '.join(sorted(OPERATORS))}."
            )
        object.__setattr__(self, "dimension", self.dimension.strip())
        object.__setattr__(self, "value", _check_filter_value(self.operator, self.value))


@dataclass(frozen=True)
class TimeRange:
    dimension: str
    mode: str
    expression: str | None = None
    start: str | None = None
    end: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.dimension, str) or not self.dimension.strip():
            raise QueryValidationError("Time range dimension must be a non-empty string")
        object.__setattr__(self, "dimension", self.dimension.strip())
        if self.mode not in {"relative", "absolute"}:
            raise QueryValidationError("Time range mode must be 'relative' or 'absolute'")
        start = _bound(self.start, "time range start")
        end = _bound(self.end, "time range end")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)
        if self.mode == "relative":
            if self.expression not in RELATIVE_RANGES:
                raise QueryValidationError(
                    f"Unknown relative range '{self.expression}'. "
                    f"Use {', '.join(sorted(RELATIVE_RANGES))}."
                )
            return
        if self.expression is not None:
            raise QueryValidationError("An absolute time range has start and end, not an expression")
        if start is None or end is None:
            raise QueryValidationError("An absolute time range needs start and end")


@dataclass(frozen=True)
class OrderBy:
    field: str
    descending: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.field, str) or not self.field.strip():
            raise QueryValidationError("order_by field must be a non-empty string")
        if type(self.descending) is not bool:
            raise QueryValidationError("order_by descending must be a boolean")
        object.__setattr__(self, "field", self.field.strip())


@dataclass(frozen=True)
class QueryObject:
    """A question built from catalog names.

    ``version`` is required. Field names from a future version are not accepted
    silently, and this object has no switch that disables row policies.
    """

    version: int
    metrics: tuple[str, ...]
    dimensions: tuple[str, ...] = ()
    filters: tuple[Filter, ...] = ()
    time_range: TimeRange | None = None
    time_dimension: str | None = None
    time_grain: str | None = None
    order_by: tuple[OrderBy, ...] = ()
    limit: int | None = None
    extras: tuple[tuple[str, str], ...] = ()
    force: bool = False
    force_nonce: str | None = None

    def __post_init__(self) -> None:
        if type(self.version) is not int or self.version != QUERY_VERSION:
            raise QueryValidationError(
                f"Query object version must be {QUERY_VERSION}. "
                "Reset the question and save it again."
            )
        metrics = _name_tuple(self.metrics, "metrics")
        dimensions = _name_tuple(self.dimensions, "dimensions")
        if not metrics:
            raise QueryValidationError("A query needs at least one metric")
        _reject_duplicates(metrics, "metric")
        _reject_duplicates(dimensions, "dimension")
        filters = _as_tuple(self.filters, Filter, "filters")
        if self.time_range is not None and not isinstance(self.time_range, TimeRange):
            raise QueryValidationError("time_range must be a TimeRange")
        order_by = _as_tuple(self.order_by, OrderBy, "order_by")
        extras = _extras(self.extras)
        limit = _limit(self.limit)
        if type(self.force) is not bool:
            raise QueryValidationError("force must be a boolean")
        nonce = self.force_nonce
        if nonce is not None:
            if not isinstance(nonce, str) or not nonce.strip():
                raise QueryValidationError("force_nonce must be a non-empty string")
            nonce = nonce.strip()
        if nonce is not None and not self.force:
            raise QueryValidationError("force_nonce is only set on a forced refresh")
        time_dimension = self.time_dimension
        time_grain = self.time_grain
        if (time_dimension is None) != (time_grain is None):
            raise QueryValidationError("time_dimension and time_grain are set together")
        if time_dimension is not None:
            if not isinstance(time_dimension, str) or not time_dimension.strip():
                raise QueryValidationError("time_dimension must be a non-empty string")
            if not isinstance(time_grain, str) or not time_grain.strip():
                raise QueryValidationError("time_grain must be a non-empty string")
            time_dimension = time_dimension.strip()
            time_grain = time_grain.strip()
            if time_dimension not in dimensions:
                raise QueryValidationError(
                    f"time_dimension '{time_dimension}' must also appear in dimensions"
                )
        object.__setattr__(self, "metrics", metrics)
        object.__setattr__(self, "dimensions", dimensions)
        object.__setattr__(self, "filters", filters)
        object.__setattr__(self, "order_by", order_by)
        object.__setattr__(self, "extras", extras)
        object.__setattr__(self, "limit", limit)
        object.__setattr__(self, "force_nonce", nonce)
        object.__setattr__(self, "time_dimension", time_dimension)
        object.__setattr__(self, "time_grain", time_grain)


def query_from_dict(data: Mapping[str, Any]) -> QueryObject:
    """Build a question from a JSON-shaped payload. Unknown fields are refused."""
    if not isinstance(data, Mapping):
        raise QueryValidationError("Query payload must be a mapping")
    unknown = sorted(set(data) - _QUERY_FIELDS)
    if unknown:
        raise QueryValidationError(f"Unknown query fields: {', '.join(unknown)}")
    if "version" not in data:
        raise QueryValidationError("Query object version is required")
    filters = tuple(_filter_from_dict(item) for item in _list_field(data, "filters"))
    order_by = tuple(_order_from_dict(item) for item in _list_field(data, "order_by"))
    time_range = data.get("time_range")
    parsed_range = None if time_range is None else _range_from_dict(time_range)
    extras = _extras_from_list(data.get("extras", []))
    return QueryObject(
        version=data["version"],
        metrics=tuple(_list_field(data, "metrics")),
        dimensions=tuple(_list_field(data, "dimensions")),
        filters=filters,
        time_range=parsed_range,
        time_dimension=data.get("time_dimension"),
        time_grain=data.get("time_grain"),
        order_by=order_by,
        limit=data.get("limit"),
        extras=extras,
        force=data.get("force", False),
        force_nonce=data.get("force_nonce"),
    )


def validate_query(query: QueryObject, catalog: Catalog) -> None:
    """Refuse a question the catalog cannot answer.

    Group-by, filters, and the time-range dimension must sit inside every
    selected metric's grain. A synonym is not a legal metric name here.
    """
    if not isinstance(query, QueryObject):
        raise QueryValidationError("Expected a QueryObject")
    selected: list[Any] = []
    for name in query.metrics:
        try:
            metric = catalog.metric(name)
        except CatalogError as exc:
            canonical = catalog.metric_synonym(name)
            if canonical is not None:
                raise QueryValidationError(
                    f"Use the canonical metric name '{canonical}' "
                    f"instead of the synonym '{name}'"
                ) from exc
            raise QueryValidationError(str(exc)) from exc
        selected.append(metric)

    for name in query.dimensions:
        _require_dimension(catalog, name, selected)
    for item in query.filters:
        _require_dimension(catalog, item.dimension, selected)
    if query.time_range is not None:
        dimension = _require_dimension(catalog, query.time_range.dimension, selected)
        if not dimension.temporal:
            raise QueryValidationError(
                f"Time range dimension '{dimension.name}' is not a time dimension"
            )
    if query.time_dimension is not None:
        dimension = catalog.dimension(query.time_dimension)
        if query.time_grain not in dimension.time_grains:
            legal = ", ".join(dimension.time_grains) or "none"
            raise QueryValidationError(
                f"Dimension '{dimension.name}' does not offer time grain "
                f"'{query.time_grain}'. Legal grains: {legal}."
            )
    selected_names = set(query.metrics) | set(query.dimensions)
    for item in query.order_by:
        if item.field not in selected_names:
            raise QueryValidationError(
                f"order_by field '{item.field}' must be a selected metric or dimension"
            )


def _require_dimension(catalog: Catalog, name: str, metrics: list[Any]) -> Any:
    try:
        dimension = catalog.dimension(name)
    except CatalogError as exc:
        raise QueryValidationError(str(exc)) from exc
    for metric in metrics:
        if name not in metric.grain:
            legal = ", ".join(sorted(metric.grain)) or "none"
            raise GrainError(
                f"Dimension '{name}' is outside the grain of metric '{metric.name}'. "
                f"Legal dimensions: {legal}."
            )
    return dimension


def _filter_from_dict(value: Any) -> Filter:
    item = _mapping(value, "filter")
    unknown = sorted(set(item) - _FILTER_FIELDS)
    if unknown:
        raise QueryValidationError(f"Unknown filter fields: {', '.join(unknown)}")
    return Filter(
        dimension=item.get("dimension"),
        operator=item.get("operator"),
        value=item.get("value"),
    )


def _range_from_dict(value: Any) -> TimeRange:
    item = _mapping(value, "time_range")
    unknown = sorted(set(item) - _RANGE_FIELDS)
    if unknown:
        raise QueryValidationError(f"Unknown time_range fields: {', '.join(unknown)}")
    return TimeRange(
        dimension=item.get("dimension"),
        mode=item.get("mode"),
        expression=item.get("expression"),
        start=item.get("start"),
        end=item.get("end"),
    )


def _order_from_dict(value: Any) -> OrderBy:
    item = _mapping(value, "order_by entry")
    unknown = sorted(set(item) - _ORDER_FIELDS)
    if unknown:
        raise QueryValidationError(f"Unknown order_by fields: {', '.join(unknown)}")
    if "field" not in item:
        raise QueryValidationError("order_by field is required")
    return OrderBy(field=item["field"], descending=item.get("descending", True))


def _extras_from_list(value: Any) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise QueryValidationError("extras must be a list of [key, value] pairs")
    pairs: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise QueryValidationError("each extra must be a [key, value] pair")
        key, raw = item
        if not isinstance(key, str) or not isinstance(raw, str):
            raise QueryValidationError("extra keys and values must be strings")
        pairs.append((key, raw))
    return tuple(pairs)


def _list_field(data: Mapping[str, Any], field: str) -> list[Any]:
    value = data.get(field, [])
    if value is None:
        return []
    if not isinstance(value, list):
        raise QueryValidationError(f"{field} must be a list")
    return value


def _mapping(value: Any, kind: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise QueryValidationError(f"{kind} must be a mapping")
    return value


def _name_tuple(value: Any, field: str) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, tuple | list):
        raise QueryValidationError(f"{field} must be a list of names")
    names: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise QueryValidationError(f"{field} must contain non-empty strings")
        names.append(item.strip())
    return tuple(names)


def _reject_duplicates(names: tuple[str, ...], kind: str) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise QueryValidationError(f"Duplicate {kind} '{name}'")
        seen.add(name)


def _as_tuple(value: Any, kind: type, field: str) -> tuple[Any, ...]:
    if isinstance(value, kind) or not isinstance(value, tuple | list):
        raise QueryValidationError(f"{field} must be a list")
    for item in value:
        if not isinstance(item, kind):
            raise QueryValidationError(f"{field} contains an invalid entry")
    return tuple(value)


def _extras(value: Any) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if not isinstance(value, tuple | list):
        raise QueryValidationError("extras must be a list of pairs")
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, tuple | list) or len(item) != 2:
            raise QueryValidationError("each extra must be a (key, value) pair")
        key, raw = item
        if not isinstance(key, str) or not key.strip():
            raise QueryValidationError("extra keys must be non-empty strings")
        if not isinstance(raw, str):
            raise QueryValidationError("extra values must be strings")
        key = key.strip()
        if key in seen:
            raise QueryValidationError(f"Duplicate extra '{key}'")
        seen.add(key)
        pairs.append((key, raw))
    return tuple(pairs)


def _limit(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value < 1 or value > MAX_ROW_LIMIT:
        raise QueryValidationError(f"limit must be an integer from 1 to {MAX_ROW_LIMIT}")
    return value


def _check_filter_value(operator: str, value: Any) -> Any:
    if operator in LIST_OPERATORS:
        if not isinstance(value, list | tuple) or not value:
            raise QueryValidationError(f"Filter operator '{operator}' needs a non-empty list")
        return tuple(_scalar(item, operator) for item in value)
    if operator == "like":
        if not isinstance(value, str):
            raise QueryValidationError("Filter operator 'like' needs a string")
        return value
    return _scalar(value, operator)


def _scalar(value: Any, operator: str) -> Any:
    if isinstance(value, bool) or isinstance(value, str | int | float):
        if isinstance(value, float) and value != value:
            raise QueryValidationError("Filter values must be finite numbers")
        if isinstance(value, str) and not value.strip():
            raise QueryValidationError("Filter strings must be non-empty")
        return value
    raise QueryValidationError(
        f"Filter operator '{operator}' does not accept {type(value).__name__} values"
    )


def _bound(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise QueryValidationError(f"{field} must be an ISO-8601 string")
    text = value.strip()
    parsed_from = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        parsed = datetime.fromisoformat(parsed_from)
    except ValueError as exc:
        raise QueryValidationError(f"{field} must be an ISO-8601 string") from exc
    if len(text) == 10:
        return parsed.date().isoformat()
    return parsed.isoformat()
