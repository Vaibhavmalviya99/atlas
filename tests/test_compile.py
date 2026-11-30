from dataclasses import replace
from pathlib import Path

import pytest

from grizzly import compile_query, load_catalog
from grizzly.catalog import Catalog
from grizzly.errors import GrainError, QueryValidationError
from grizzly.query import Filter, OrderBy, QueryObject, TimeRange

SHOP = Path(__file__).resolve().parents[1] / "examples" / "shop.yaml"

REVENUE = "sum(orders.amount * (1 - orders.discount))"
ORDER_COUNT = "count(distinct orders.order_id)"

REVENUE_BY_SEGMENT = f"""\
SELECT
  customers.segment AS segment,
  {REVENUE} AS revenue,
  {ORDER_COUNT} AS order_count
FROM orders
JOIN customers ON orders.customer_id = customers.customer_id
WHERE orders.order_date >= current_date - INTERVAL 29 DAY
  AND orders.order_date < current_date + INTERVAL 1 DAY
  AND customers.tenant_id = :tenant_id
GROUP BY 1"""


def catalog() -> Catalog:
    return load_catalog(SHOP)


def revenue_by_segment(**range_bounds: str) -> QueryObject:
    return QueryObject(
        version=1,
        metrics=("revenue", "order_count"),
        dimensions=("segment",),
        time_range=TimeRange(
            dimension="order_date",
            mode="relative",
            expression="last_30_days",
            start=range_bounds.get("start", "2026-11-01"),
            end=range_bounds.get("end", "2026-11-30"),
        ),
    )


def test_shop_question_compiles_metrics_join_and_tenant_policy() -> None:
    statement = compile_query(revenue_by_segment(), catalog())
    assert statement == REVENUE_BY_SEGMENT
    assert statement.count(REVENUE) == 1
    assert statement.count(ORDER_COUNT) == 1


def test_shifted_relative_bounds_do_not_change_sql() -> None:
    source = catalog()
    original = compile_query(revenue_by_segment(), source)
    shifted = compile_query(
        revenue_by_segment(start="2020-01-01", end="2020-01-31"),
        source,
    )
    assert original == shifted
    assert "2026-11-01" not in original
    assert "2020-01-01" not in shifted


def test_status_question_still_joins_the_policy_table() -> None:
    statement = compile_query(
        QueryObject(version=1, metrics=("order_count",), dimensions=("status",)),
        catalog(),
    )
    assert statement == f"""\
SELECT
  orders.status AS status,
  {ORDER_COUNT} AS order_count
FROM orders
JOIN customers ON orders.customer_id = customers.customer_id
WHERE customers.tenant_id = :tenant_id
GROUP BY 1"""


def test_question_on_one_table_does_not_join_unused_tables() -> None:
    bare = replace(catalog(), policies=())
    statement = compile_query(
        QueryObject(version=1, metrics=("order_count",), dimensions=("status",)),
        bare,
    )
    assert statement == f"""\
SELECT
  orders.status AS status,
  {ORDER_COUNT} AS order_count
FROM orders
GROUP BY 1"""
    assert "JOIN" not in statement
    assert "WHERE" not in statement


def test_grouping_outside_grain_is_refused_before_sql() -> None:
    question = QueryObject(
        version=1,
        metrics=("avg_order_value",),
        dimensions=("nation",),
    )
    with pytest.raises(GrainError, match="metric 'avg_order_value'"):
        compile_query(question, catalog())


def test_absolute_dates_are_in_the_statement() -> None:
    source = catalog()
    january = compile_query(_absolute("2026-01-01", "2026-02-01"), source)
    february = compile_query(_absolute("2026-02-01", "2026-03-01"), source)
    assert "DATE '2026-01-01'" in january
    assert "DATE '2026-02-01'" in january
    assert january != february
    assert "current_date" not in january


def test_absolute_timestamps_use_timestamp_literals() -> None:
    statement = compile_query(
        _absolute("2026-01-01T08:30:00", "2026-01-02T08:30:00"),
        catalog(),
    )
    assert "TIMESTAMP '2026-01-01 08:30:00'" in statement
    assert "TIMESTAMP '2026-01-02 08:30:00'" in statement


def test_in_list_keeps_value_order() -> None:
    source = catalog()
    forward = compile_query(_status_in(("F", "O")), source)
    flipped = compile_query(_status_in(("O", "F")), source)
    assert "orders.status IN ('F', 'O')" in forward
    assert "orders.status IN ('O', 'F')" in flipped
    assert forward != flipped


