from pathlib import Path

import pytest
from dataclasses import replace

from grizzly import cache_key, load_catalog
from grizzly.catalog import Catalog
from grizzly.errors import GrainError
from grizzly.query import Filter, QueryObject, TimeRange

SHOP = Path(__file__).resolve().parents[1] / "examples" / "shop.yaml"


def catalog() -> Catalog:
    return load_catalog(SHOP)


def question(**changes) -> QueryObject:
    base = QueryObject(
        version=1,
        metrics=("revenue", "order_count"),
        dimensions=("segment",),
        filters=(Filter("status", "in", ["F", "O"]),),
        time_range=TimeRange(
            dimension="order_date",
            mode="relative",
            expression="last_30_days",
            start="2026-11-01",
            end="2026-11-30",
        ),
        extras=(("tenant_id", "acme"),),
    )
    return replace(base, **changes) if changes else base


def test_relative_range_ignores_resolved_bounds() -> None:
    source = catalog()
    original = question()
    shifted = question(
        time_range=TimeRange(
            dimension="order_date",
            mode="relative",
            expression="last_30_days",
            start="2026-10-01",
            end="2026-10-31",
        )
    )
    assert cache_key(original, source) == cache_key(shifted, source)


def test_absolute_bounds_and_filters_change_the_key() -> None:
    source = catalog()
    january = QueryObject(
        version=1,
        metrics=("revenue",),
        time_range=TimeRange(
            dimension="order_date",
            mode="absolute",
            start="2026-01-01",
            end="2026-02-01",
        ),
    )
    february = replace(
        january,
        time_range=TimeRange(
            dimension="order_date",
            mode="absolute",
            start="2026-02-01",
            end="2026-03-01",
        ),
    )
    other_filter = question(filters=(Filter("status", "eq", "F"),))
    assert cache_key(january, source) != cache_key(february, source)
    assert cache_key(question(), source) != cache_key(other_filter, source)


def test_force_nonce_and_ordering_do_not_fragment_the_key() -> None:
    source = catalog()
    original = question(extras=(("tenant_id", "acme"), ("locale", "en")))
    forced = question(
        extras=(("tenant_id", "acme"), ("locale", "en")),
        force=True,
        force_nonce="refresh-1",
    )
    reordered_extras = question(extras=(("locale", "en"), ("tenant_id", "acme")))
    same_extras = (("tenant_id", "acme"), ("locale", "en"))
    flipped_in_list = question(
        extras=same_extras,
        filters=(Filter("status", "in", ["O", "F"]),),
    )
    flipped_members = question(
        extras=same_extras,
        metrics=("order_count", "revenue"),
        dimensions=("segment",),
    )
    assert cache_key(original, source) == cache_key(forced, source)
    assert cache_key(original, source) == cache_key(reordered_extras, source)
    assert cache_key(original, source) == cache_key(flipped_in_list, source)
    assert cache_key(original, source) == cache_key(flipped_members, source)

    by_segment_then_nation = QueryObject(
        version=1,
        metrics=("revenue",),
        dimensions=("segment", "nation"),
    )
    by_nation_then_segment = QueryObject(
        version=1,
        metrics=("revenue",),
        dimensions=("nation", "segment"),
    )
    assert cache_key(by_segment_then_nation, source) == cache_key(by_nation_then_segment, source)


def test_catalog_expression_change_changes_the_key() -> None:
    source = catalog()
    data = __import__("yaml").safe_load(SHOP.read_text(encoding="utf-8"))
    data["metrics"][0]["expression"] = "sum(orders.amount)"
    changed = Catalog.from_mapping(data)
    asked = QueryObject(version=1, metrics=("revenue",))
    assert cache_key(asked, source) != cache_key(asked, changed)


def test_invalid_question_is_not_cached() -> None:
    illegal = QueryObject(version=1, metrics=("avg_order_value",), dimensions=("nation",))
    with pytest.raises(GrainError):
        cache_key(illegal, catalog())
