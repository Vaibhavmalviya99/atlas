# Grizzly steps

This is the sequence for building Grizzly. There are 6 steps. Nothing past step 6 is in scope.

How we work:

1. You commit the current step.
2. You tell me to move forward.
3. I implement only the next step.
4. I stop. I do not start the step after that.

The research note is in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md).

## Step 1 — Domain kernel

Already written. This is the commit to make before any later step.

A question is a versioned object that names metrics and dimensions from a YAML catalog. The catalog holds tables, dimensions, metrics, joins, and row policies. A metric carries the grain it may be grouped or filtered by. A question with a missing version, an unknown version, or an unknown field is refused, including any field that would turn a row policy off. Group-by, filters, and the time-range dimension must sit inside every selected metric's grain. The cache key is a pure function: a relative time range ignores its resolved dates, absolute dates stay in the key, a forced refresh does not change the key, and an edit to an expression or a policy does.

No SQL is compiled or executed in this step.

Files: `src/grizzly/catalog.py`, `src/grizzly/query.py`, `src/grizzly/cachekey.py`, `src/grizzly/errors.py`, `examples/shop.yaml`, `tests/`.

## Step 2 — SQL compiler

Turn one validated question into one DuckDB statement.

Metric expressions are copied in, so two questions that name `revenue` embed the same expression. Joins come only from catalog relationships the selected members need. Every row policy predicate is appended to the statement. Tests lock the SQL text. They still do not run it.

## Step 3 — DuckDB execution

Run the compiled statement on DuckDB against a small shop fixture checked into the repo. The result carries the SQL, the catalog version, the row count, and the runtime. A checked-in fixture keeps the suite small. TPC-H, if we run it, is an optional bench script and is not part of the suite.

## Step 4 — Result cache

Cache the step 3 result under the step 1 key. The same question a second time does not scan again. The result says whether the cache hit. Aggregation stays in DuckDB.

## Step 5 — Analyst page

One local process. The analyst chooses metrics, dimensions, a time range, and filters. The page shows the number, the compiled SQL, and four charts: a KPI, a time series, a breakdown, and a table.

## Step 6 — Agent boundary

Four tools: `list_metrics`, `list_dimensions`, `ask`, and `explain`. `ask` builds a query object and returns the step 4 result. No tool returns a database connection or accepts a raw SQL string.

## Left out

Chart plugin galleries, scheduled reports, a Celery fleet, accounts, and a matrix of warehouse dialects. Those are what make a full BI platform. Grizzly stays one notch under that.