def test_month_grain_truncates_the_select_and_filters_the_raw_column() -> None:
    statement = compile_query(
        QueryObject(
            version=1,
            metrics=("revenue",),
            dimensions=("order_date",),
            time_dimension="order_date",
            time_grain="month",
            time_range=TimeRange(
                dimension="order_date",
                mode="relative",
                expression="last_30_days",
                start="2026-11-01",
                end="2026-11-30",
            ),
        ),
        catalog(),
    )
    assert statement == f"""\
SELECT
  date_trunc('month', orders.order_date) AS order_date,
  {REVENUE} AS revenue
FROM orders
JOIN customers ON orders.customer_id = customers.customer_id
WHERE orders.order_date >= current_date - INTERVAL 29 DAY
  AND orders.order_date < current_date + INTERVAL 1 DAY
  AND customers.tenant_id = :tenant_id
GROUP BY 1"""
    assert "date_trunc('month', orders.order_date) >=" not in statement


def test_order_and_limit_appear_only_when_asked() -> None:
    source = catalog()
    plain = compile_query(
        QueryObject(version=1, metrics=("revenue",), dimensions=("segment",)),
        source,
    )
    limited = compile_query(
        QueryObject(
            version=1,
            metrics=("revenue",),
            dimensions=("segment",),
            order_by=(OrderBy("revenue"), OrderBy("segment", False)),
            limit=10,
        ),
        source,
    )
    assert "ORDER BY" not in plain
    assert "LIMIT" not in plain
    assert limited.endswith("ORDER BY revenue DESC, segment ASC\nLIMIT 10")


def test_string_literals_escape_quotes_and_booleans_stay_booleans() -> None:
    quoted = compile_query(
        QueryObject(
            version=1,
            metrics=("revenue",),
            dimensions=("segment",),
            filters=(Filter("segment", "eq", "O'Brien"),),
        ),
        catalog(),
    )
    flagged = compile_query(
        QueryObject(
            version=1,
            metrics=("order_count",),
            dimensions=("status",),
            filters=(Filter("status", "eq", True),),
        ),
        catalog(),
    )
    assert "customers.segment = 'O''Brien'" in quoted
    assert "orders.status = TRUE" in flagged
    assert "orders.status = 1" not in flagged


def test_kpi_has_no_group_by() -> None:
    statement = compile_query(
        QueryObject(version=1, metrics=("revenue", "order_count")),
        catalog(),
    )
    assert "GROUP BY" not in statement
    assert statement.count(REVENUE) == 1
    assert "customers.tenant_id = :tenant_id" in statement


def test_forced_refresh_does_not_appear_in_sql() -> None:
    statement = compile_query(
        QueryObject(
            version=1,
            metrics=("revenue",),
            dimensions=("segment",),
            force=True,
            force_nonce="refresh-token-9",
        ),
        catalog(),
    )
    assert "refresh-token-9" not in statement


def test_intermediate_tables_on_the_join_path_are_included() -> None:
    source = Catalog.from_mapping(
        {
            "name": "shop",
            "version": 1,
            "tables": [
                {"name": "orders", "primary_key": "order_id"},
                {"name": "customers", "primary_key": "customer_id"},
                {"name": "nations", "primary_key": "nation_id"},
            ],
            "dimensions": [
                {"name": "nation", "table": "nations", "expression": "nations.name"},
            ],
            "metrics": [
                {
                    "name": "revenue",
                    "expression": "sum(orders.amount)",
                    "description": "Order revenue.",
                    "format": "currency",
                    "grain": ["nation"],
                }
            ],
            "joins": [
                {
                    "left": "orders",
                    "right": "customers",
                    "sql": "orders.customer_id = customers.customer_id",
                    "relationship": "many_to_one",
                },
                {
                    "left": "customers",
                    "right": "nations",
                    "sql": "customers.nation_id = nations.nation_id",
                    "relationship": "many_to_one",
                },
            ],
        }
    )
    statement = compile_query(
        QueryObject(version=1, metrics=("revenue",), dimensions=("nation",)),
        source,
    )
    assert statement == """\
SELECT
  nations.name AS nation,
  sum(orders.amount) AS revenue
FROM orders
JOIN customers ON orders.customer_id = customers.customer_id
JOIN nations ON customers.nation_id = nations.nation_id
GROUP BY 1"""


