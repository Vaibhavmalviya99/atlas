from decimal import Decimal

import pytest

from grizzly.ask import ask, explain, list_dimensions, list_metrics
from grizzly.cache import ResultCache
from grizzly.errors import GrainError, QueryValidationError
from grizzly.execute import QueryResult
from grizzly.query import QueryObject
from tests.shop_fixture import shop


def test_lists_use_catalog_names() -> None:
    catalog, _connection = shop()
    metrics = list_metrics(catalog)
    dimensions = list_dimensions(catalog)
    revenue = metrics[0]
    assert revenue["name"] == "revenue"
    assert "sales" in revenue["synonyms"]
    names = {item["name"]: item for item in dimensions}
    assert "month" in names["order_date"]["time_grains"]
    assert names["segment"]["table"] == "customers"


def test_ask_returns_a_result_and_uses_the_cache() -> None:
    catalog, connection = shop()
    cache = ResultCache()
    payload = {
        "version": 1,
        "metrics": ["revenue"],
        "time_range": {
            "dimension": "order_date",
            "mode": "relative",
            "expression": "last_30_days",
        },
        "extras": [["tenant_id", "acme"]],
    }
    first = ask(catalog, connection, payload, cache)
    second = ask(catalog, connection, payload, cache)
    assert isinstance(first, QueryResult)
    assert Decimal(str(first.rows[0][0])) == Decimal("290")
    assert second.cached is True
    assert not hasattr(first, "connection")


def test_ask_rejects_a_sql_string() -> None:
    catalog, connection = shop()
    with pytest.raises(QueryValidationError, match="Unknown query fields"):
        ask(
            catalog,
            connection,
            {"version": 1, "metrics": ["revenue"], "sql": "select 1"},
            ResultCache(),
        )


def test_explain_shows_the_sql_and_does_not_need_a_connection() -> None:
    catalog, _connection = shop()
    question = QueryObject(
        version=1,
        metrics=("revenue",),
        dimensions=("segment",),
        extras=(("tenant_id", "acme"),),
    )
    text = explain(catalog, question)
    assert "metrics: revenue" in text
    assert "grouped by: segment" in text
    assert "policies: tenant" in text
    assert "sum(orders.amount * (1 - orders.discount))" in text
    assert ":tenant_id" in text


def test_explain_refuses_a_group_the_metric_does_not_allow() -> None:
    catalog, _connection = shop()
    with pytest.raises(GrainError, match="avg_order_value"):
        explain(
            catalog,
            QueryObject(version=1, metrics=("avg_order_value",), dimensions=("nation",)),
        )
