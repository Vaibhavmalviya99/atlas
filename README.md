# Grizzly

Grizzly is a semantic-layer data analyst, one notch under a platform like Apache Superset.

An analyst writes metrics down once. A question names those metrics. Grizzly checks the grain, and later steps compile SQL, run it in DuckDB, and show the SQL next to the number. An agent, when it arrives, fills the same question. It does not get its own connection to the data.

The research behind those choices is in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md). The commit sequence is in [`STEPS.md`](STEPS.md). [`BUILD_PLAN.md`](BUILD_PLAN.md) is the same plan with the design notes.

## Where this is

Step 1 is the domain kernel: the catalog, the versioned query object, grain checks, and cache identity. It does not compile or run SQL yet.

```bash
uv sync --extra dev
uv run pytest
```

## Step 1 surface

`examples/shop.yaml` is a shop catalog: orders, customers, four metrics, and one tenant policy.

```python
from grizzly import cache_key, load_catalog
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
key = cache_key(question, catalog)
```

`revenue` on a second question resolves to the same expression. Grouping average order value by nation is refused, because nation is outside that metric's grain. A payload that tries to turn row policies off is refused. The resolved dates on a relative range do not change `key`.
