# How Grizzly works

This is the technical note for the code in this repo. The shop example is the concrete case I use below. The reading that led to these choices is in [data-analyst-research-learnings.md](data-analyst-research-learnings.md).

A question never carries raw SQL. I write the metrics once in YAML. A question names those metrics. Grizzly checks that the grouping is legal, compiles one DuckDB statement, runs it, and can keep the result. The page and `ask` both go through that same path. Neither one gets a database connection back, and neither one accepts a SQL string.

The stack is small on purpose. Python 3.11 or newer, dataclasses, PyYAML, and DuckDB. The page is the standard library HTTP server. There is no Flask and no separate frontend build.

## The path of one question

```
examples/shop.yaml
  -> Catalog
    -> QueryObject
      -> validate_query
        -> compile_query          one DuckDB statement
          -> execute_query        bind :tenant_id, run it
            -> ResultCache        same key, no second scan
              -> page or ask
```

`validate_query` runs before any SQL is built. A bad group-by fails there, so I never send an illegal statement to DuckDB.

## The catalog

`load_catalog` reads YAML with `yaml.safe_load` and builds a frozen `Catalog`. Unknown fields are rejected. The shop catalog has two tables, `orders` and `customers`, four metrics, one join, and one row policy.

A metric is a name, a SQL expression, a format, and a grain. The grain is the set of dimensions that metric may be grouped or filtered by. `revenue` allows `order_date`, `segment`, `nation`, and `status`. `avg_order_value` allows only `order_date` and `segment`.

Synonyms such as `sales` for `revenue` live on the metric. `Catalog.resolve_metric` can look them up. A saved question cannot use the synonym. It has to store `revenue`. That way renaming the wording does not change a question I already saved.

`Catalog.fingerprint` is a SHA-256 of the parts that can change a number: catalog name and version, metric name, expression, and grain, dimension name, expression, and time grains, join SQL, and policy predicates. Descriptions and synonyms are left out. Editing the description of `revenue` does not change the fingerprint. Editing the expression does.

A row policy is a predicate I always append. The shop policy is `customers.tenant_id = :tenant_id`. There is no field on a question that turns a policy off. I reject unknown fields, so a payload with `ignore_policies`, `sql`, or `raw_sql` fails before it becomes a `QueryObject`.

## The question

`QueryObject` is frozen. `version` has to be exactly 1. The fields are metrics, dimensions, filters, a time range, an optional time dimension and time grain, `order_by`, `limit`, extras, and `force` / `force_nonce`.

Rules I check in `validate_query`:

- Every grouped dimension, every filter dimension, and the time-range dimension must be inside the grain of every selected metric. Grouping `avg_order_value` by `nation` raises `GrainError`.
- A time grain is only legal if that dimension offers it. `order_date` offers day, week, and month, not year.
- `time_dimension` and `time_grain` are set together, and the time dimension also has to be one of the grouped dimensions. The `WHERE` filters the raw column. The `SELECT` is what gets `date_trunc`.
- `order_by` can only name a metric or dimension that the question selected.
- `limit` is either absent or an integer from 1 to 10000. I do not invent a limit.
- Extras are pairs of strings. Duplicate keys are rejected. `force_nonce` is only allowed when `force` is true.

