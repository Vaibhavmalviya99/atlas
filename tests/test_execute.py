from decimal import Decimal

import pytest

from grizzly.compile import compile_query
from grizzly.errors import GrainError, QueryValidationError
from grizzly.execute import execute_query
from grizzly.query import Filter, OrderBy, QueryObject, TimeRange
from tests.shop_fixture import shop


def _number(value: object) -> Decimal:
    return Decimal(str(value))


def _by(result, column: str) -> dict:
    index = result.columns.index(column)
    return {row[index]: row for row in result.rows}


def _question(expression: str = "last_30_days", tenant: str = "acme", **extra) -> QueryObject:
    return QueryObject(
        version=1,
        metrics=extra.get("metrics", ("revenue", "order_count")),
        dimensions=extra.get("dimensions", ()),
        filters=extra.get("filters", ()),
        time_range=TimeRange(
            dimension="order_date",
            mode="relative",
            expression=expression,
        ),
        order_by=extra.get("order_by", ()),
        extras=(("tenant_id", tenant),),
    )


def test_last_30_days_for_acme_matches_the_shop_rows() -> None:
    catalog, connection = shop()
    question = _question(dimensions=("segment",), order_by=(OrderBy("segment", False),))
    result = execute_query(question, catalog, connection)
    assert result.sql == compile_query(question, catalog)
    assert ":tenant_id" in result.sql
    assert "acme" not in result.sql
    assert result.catalog_version == 1
    assert result.cached is False
    assert result.runtime_ms >= 0
    assert result.columns == ("segment", "revenue", "order_count")
    rows = _by(result, "segment")
    assert _number(rows["BUILDING"][1]) == Decimal("140")
    assert rows["BUILDING"][2] == 2
    assert _number(rows["AUTOMOBILE"][1]) == Decimal("150")
    assert rows["AUTOMOBILE"][2] == 1
    assert result.row_count == 2


def test_last_90_days_includes_the_older_order() -> None:
    catalog, connection = shop()
    recent = execute_query(_question(), catalog, connection)
    wider = execute_query(_question("last_90_days"), catalog, connection)
    assert _number(recent.rows[0][0]) == Decimal("290")
    assert recent.rows[0][1] == 3
    assert _number(wider.rows[0][0]) == Decimal("370")
    assert wider.rows[0][1] == 4


def test_other_tenant_does_not_see_acme_orders() -> None:
    catalog, connection = shop()
    result = execute_query(_question(tenant="other"), catalog, connection)
    assert _number(result.rows[0][0]) == Decimal("500")
    assert result.rows[0][1] == 1


def test_status_filter_keeps_the_asked_rows() -> None:
    catalog, connection = shop()
    result = execute_query(
        _question(filters=(Filter("status", "eq", "F"),)),
        catalog,
        connection,
    )
    assert _number(result.rows[0][0]) == Decimal("240")
    assert result.rows[0][1] == 2


def test_missing_tenant_is_refused_before_a_scan_result() -> None:
    catalog, connection = shop()
    question = QueryObject(version=1, metrics=("revenue",))
    with pytest.raises(QueryValidationError, match="tenant_id"):
        execute_query(question, catalog, connection)


def test_grouping_outside_grain_is_refused() -> None:
    catalog, connection = shop()
    question = QueryObject(
        version=1,
        metrics=("avg_order_value",),
        dimensions=("nation",),
        extras=(("tenant_id", "acme"),),
    )
    with pytest.raises(GrainError, match="avg_order_value"):
        execute_query(question, catalog, connection)
