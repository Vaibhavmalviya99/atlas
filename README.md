# Grizzly

Grizzly answers questions about a dataset. Metrics live in a YAML file. A question names those metrics, and Grizzly writes one DuckDB query.

It checks that a metric is only grouped or filtered by the dimensions that metric allows. Row policies from the catalog, such as a tenant filter, are always included. The query is not run yet.

The reading behind this is in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md). The build order is in [`STEPS.md`](STEPS.md). [`BUILD_PLAN.md`](BUILD_PLAN.md) has the same list with the rules written out.

## Setup

```bash
uv sync --extra dev
uv run pytest
```

## Example

`examples/shop.yaml` is a small shop: orders, customers, four metrics, and a tenant policy.

```python
from grizzly import cache_key, compile_query, load_catalog
from grizzly.query import QueryObject, TimeRange

catalog = load_catalog("examples/shop.yaml")
question = QueryObject(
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
sql = compile_query(question, catalog)
key = cache_key(question, catalog)
```

`revenue` is the same SQL expression on every question that asks for it. Average order value cannot be grouped by nation. A question cannot turn the tenant policy off. For "last 30 days", the start and end dates do not change `key` or `sql`.

Running the query, saving the result, and a page that shows the SQL next to the number are still to do.