def test_missing_join_path_is_refused() -> None:
    source = Catalog.from_mapping(
        {
            "name": "split",
            "version": 1,
            "tables": [
                {"name": "orders", "primary_key": "order_id"},
                {"name": "warehouses", "primary_key": "warehouse_id"},
            ],
            "dimensions": [
                {"name": "status", "table": "orders", "expression": "orders.status"},
            ],
            "metrics": [
                {
                    "name": "revenue",
                    "expression": "sum(warehouses.amount)",
                    "description": "Warehouse revenue.",
                    "format": "currency",
                    "grain": ["status"],
                }
            ],
        }
    )
    with pytest.raises(QueryValidationError, match="No join path"):
        compile_query(
            QueryObject(version=1, metrics=("revenue",), dimensions=("status",)),
            source,
        )


@pytest.mark.parametrize(
    ("expression", "lower", "upper"),
    [
        (
            "today",
            "orders.order_date >= current_date",
            "orders.order_date < current_date + INTERVAL 1 DAY",
        ),
        (
            "yesterday",
            "orders.order_date >= current_date - INTERVAL 1 DAY",
            "orders.order_date < current_date",
        ),
        (
            "last_7_days",
            "orders.order_date >= current_date - INTERVAL 6 DAY",
            "orders.order_date < current_date + INTERVAL 1 DAY",
        ),
        (
            "last_30_days",
            "orders.order_date >= current_date - INTERVAL 29 DAY",
            "orders.order_date < current_date + INTERVAL 1 DAY",
        ),
        (
            "last_90_days",
            "orders.order_date >= current_date - INTERVAL 89 DAY",
            "orders.order_date < current_date + INTERVAL 1 DAY",
        ),
        (
            "current_month",
            "orders.order_date >= date_trunc('month', current_date)",
            "orders.order_date < date_trunc('month', current_date) + INTERVAL 1 MONTH",
        ),
        (
            "current_year",
            "orders.order_date >= date_trunc('year', current_date)",
            "orders.order_date < date_trunc('year', current_date) + INTERVAL 1 YEAR",
        ),
        (
            "previous_month",
            "orders.order_date >= date_trunc('month', current_date) - INTERVAL 1 MONTH",
            "orders.order_date < date_trunc('month', current_date)",
        ),
        (
            "previous_year",
            "orders.order_date >= date_trunc('year', current_date) - INTERVAL 1 YEAR",
            "orders.order_date < date_trunc('year', current_date)",
        ),
    ],
)
def test_relative_ranges_compile_to_calendar_expressions(
    expression: str, lower: str, upper: str
) -> None:
    statement = compile_query(
        QueryObject(
            version=1,
            metrics=("revenue",),
            dimensions=("order_date",),
            time_range=TimeRange(
                dimension="order_date",
                mode="relative",
                expression=expression,
                start="2026-11-01",
                end="2026-11-30",
            ),
        ),
        catalog(),
    )
    assert f"WHERE {lower}\n" in statement
    assert f"  AND {upper}\n" in statement
    assert "2026-11-01" not in statement
    assert "2026-11-30" not in statement


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("eq", "F", "orders.status = 'F'"),
        ("neq", "F", "orders.status <> 'F'"),
        ("gt", 3, "orders.status > 3"),
        ("gte", 3, "orders.status >= 3"),
        ("lt", 3, "orders.status < 3"),
        ("lte", 3, "orders.status <= 3"),
        ("like", "F%", "orders.status LIKE 'F%'"),
        ("not_in", ("F", "O"), "orders.status NOT IN ('F', 'O')"),
    ],
)
def test_filter_operators(operator: str, value: object, expected: str) -> None:
    statement = compile_query(
        QueryObject(
            version=1,
            metrics=("order_count",),
            dimensions=("status",),
            filters=(Filter("status", operator, value),),
        ),
        catalog(),
    )
    assert expected in statement


def _absolute(start: str, end: str) -> QueryObject:
    return QueryObject(
        version=1,
        metrics=("revenue",),
        dimensions=("segment",),
        time_range=TimeRange(
            dimension="order_date",
            mode="absolute",
            start=start,
            end=end,
        ),
    )


def _status_in(values: tuple[str, ...]) -> QueryObject:
    return QueryObject(
        version=1,
        metrics=("order_count",),
        dimensions=("status",),
        filters=(Filter("status", "in", values),),
    )
