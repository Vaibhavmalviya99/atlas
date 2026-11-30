"""Semantic catalog: metrics written down before anyone asks a question."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from grizzly.errors import CatalogError

FORMATS = frozenset({"number", "integer", "currency", "percent"})
RELATIONSHIPS = frozenset({"many_to_one", "one_to_many", "one_to_one"})
TIME_GRAINS = frozenset({"day", "week", "month", "quarter", "year"})

_ROOT_FIELDS = frozenset(
    {"name", "version", "tables", "dimensions", "metrics", "joins", "policies"}
)
_TABLE_FIELDS = frozenset({"name", "primary_key", "description"})
_DIMENSION_FIELDS = frozenset(
    {"name", "table", "expression", "description", "synonyms", "time_grains"}
)
_METRIC_FIELDS = frozenset(
    {"name", "expression", "description", "format", "synonyms", "grain"}
)
_JOIN_FIELDS = frozenset({"left", "right", "sql", "relationship"})
_POLICY_FIELDS = frozenset({"name", "predicate", "description"})


@dataclass(frozen=True)
class Table:
    name: str
    primary_key: str
    description: str = ""


@dataclass(frozen=True)
class Dimension:
    name: str
    table: str
    expression: str
    description: str = ""
    synonyms: tuple[str, ...] = ()
    time_grains: tuple[str, ...] = ()

    @property
    def temporal(self) -> bool:
        return bool(self.time_grains)


@dataclass(frozen=True)
class Metric:
    name: str
    expression: str
    description: str
    format: str
    synonyms: tuple[str, ...] = ()
    grain: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Join:
    left: str
    right: str
    sql: str
    relationship: str


@dataclass(frozen=True)
class RowPolicy:
    """A predicate the compiler must append. Questions cannot drop it."""

    name: str
    predicate: str
    description: str = ""


@dataclass(frozen=True)
class Catalog:
    name: str
    version: int
    tables: tuple[Table, ...]
    dimensions: tuple[Dimension, ...]
    metrics: tuple[Metric, ...]
    joins: tuple[Join, ...] = ()
    policies: tuple[RowPolicy, ...] = ()

    def __post_init__(self) -> None:
        by_dimension = {item.name: item for item in self.dimensions}
        by_metric = {item.name: item for item in self.metrics}
        synonyms: dict[str, str] = {}
        for metric in self.metrics:
            for synonym in metric.synonyms:
                synonyms[synonym] = metric.name
        object.__setattr__(self, "_dimensions", by_dimension)
        object.__setattr__(self, "_metrics", by_metric)
        object.__setattr__(self, "_synonyms", synonyms)

    def dimension(self, name: str) -> Dimension:
        """Return a dimension by its canonical name."""
        try:
            return self._dimensions[name]
        except KeyError as exc:
            raise CatalogError(f"Unknown dimension '{name}'") from exc

    def metric(self, name: str) -> Metric:
        """Return a metric by its canonical name."""
        try:
            return self._metrics[name]
        except KeyError as exc:
            raise CatalogError(f"Unknown metric '{name}'") from exc

    def metric_synonym(self, name: str) -> str | None:
        """Return the canonical metric name for a synonym, if one exists."""
        return self._synonyms.get(name)

    def resolve_metric(self, name: str) -> Metric:
        """Return a metric by canonical name or synonym.

        Query objects keep canonical names. Synonyms are for a later ask-tool,
        so a saved question does not change identity when wording changes.
        """
        if name in self._metrics:
            return self._metrics[name]
        canonical = self.metric_synonym(name)
        if canonical is None:
            raise CatalogError(f"Unknown metric '{name}'")
        return self._metrics[canonical]

    def fingerprint(self) -> str:
        """Hash the parts of the catalog that change a numeric result."""
        payload = {
            "name": self.name,
            "version": self.version,
            "metrics": [
                {
                    "name": metric.name,
                    "expression": metric.expression,
                    "grain": sorted(metric.grain),
                }
                for metric in sorted(self.metrics, key=lambda item: item.name)
            ],
            "dimensions": [
                {
                    "name": dimension.name,
                    "expression": dimension.expression,
                    "time_grains": sorted(dimension.time_grains),
                }
                for dimension in sorted(self.dimensions, key=lambda item: item.name)
            ],
            "joins": [
                {
                    "left": join.left,
                    "right": join.right,
                    "sql": join.sql,
                    "relationship": join.relationship,
                }
                for join in sorted(self.joins, key=lambda item: (item.left, item.right, item.sql))
            ],
            "policies": [
                {"name": policy.name, "predicate": policy.predicate}
                for policy in sorted(self.policies, key=lambda item: item.name)
            ],
        }
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> Catalog:
        if not isinstance(data, Mapping):
            raise CatalogError("Catalog root must be a mapping")
        _reject_unknown(data, _ROOT_FIELDS, "catalog")
        name = _require_str(data.get("name"), "catalog name")
        version = data.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or version < 1:
            raise CatalogError("Catalog version must be a positive integer")

        tables = tuple(
            _table(item) for item in _require_list(data.get("tables"), "tables")
        )
        dimensions = tuple(
            _dimension(item)
            for item in _require_list(data.get("dimensions"), "dimensions")
        )
        metrics = tuple(
            _metric(item) for item in _require_list(data.get("metrics"), "metrics")
        )
        joins = tuple(
            _join(item) for item in _optional_list(data.get("joins", []), "joins")
        )
        policies = tuple(
            _policy(item)
            for item in _optional_list(data.get("policies", []), "policies")
        )
        if not metrics:
            raise CatalogError("Catalog needs at least one metric")

        catalog = cls(
            name=name,
            version=version,
            tables=tables,
            dimensions=dimensions,
            metrics=metrics,
            joins=joins,
            policies=policies,
        )
        _validate_references(catalog)
        return catalog


def load_catalog(path: str | Path) -> Catalog:
    source = Path(path)
    try:
        loaded = yaml.safe_load(source.read_text(encoding="utf-8"))
    except OSError:
        raise
    except yaml.YAMLError as exc:
        raise CatalogError(f"Could not parse catalog YAML: {exc}") from exc
    if not isinstance(loaded, Mapping):
        raise CatalogError("Catalog root must be a mapping")
    return Catalog.from_mapping(loaded)


def _validate_references(catalog: Catalog) -> None:
    table_names = _unique_names((table.name for table in catalog.tables), "table")
    dimension_names = _unique_names(
        (dimension.name for dimension in catalog.dimensions), "dimension"
    )
    _unique_names((metric.name for metric in catalog.metrics), "metric")
    _unique_names((policy.name for policy in catalog.policies), "policy")

    claimed: dict[str, str] = {}
    for metric in catalog.metrics:
        _claim(claimed, metric.name, metric.name)
        for synonym in metric.synonyms:
            _claim(claimed, synonym, metric.name)
        unknown_grain = sorted(metric.grain - dimension_names)
        if unknown_grain:
            names = ", ".join(unknown_grain)
            raise CatalogError(
                f"Metric '{metric.name}' grain names unknown dimensions: {names}"
            )

    dimension_synonyms: dict[str, str] = {}
    for dimension in catalog.dimensions:
        if dimension.table not in table_names:
            raise CatalogError(
                f"Dimension '{dimension.name}' references unknown table '{dimension.table}'"
            )
        if dimension.name in claimed:
            raise CatalogError(
                f"Dimension '{dimension.name}' collides with metric '{claimed[dimension.name]}'"
            )
        for synonym in dimension.synonyms:
            if synonym in claimed or synonym in dimension_names:
                raise CatalogError(
                    f"Dimension synonym '{synonym}' collides with another catalog name"
                )
            owner = dimension_synonyms.get(synonym)
            if owner is not None:
                raise CatalogError(
                    f"Dimension synonym '{synonym}' is claimed by both "
                    f"'{owner}' and '{dimension.name}'"
                )
            dimension_synonyms[synonym] = dimension.name

    for join in catalog.joins:
        for side, table in (("left", join.left), ("right", join.right)):
            if table not in table_names:
                raise CatalogError(
                    f"Join {side} table '{table}' is not in the catalog"
                )


def _claim(claimed: dict[str, str], label: str, metric_name: str) -> None:
    owner = claimed.get(label)
    if owner is not None:
        raise CatalogError(
            f"Metric name '{label}' is claimed by both '{owner}' and '{metric_name}'"
        )
    claimed[label] = metric_name


def _unique_names(names: Any, kind: str) -> set[str]:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise CatalogError(f"Duplicate {kind} name '{name}'")
        seen.add(name)
    return seen


def _table(value: Any) -> Table:
    item = _require_mapping(value, "table")
    _reject_unknown(item, _TABLE_FIELDS, "table")
    return Table(
        name=_require_str(item.get("name"), "table name"),
        primary_key=_require_str(item.get("primary_key"), "table primary_key"),
        description=_optional_str(item.get("description", ""), "table description"),
    )


def _dimension(value: Any) -> Dimension:
    item = _require_mapping(value, "dimension")
    _reject_unknown(item, _DIMENSION_FIELDS, "dimension")
    grains = tuple(_string_list(item.get("time_grains", []), "time_grains"))
    unknown = sorted(set(grains) - TIME_GRAINS)
    if unknown:
        raise CatalogError(
            f"Unknown time grains: {', '.join(unknown)}. "
            f"Use {', '.join(sorted(TIME_GRAINS))}."
        )
    if len(grains) != len(set(grains)):
        raise CatalogError("time_grains contains a duplicate")
    return Dimension(
        name=_require_str(item.get("name"), "dimension name"),
        table=_require_str(item.get("table"), "dimension table"),
        expression=_require_str(item.get("expression"), "dimension expression"),
        description=_optional_str(item.get("description", ""), "dimension description"),
        synonyms=tuple(_string_list(item.get("synonyms", []), "dimension synonyms")),
        time_grains=grains,
    )


def _metric(value: Any) -> Metric:
    item = _require_mapping(value, "metric")
    _reject_unknown(item, _METRIC_FIELDS, "metric")
    metric_format = _require_str(item.get("format"), "metric format")
    if metric_format not in FORMATS:
        raise CatalogError(
            f"Unknown metric format '{metric_format}'. "
            f"Use {', '.join(sorted(FORMATS))}."
        )
    grain = _string_list(item.get("grain", []), "metric grain")
    if len(grain) != len(set(grain)):
        raise CatalogError(
            f"Metric '{item.get('name')}' grain contains a duplicate dimension"
        )
    synonyms = _string_list(item.get("synonyms", []), "metric synonyms")
    if len(synonyms) != len(set(synonyms)):
        raise CatalogError(
            f"Metric '{item.get('name')}' synonyms contain a duplicate"
        )
    return Metric(
        name=_require_str(item.get("name"), "metric name"),
        expression=_require_str(item.get("expression"), "metric expression"),
        description=_require_str(item.get("description"), "metric description"),
        format=metric_format,
        synonyms=tuple(synonyms),
        grain=frozenset(grain),
    )


def _join(value: Any) -> Join:
    item = _require_mapping(value, "join")
    _reject_unknown(item, _JOIN_FIELDS, "join")
    relationship = _require_str(item.get("relationship"), "join relationship")
    if relationship not in RELATIONSHIPS:
        raise CatalogError(
            f"Unknown join relationship '{relationship}'. "
            f"Use {', '.join(sorted(RELATIONSHIPS))}."
        )
    return Join(
        left=_require_str(item.get("left"), "join left"),
        right=_require_str(item.get("right"), "join right"),
        sql=_require_str(item.get("sql"), "join sql"),
        relationship=relationship,
    )


def _policy(value: Any) -> RowPolicy:
    item = _require_mapping(value, "policy")
    _reject_unknown(item, _POLICY_FIELDS, "policy")
    return RowPolicy(
        name=_require_str(item.get("name"), "policy name"),
        predicate=_require_str(item.get("predicate"), "policy predicate"),
        description=_optional_str(item.get("description", ""), "policy description"),
    )


def _reject_unknown(item: Mapping[str, Any], allowed: frozenset[str], kind: str) -> None:
    unknown = sorted(set(item) - allowed)
    if unknown:
        raise CatalogError(f"Unknown {kind} fields: {', '.join(unknown)}")


def _require_mapping(value: Any, kind: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise CatalogError(f"{kind} must be a mapping")
    return value


def _require_list(value: Any, field: str) -> list[Any]:
    if not isinstance(value, list):
        raise CatalogError(f"{field} must be a list")
    return value


def _optional_list(value: Any, field: str) -> list[Any]:
    if value is None:
        return []
    return _require_list(value, field)


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CatalogError(f"{field} must be a non-empty string")
    return value.strip()


def _optional_str(value: Any, field: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise CatalogError(f"{field} must be a string")
    return value.strip()


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list):
        raise CatalogError(f"{field} must be a list")
    rendered: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise CatalogError(f"{field} must contain non-empty strings")
        rendered.append(item.strip())
    return rendered
