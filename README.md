# Grizzly

[![tests](https://github.com/Vaibhavmalviya99/grizzly/actions/workflows/tests.yml/badge.svg)](https://github.com/Vaibhavmalviya99/grizzly/actions/workflows/tests.yml)

Teams often compute the same metric, like revenue, differently in different dashboards. Grizzly defines each metric once and generates consistent, safe SQL from it.

A metrics layer, sometimes called a semantic layer, is a catalog of those definitions. Each metric has its SQL, the dimensions it is allowed to be grouped by, and the row filters that always apply. A question names the metrics. It does not write the SQL.

Requires Python 3.11 or newer. The runtime dependencies are DuckDB and PyYAML. pytest is only used for the tests.

```bash
uv sync --extra dev
uv run pytest
uv run grizzly
```

The page is at http://127.0.0.1:8765. It opens on the shop example, tenant `acme`.

![Shop page showing revenue, order count, and the generated SQL](docs/page.png)

## A metric

Metrics live in [`examples/shop.yaml`](examples/shop.yaml). `grain` is the list of dimensions this metric may be grouped or filtered by.

```yaml
- name: revenue
  expression: sum(orders.amount * (1 - orders.discount))
  description: Discounted order revenue.
  format: currency
  synonyms: [sales, turnover]
  grain: [order_date, segment, nation, status]
```

## Example

```python
from grizzly import execute_query
from grizzly.execute import open_shop
from grizzly.query import QueryObject, TimeRange

catalog, connection = open_shop()
question = QueryObject(
    version=1,
    metrics=("revenue", "order_count"),
    dimensions=("segment",),
    time_range=TimeRange(
        dimension="order_date",
        mode="relative",
        expression="last_30_days",
    ),
    extras=(("tenant_id", "acme"),),
)
result = execute_query(question, catalog, connection)
print(result.rows)
print(result.sql)
```

```text
(('BUILDING', Decimal('140.000000'), 2), ('AUTOMOBILE', Decimal('150.000000'), 1))
SELECT
  customers.segment AS segment,
  sum(orders.amount * (1 - orders.discount)) AS revenue,
  count(distinct orders.order_id) AS order_count
FROM orders
JOIN customers ON orders.customer_id = customers.customer_id
WHERE orders.order_date >= current_date - INTERVAL 29 DAY
  AND orders.order_date < current_date + INTERVAL 1 DAY
  AND customers.tenant_id = :tenant_id
GROUP BY 1
```

`:tenant_id` stays in the SQL you read. The value `acme` is bound when the statement runs.

## Guarantees

- Two questions that name `revenue` compile the same expression, so the number does not depend on which dashboard asked.
- `avg_order_value` cannot be grouped by `nation`, because that dimension is not in the metric's grain.
- A question cannot turn the tenant filter off. The policy is part of the catalog, not of the question.
- Changing the resolved dates on "last 30 days" does not change the SQL or the cache key. A fixed start and end does, because those dates are the question.

## Limitations

- The result cache lives in the process. It is gone when the process exits.
- The compiler emits DuckDB SQL only.

## Where to look

```
examples/shop.yaml          metrics, joins, and the tenant policy
examples/shop.sql           the rows the numbers come from
src/grizzly/catalog.py      load the YAML
src/grizzly/query.py        the question
src/grizzly/cachekey.py     hash of a question
src/grizzly/compile.py      question to SQL
src/grizzly/execute.py      run the SQL on DuckDB
src/grizzly/cache.py        keep a result and reuse it
src/grizzly/ask.py          list_metrics, list_dimensions, ask, explain
src/grizzly/web/            the local page
docs/how-it-works.md        how the pieces fit
tests/                      one file per module
```
