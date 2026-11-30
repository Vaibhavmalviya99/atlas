# Grizzly

How the pieces fit. The order of work is in [`STEPS.md`](STEPS.md). The reading that led here is in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md).

Superset is the project this is modeled on. Grizzly is smaller: a YAML catalog, a question, DuckDB SQL, a result cache, a page, and a way to ask that question without a database connection. No chart plugin system, no Celery, no long list of warehouses.

## Done

The catalog, the question, the cache key, SQL compilation, DuckDB execution, the result cache, the page, and `ask`. The page accepts a relative range or a fixed start and end. The shop rows are in `examples/shop.sql`.

## Rules

- A question is version 1. A missing version, another version, or an unknown field is an error. Nothing in the question can turn a row policy off.
- Every grouped dimension, every filter, and the time-range dimension has to be allowed by every selected metric.
- The cache key includes the catalog version and the metric expressions. Resolved dates on a relative range are left out. Fixed dates stay in. `force` and `force_nonce` stay out. `IN`-list order does not change the key. `order_by` order does.
- The SQL copies each metric expression as written. `IN`-list order in the SQL matches the question. A relative range is written with `current_date`. Policies are always in the `WHERE`. Joins are only the tables the question or a policy needs. If those tables are not connected, the question is rejected.
- `limit` is optional. When it is set, it is an integer from 1 to 10000. The compiler does not add one on its own.

## Files

```
examples/shop.yaml
examples/shop.sql
src/grizzly/
  catalog.py
  query.py
  cachekey.py
  errors.py
  compile.py
  execute.py
  cache.py
  ask.py
  web/
tests/
```
