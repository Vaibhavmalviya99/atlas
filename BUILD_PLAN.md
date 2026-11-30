# Grizzly build plan

Grizzly is the analyst product described in [`docs/data-analyst-research-learnings.md`](docs/data-analyst-research-learnings.md). Superset is the teacher. Grizzly is one notch under it: a semantic catalog, a versioned question, DuckDB, a result cache, a small chart page, and an agent that can only fill the question. There is no chart-plugin gallery, no Celery fleet, and no warehouse dialect matrix.

The commit-by-commit sequence is [`STEPS.md`](STEPS.md).

## Where the code is

The catalog, the question, cache identity, and SQL compilation are written. Running the statement, storing results, the analyst page, and the agent tools are still ahead.

## Steps

### Step 1 — Domain kernel

The contract every later step compiles and runs. No SQL is compiled or executed here.

- A YAML semantic catalog: tables, dimensions, metrics, joins, and row policies.
- A metric is a named SQL expression plus the grain it may be grouped or filtered by.
- A versioned query object. A missing version, an unknown version, or an unknown field is refused. That includes any switch that would drop a row policy.
- Grain checks. Every grouped or filtered dimension, including the time-range dimension, must be legal for every selected metric.
- Cache identity, as a pure function. A relative time range ignores its resolved bounds. Absolute bounds stay in the key. Force-refresh does not change the key. A change to a metric expression, a join, or a policy predicate does.

### Step 2 — SQL compiler

Turn a validated query object into one DuckDB statement.

- Metric expressions are inlined, so two questions that name `revenue` embed one expression.
- Joins come only from the catalog relationships required by the selected members.
- Every row policy predicate is appended. The question cannot omit it.
- Tests lock the SQL text. They still do not execute it.

### Step 3 — DuckDB execution

Run the compiled statement on DuckDB against a small shop fixture checked into the repo. The result carries the SQL, the catalog version, the row count, and the runtime. TPC-H stays an optional bench script, so the suite does not generate a scale-factor-1 warehouse. Aggregation stays in DuckDB.

### Step 4 — Result cache

Cache the step 3 result under the step 1 key. The same question a second time does not scan again. The result says whether the cache hit.

### Step 5 — Analyst page

One local process. The analyst picks metrics, dimensions, a time range, and filters. The page shows the number, the compiled SQL, and four charts: KPI, time series, breakdown, and table.

### Step 6 — Agent boundary

Tools are `list_metrics`, `list_dimensions`, `ask`, and `explain`. `ask` builds a query object and returns the step 4 result. No tool returns a database connection or accepts a raw SQL string.

## Layout

```
grizzly/
  BUILD_PLAN.md
  examples/shop.yaml
  src/grizzly/
    catalog.py      step 1
    query.py        step 1
    cachekey.py     step 1
    errors.py       step 1
    compile.py      step 2
    execute.py      step 3
    cache.py        step 4
    web/            step 5
    agent.py        step 6
```

`compile.py` is in the tree with the catalog modules. `execute.py`, `cache.py`, `web/`, and `agent.py` come later.
