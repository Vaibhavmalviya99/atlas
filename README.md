# Grizzly

Grizzly answers questions about a dataset. Metrics live in a YAML file. A question names those metrics, and Grizzly writes one DuckDB query and can run it.

It checks that a metric is only grouped or filtered by the dimensions that metric allows. Row policies from the catalog, such as a tenant filter, are always included. The same question a second time is answered from a process-local cache.

The reading behind this is in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md). The build order is in [`STEPS.md`](STEPS.md). [`BUILD_PLAN.md`](BUILD_PLAN.md) has the same list with the rules written out.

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
tests/                      one file per module
```

## Run it

From this directory:

```bash
uv sync --extra dev
uv run pytest
uv run grizzly
```

The page is at http://127.0.0.1:8765. It opens on the shop example. The tenant box starts at `acme`. For that tenant, the last 30 days add up to 290 across 3 orders. The SQL is on the page under the numbers. Time can be a relative range, or a fixed From and To. To is not included.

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
```

`result.sql` still shows `:tenant_id`. The value `acme` is bound when the statement runs. `revenue` is the same SQL expression on every question that asks for it. Average order value cannot be grouped by nation. A question cannot turn the tenant policy off. For "last 30 days", the start and end dates do not change the cache key or the SQL.
