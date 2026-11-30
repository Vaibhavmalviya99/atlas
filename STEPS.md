# Build order

Six parts, each in its own commit. The notes from reading Superset and the other tools are in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md).

## 1. Catalog and questions

Done.

A question names metrics and dimensions from a YAML catalog. The catalog has tables, dimensions, metrics, joins, and row policies. Each metric lists the dimensions it can be grouped or filtered by. The question has to be version 1. Unknown fields are rejected, including any field that would turn a row policy off. Grouping, filters, and the time range have to be allowed for every metric in the question.

The cache key hashes the question and the catalog definitions that change the number. "Last 30 days" does not include the resolved dates. A fixed start and end does. A forced refresh does not change the key. Changing a metric expression or a policy does.

This part does not write or run SQL.

Files: `src/grizzly/catalog.py`, `src/grizzly/query.py`, `src/grizzly/cachekey.py`, `src/grizzly/errors.py`, `examples/shop.yaml`, `tests/`.

## 2. SQL

Done.

One question becomes one DuckDB statement. The metric SQL is copied from the catalog, so two questions that ask for `revenue` contain the same expression. Joins come from the catalog, and only for tables the question or a row policy needs. Every row policy is added. Tests compare the SQL text. They do not run it.

Files: `src/grizzly/compile.py`, `tests/test_compile.py`.

## 3. Run the SQL

Done.

Run the statement on DuckDB against `examples/shop.sql`. Return the SQL, the catalog version, the row count, and how long it took. TPC-H is not part of the tests.

Files: `src/grizzly/execute.py`, `examples/shop.sql`, `tests/test_execute.py`.

## 4. Cache the result

Done.

Save that result under the cache key. The same question a second time does not scan again. The result says whether it was cached. Grouping stays in DuckDB.

Files: `src/grizzly/cache.py`, `tests/test_cache.py`.

## 5. Page

Done.

One local process, `uv run grizzly`. Pick metrics, a time range, and filters. Show a single number, a time series, a breakdown, or a table, and show the SQL under it.

Files: `src/grizzly/web/`, `tests/test_page.py`.

## 6. Asking from code

Done.

`list_metrics`, `list_dimensions`, `ask`, and `explain`. `ask` builds a question and returns the cached result. None of these return a database connection or take a raw SQL string.

Files: `src/grizzly/ask.py`, `tests/test_ask.py`.

## 7. Fixed dates on the page

Done.

The page can ask for a start and an end date. Those dates are written into the SQL, and the end date is not included. A relative range such as the last 30 days still uses `current_date`.

Files: `src/grizzly/web/`, `tests/test_page.py`.

## Not in this project

Chart plugins, scheduled reports, Celery workers, accounts, and a dialect for every warehouse.