Filters use `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `not_in`, and `like`. `in` and `not_in` need a non-empty list. I store that list as a tuple so the question stays hashable.

## The cache key

`cache_key` hashes the catalog fingerprint plus the question. A few details are easy to get wrong, so I was explicit:

- Metric order and dimension order do not matter. I sort them before hashing.
- Filter order does not matter. I sort filters. Inside an `IN` list I sort the values for the key only.
- `order_by` order does matter. `revenue` then `segment` is a different ordering from the reverse, so it is a different key.
- A relative range contributes the dimension, the mode, and the expression (`last_30_days`). The resolved start and end are dropped. Moving those dates does not change the key, and it does not change the SQL either.
- A fixed range contributes the start and the end. January and February are different keys.
- `force` and `force_nonce` are not in the key. They only decide whether I am allowed to read the entry that is already there.
- Extras are sorted. `tenant_id=acme` and `tenant_id=other` are different keys, so two tenants cannot share a cached result.
- Whole floats become ints inside the key. Booleans are checked before ints, because `bool` is a subclass of `int` in Python.

An invalid question is not hashed. `cache_key` calls `validate_query` first.

## Compiling SQL

`compile_query` returns one statement. It does not open a database. Metric expressions are copied from the catalog as written, so two questions that ask for `revenue` embed `sum(orders.amount * (1 - orders.discount))`.

I collect every table the statement has to touch:

- the table of each grouped dimension, filter, and time range
- any catalog table named as `table.` inside a metric expression
- any catalog table named inside a row policy, even when the question never mentions that table

The shop policy mentions `customers.`, so a question that only groups `orders.status` still joins `customers`. If I strip the policies off a catalog, that same question stays on `orders` and does not join anything it does not need.

The base table is the required table mentioned most often in the metric expressions. A tie goes to the name that sorts first. From that base I walk the catalog joins. The walk is a breadth-first search, and the neighbors of each table are sorted, so two equal-length paths always pick the same one. Tables that sit on the path are joined even if the question does not group by them. If there is no path, I raise `QueryValidationError` and do not invent a join. The join is an inner `JOIN` with the `ON` clause from the catalog.

`SELECT` lists dimensions in question order, then metrics in question order. The alias is the catalog name. A time grain wraps only the time dimension:

```sql
date_trunc('month', orders.order_date) AS order_date
```

`GROUP BY` uses the dimension positions (`GROUP BY 1`, `GROUP BY 1, 2`). A question with no dimensions is a single number and has no `GROUP BY`. `ORDER BY` uses the aliases. `LIMIT` is emitted only when the question set one.

`WHERE` is built in a fixed order: the time range, then filters in question order, then policies in catalog order. The time predicate uses the raw dimension expression, not the `date_trunc` in the select list.

Relative ranges stay as calendar expressions. `last_30_days` is `current_date - INTERVAL 29 DAY` through the end of today, because the window includes today. `last_7_days` uses 6 days, `last_90_days` uses 89. `today` is `>= current_date` and `< current_date + INTERVAL 1 DAY`. Month and year ranges use `date_trunc`. A fixed range is `>= start AND < end`. A date-only bound (`YYYY-MM-DD`) is a `DATE` literal. Anything longer is a `TIMESTAMP` literal. The end is exclusive.

Filter values are inlined as literals. Booleans become `TRUE` and `FALSE` before I consider them as integers. Strings escape a single quote by doubling it. An `IN` list keeps the order from the question. The cache key sorts that list, the SQL does not.

The policy predicate is copied as written, including `:tenant_id`. The compiler does not substitute the tenant.

## Running it

`execute_query` compiles first, then binds. `:tenant_id` in the statement I show to a person stays as `:tenant_id`. The statement I send to DuckDB uses `$tenant_id`, and the value comes from the question extras. A `::` cast is not treated as a parameter. If the SQL names a parameter the extras do not provide, I refuse to run it.

`QueryResult` holds the compiled SQL, the catalog version, the column names, the rows, the row count, and the runtime in milliseconds. `cached` is false on a fresh run.

`open_shop` loads `examples/shop.yaml` and `examples/shop.sql` into an in-memory DuckDB. The dates in the SQL file are relative to `current_date`, so the checks do not rot next month. For tenant `acme` over the last 30 days the total is 290 across 3 orders: `BUILDING` is 140 (2 orders), `AUTOMOBILE` is 150 (1 order). The order from 40 days ago is 80 and shows up in the last 90 days, not the last 30. The 500 order belongs to tenant `other` and is invisible to `acme` because of the policy.

## The result cache

`ResultCache` is a dict in the process. The key is `cache_key`. On a hit I return the stored rows and SQL with `cached=True`. I do not scan again. `force=True` always scans and replaces the entry. A different tenant is a different key.

This cache dies with the process. I did not put it in Redis. Grouping still happens in DuckDB. I do not pull the order rows into pandas and aggregate there.

## Asking from code

`list_metrics` and `list_dimensions` read the catalog. They do not touch the database.

`ask` takes a `QueryObject` or a dict. A dict goes through `query_from_dict`, which has the same allow-list as the object. A `sql` field is rejected. `ask` then calls `ResultCache.run`. The connection is an argument I pass in. It is not part of the result.

`explain` compiles and returns a short description plus the SQL. It does not need a connection and it does not run the statement.

## The page

`uv run grizzly` serves http://127.0.0.1:8765. The handler builds a `QueryObject` from the form and calls `ask`. There is no SQL box.

The form has four views. A single number has no dimensions. A time series groups `order_date` with `date_trunc`. A breakdown groups the chosen dimension and orders by the first metric, descending. A table groups the checked dimensions. The tenant box becomes the `tenant_id` extra, which is both the cache key and the bound parameter.

Relative time keeps using `current_date`. Fixed dates become an absolute `TimeRange`. The end date is not included. DuckDB connections are not safe to use from several threads at once, so the handler holds a lock around `ask`.

The HTML shows the row count, whether the result was cached, the runtime of a fresh scan, the chart or the number, the table, and the SQL. Quotes in the SQL are escaped so the page can show a `<` from the time predicate.

## What I left out

Chart plugins, scheduled reports, Celery, accounts, and a dialect for every warehouse. Pandas is not on the scan path. TPC-H is not part of the test suite. The tests lock the shop numbers and the SQL text instead.
