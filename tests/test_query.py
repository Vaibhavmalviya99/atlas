from pathlib import Path

import pytest

from grizzly import load_catalog
from grizzly.errors import GrainError, QueryValidationError
from grizzly.query import Filter, OrderBy, QueryObject, TimeRange, query_from_dict, validate_query

SHOP = Path(__file__).resolve().parents[1] / "examples" / "shop.yaml"


def catalog():
    return load_catalog(SHOP)


def revenue_by_segment() -> QueryObject:
    return QueryObject(
        version=1,
        metrics=("revenue", "order_count"),
        dimensions=("segment",),
        time_range=TimeRange(
            dimension="order_date",
            mode="relative",
            expression="last_30_days",
            start="2026-11-01",
            end="2026-11-30",
        ),
    )


def test_shop_question_is_valid_and_two_questions_share_revenue() -> None:
    source = catalog()
    first = revenue_by_segment()
    second = QueryObject(version=1, metrics=("revenue",), dimensions=("nation",))
    validate_query(first, source)
    validate_query(second, source)
    assert source.metric(first.metrics[0]).expression == source.metric(second.metrics[0]).expression


def test_missing_or_unknown_version_is_refused() -> None:
    with pytest.raises(QueryValidationError, match="version is required"):
        query_from_dict({"metrics": ["revenue"]})
    with pytest.raises(QueryValidationError, match="version must be 1"):
        QueryObject(version=2, metrics=("revenue",))


def test_payload_cannot_turn_policies_off_or_send_sql() -> None:
    for field in ("ignore_policies", "ignore_rls", "sql", "raw_sql"):
        with pytest.raises(QueryValidationError, match="Unknown query fields"):
            query_from_dict({"version": 1, "metrics": ["revenue"], field: True})


def test_synonym_is_not_a_query_metric_name() -> None:
    with pytest.raises(QueryValidationError, match="canonical metric name 'revenue'"):
        validate_query(QueryObject(version=1, metrics=("sales",)), catalog())


def test_dimension_outside_grain_is_refused_for_group_by_and_filter() -> None:
    source = catalog()
    grouped = QueryObject(
        version=1,
        metrics=("revenue", "avg_order_value"),
        dimensions=("nation",),
    )
    filtered = QueryObject(
        version=1,
        metrics=("avg_order_value",),
        filters=(Filter("nation", "eq", "FRANCE"),),
    )
    with pytest.raises(GrainError, match="metric 'avg_order_value'"):
        validate_query(grouped, source)
    with pytest.raises(GrainError, match="Dimension 'nation'"):
        validate_query(filtered, source)


def test_time_grain_must_be_one_the_dimension_offers() -> None:
    source = catalog()
    legal = QueryObject(
        version=1,
        metrics=("revenue",),
        dimensions=("order_date",),
        time_dimension="order_date",
        time_grain="month",
    )
    illegal = QueryObject(
        version=1,
        metrics=("revenue",),
        dimensions=("order_date",),
        time_dimension="order_date",
        time_grain="year",
    )
    validate_query(legal, source)
    with pytest.raises(QueryValidationError, match="does not offer time grain 'year'"):
        validate_query(illegal, source)


def test_order_by_must_name_a_selected_member_and_limit_is_bounded() -> None:
    with pytest.raises(QueryValidationError, match="order_by field 'nation'"):
        validate_query(
            QueryObject(
                version=1,
                metrics=("revenue",),
                dimensions=("segment",),
                order_by=(OrderBy("nation"),),
            ),
            catalog(),
        )
    with pytest.raises(QueryValidationError, match="limit must be an integer"):
        QueryObject(version=1, metrics=("revenue",), limit=0)
    with pytest.raises(QueryValidationError, match="limit must be an integer"):
        QueryObject(version=1, metrics=("revenue",), limit=10_001)


def test_query_from_dict_round_trip_shape() -> None:
    parsed = query_from_dict(
        {
            "version": 1,
            "metrics": ["revenue"],
            "dimensions": ["segment"],
            "filters": [{"dimension": "status", "operator": "in", "value": ["F", "O"]}],
            "order_by": [{"field": "revenue", "descending": True}],
            "limit": 10,
        }
    )
    validate_query(parsed, catalog())
    assert parsed.filters[0].value == ("F", "O")
    assert parsed.limit == 10
