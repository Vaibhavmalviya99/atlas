# Data analyst open source: what to copy

Research date: 30 November 2026. Star counts are from the GitHub API on that day. The repository studied in source is [apache/superset](https://github.com/apache/superset) at `e35877a` (30 November 2026). The benchmark ran locally on an Apple M5, 10 cores, 16 GB RAM, macOS 26.5.2, Python 3.9.6, DuckDB 1.3.2, pandas 2.3.3.

## The winner

**Apache Superset is the most-starred open-source data analyst project, at 75,748 stars.**

It is a data exploration and business intelligence application: connect a SQL database, define datasets and metrics, build charts, and publish dashboards. GitHub's `data-analysis` topic lists 84,511 public repositories. Sorted by stars, Superset is first.

A few better-known repositories have more stars and do a different job. They were left out of the winner call on purpose.

| Repository | Stars | Why it is not the winner |
| --- | ---: | --- |
| d3/d3 | 114,056 | Visualization grammar. A chart library, not an analyst product. |
| grafana/grafana | 78,342 | Observability. Metrics, logs, and traces. |
| apache/echarts | 67,834 | Chart library. Superset itself renders many charts with ECharts. |
| scikit-learn/scikit-learn | 68,388 | Machine learning library. Tagged `data-analysis`, used to train models. |
| sansan0/TrendRadar | 63,969 | Opinion and trend monitor for public web sources. |
| K-Dense-AI/scientific-agent-skills | 59,005 | Skill pack that turns a coding agent into a science assistant. |

## The field around it

Stars below are the analyst-relevant neighbors, grouped by the job they do.

| Repository | Stars | Last push | Job |
| --- | ---: | --- | --- |
| apache/superset | 75,748 | 2026-11-30 | Exploration, SQL Lab, charts, dashboards, semantic layer, MCP |
| metabase/metabase | 50,675 | 2026-11-30 | Self-serve BI for people who do not write SQL |
| pandas-dev/pandas | 50,671 | 2026-11-30 | Dataframe library. The analyst's in-memory scratchpad |
| streamlit/streamlit | 46,564 | 2026-11-30 | Python framework for data apps and dashboards |
| duckdb/duckdb | 43,508 | 2026-11-30 | In-process analytical database |
| ClickHouse/ClickHouse | 51,253 | 2026-11-30 | Server OLAP database |
| getredash/redash | 28,914 | 2026-11-25 | SQL-first dashboards |
| OtterMind/Chat2DB | 28,376 | 2026-11-11 | Local-first SQL client with an AI query assistant |
| dataease/dataease | 24,757 | 2026-11-30 | Open-source BI suite aimed at Tableau |
| sinaptik-ai/pandas-ai | 23,969 | 2025-10-28 | Chat with a dataframe or a database |
| vanna-ai/vanna | 23,784 | 2026-02-02 | Text-to-SQL by retrieving schema and example queries. Archived 29 March 2026 |
| eosphoros-ai/DB-GPT | 20,347 | 2026-11-30 | Multi-agent data application framework |
| Canner/WrenAI | 18,437 | 2026-11-30 | Governed text-to-SQL on an open semantic layer |
| dataease/SQLBot | 7,228 | 2026-11-27 | Conversational text-to-SQL with RAG |
| lightdash/lightdash | 6,261 | 2026-11-30 | BI on top of a dbt semantic layer, with an agent angle |

Two clusters matter for a new product. The first is the classical workbench: Superset, Metabase, Redash, DataEase. The second is the conversational analyst: pandas-ai, Vanna, DB-GPT, WrenAI, SQLBot. Superset is starting to grow into the second cluster. Version 6 added an opt-in MCP service, and the current `master` has a real semantic-layer subsystem (`superset/semantic_layers/`). The conversational repos are an order of magnitude smaller, and the two most starred ones have stalled: pandas-ai has not been pushed since October 2025, and Vanna is archived.

## What Superset actually is

From the README and the administrator architecture page, a running Superset is four processes:

1. **The application.** A Flask server, a REST API, and a React frontend. A user opens a chart. That builds a query. The query runs on the warehouse. The result is drawn as a chart.
2. **A metadata database.** PostgreSQL or MySQL in production. It stores users, dataset definitions, charts, dashboards, and logs. It is not the warehouse.
3. **A cache.** Usually Redis. It stores query results so the second load of a chart does not hit the warehouse, and it brokers background jobs.
4. **A worker and a scheduler.** Usually Celery. Alerts, emailed reports, thumbnail screenshots, and async queries live here.

The warehouse is someone else's database. Superset ships SQLAlchemy dialects for dozens of engines, including PostgreSQL, Snowflake, BigQuery, ClickHouse, and DuckDB. The application is a thin compiler and a chart shell over that engine.

That split is the most important architectural fact in the repository. Superset does not own the scan. It owns the question, the metric, the permission, the cache, and the picture.

## The core, from the source

The path from a click to a number is short and worth copying almost line for line in spirit.

### 1. The client builds a query object, not a SQL string

`superset/common/query_object.py` says the query objects are constructed on the client. A `QueryObject` is a structured question:

- metrics (a saved name, or an ad-hoc aggregate, or a SQL expression)
- columns (the group-by dimensions)
- filters, a time range, a time grain
- order, row limit, series limit
- post-processing steps that run after SQL (pivot, resample, contribution)

`QueryContext` wraps one or more of those objects with the datasource, the saved chart, and the result format. A dashboard chart is a list of these contexts. A single chart often issues more than one query: the main series, a total for "percent of total", annotation layers.

Old field names are still accepted (`groupby` became `columns`, `granularity_sqla` became `granularity`). Ten years of saved charts are a constraint. A new project should version this object on day one so it does not accumulate that kind of alias list.

### 2. The cache key is the logical question

`QueryObject.cache_key` hashes the query dict, then applies rules that are easy to get wrong:

- A relative range such as "last 7 days" is part of the key. The resolved timestamps are not, so the same chart keeps one cache entry as the clock moves.
- If the caller passed only absolute bounds, those bounds stay in the key, because they are the only thing that distinguishes one range from another.
- `force` and `cache_timeout` are left out. They control whether to read the cache, not what the result means.
- Extra keys that come from Jinja template parameters are sorted, so the hash does not depend on set iteration order.
- A per-refresh nonce lets a forced reload compute once. The follow-up request that paints the chart reads the fresh entry. The nonce is not part of the result key, so ordinary loads stay warm.

`QueryContextProcessor` records phase timings around planning, cache lookup, and execution. The cache read fails open: a broken cache degrades to running the query.

A small Python check of those rules, using the same inclusion logic, passed three cases: a relative range ignores shifted resolved bounds, a different filter changes the key, and absolute bounds change the key when no relative range is set.

### 3. The dataset compiles the object into SQL

`SqlaTable` in `superset/connectors/sqla/models.py` is the dataset. It is a physical table or a virtual dataset (a saved SQL query used as a subquery). Columns and metrics hang off it.

`adhoc_metric_to_sqla` is the heart of the compiler:

- A simple metric is an aggregate function over one column (`SUM`, `COUNT`, `AVG`, plus a few engine-specific functions).
- A SQL metric is a stored expression, run through the Jinja template processor, then checked by the SQL parser before it is embedded.
- The engine spec, not the chart, knows how to write a time grain. The same "month" means different SQL on Postgres, ClickHouse, and BigQuery.
- Row-level security filters are rendered into the query. They are not a prompt instruction and they are not a pandas mask after the fact.
- A "top 10 series" chart runs a prequery, then restricts the main query to those groups.

The result comes back as a pandas `DataFrame`. Post-processing runs on that frame. This is the correct place for pandas: the frame has tens or hundreds of rows, because the warehouse already aggregated.

Virtual datasets, certified metrics, and column metadata are the lightweight semantic layer the README describes. Change the metric expression once and every chart that names it recompiles.

### 4. A semantic view is now a sibling of a dataset

`superset/semantic_layers/mapper.py` maps a `QueryObject` onto a `SemanticQuery`: metrics, dimensions, filters, time grain, order, and a group limit. A provider executes that query and returns one dataframe. The mapper refuses selections that were saved in an older identity format and asks the user to reselect the fields.

The execution module (`semantic_layers/execution.py`) keeps the provider behind a host-owned policy: who is asking, which install this cache belongs to, and how the provider is allowed to run. The chart code does not learn each vendor's query language.

This is new relative to the original Airbnb-era design, and it is the direction the project is paying for. The dataset-centric model got Superset to 75,000 stars. The semantic model is how they expect agents to ask questions without guessing joins.

### 5. The agent is a client of the same API

`superset/mcp_service/README.md` exposes dashboards, charts, datasets, and metadata over the Model Context Protocol. An agent creates charts and runs queries by calling Superset. It does not open its own connection to the warehouse and write unrestricted SQL. The same datasets, permissions, and cache apply.

That is the right boundary. The agent is another frontend.

### What the core is, in one pass

```
chart form
  -> QueryObject
    -> cache key
      -> hit: return the stored frame
      -> miss: compile metric + dimension + filter + RLS into SQL
        -> engine runs the scan
          -> small DataFrame
            -> pandas post-processing
              -> JSON for the chart
```

Security, dialect differences, and cache identity sit in the compiler. The expensive work sits in the engine. The chart never sees the fact table.

## How the other cores differ

These are the designs worth setting next to Superset. Superset was read from source. The others are from their public repositories and documentation, at the star counts above.

| Project | Core bet | What an answer is |
| --- | --- | --- |
| Superset | A query object compiled over a dataset or a semantic view, then cached | A chart whose SQL is determined by saved metrics |
| Metabase | A visual query (MBQL) compiled to SQL, aimed at people who do not write SQL | A saved question. Row-level security and the heavier semantic layer sit in the paid edition |
| Redash | The SQL text is the question | A query with parameters and a visualization |
| pandas | A labeled table in memory, with alignment and group-by | A notebook cell. Excellent under a few million rows, the wrong place to scan a warehouse |
| DuckDB | Vectorized columnar execution inside the process | SQL over Parquet, CSV, or a local file, with no server |
| pandas-ai | The model writes pandas or SQL and that code is executed | A chat reply. Fast to demonstrate. The metric is whatever the model invented this turn. Development has stalled |
| Vanna | Retrieve schema text and past question-SQL pairs, then generate SQL | A query grounded in examples. Accuracy depends on retrieval. The repository is archived |
| WrenAI | A semantic model (metrics, relationships, synonyms) is written first. Text-to-SQL is only allowed to use it | A governed query. The model can be wrong about wording and still right about the metric |
| DB-GPT | Several agents (an analyst, a schema specialist) cooperate inside a workflow | A checked query. More control, more machinery |
| Lightdash | Metrics already live in dbt. The BI tool and the agent read that layer | An answer that matches what the warehouse team already defined |

The failed or stalled conversational tools share one bet: the model can see the schema and will write a good query. The tools that are still moving share a different bet: someone writes the metric down, and the model is only allowed to choose among those metrics.

Superset spent a decade on the first half of that second bet (datasets, saved metrics, permissions, cache) and is now bolting on the agent. WrenAI started from the semantic model and is smaller because it does not carry a full chart platform. A new project can take the semantic boundary from WrenAI and the query-object-plus-cache path from Superset, and skip both codebases' bulk.

## Benchmarks

Superset does not ship an OLAP benchmark. Its own CI is a large Python unit suite plus a frontend build, and it needs a metadata database. That suite was not run here. Installing the full application (Flask, Postgres, Redis, Celery, a webpack build) would measure packaging, not the analytical core.

What was tested is the contract that core is built around: analytical SQL of the shape `SqlaTable` compiles, on the standard decision-support benchmark, plus the pandas path Superset uses only after aggregation.

### TPC-H SF1 on DuckDB

TPC-H scale factor 1. Generated with DuckDB's `tpch` extension (`CALL dbgen(sf=1)`) in **4.7 seconds**. Official answers are the `tpch_answers()` rows for scale factor 1.0.

| Table | Rows |
| --- | ---: |
| lineitem | 6,001,215 |
| orders | 1,500,000 |
| customer | 150,000 |
| part | 200,000 |
| partsupp | 800,000 |
| supplier | 10,000 |
| nation | 25 |
| region | 5 |

All **22 of 22** queries matched the published SF1 answers. Numeric values matched within a relative tolerance of 1e-8. The only differences before normalization were CHAR padding (leading or trailing spaces on comment columns) and date formatting. Query 6, a single revenue figure, matched exactly: `123141078.2283`. Query 22's seven country-code rows matched the published customer counts and account balances exactly.

| | Pass 1 | Pass 2 (warm) |
| --- | ---: | ---: |
| All 22 queries | 337 ms | 305 ms |

Median time of the two passes, slowest first:

| Query | Median ms | What it represents |
| --- | ---: | --- |
| Q13 | 34.6 | Customer order-count distribution, a large join and group |
| Q9 | 32.3 | Product-type profit by nation and year, the classic heavy join |
| Q21 | 29.8 | Suppliers who kept a customer waiting, nested existence checks |
| Q10 | 25.6 | Top returned customers |
| Q1 | 23.4 | Pricing summary over almost the whole lineitem table |
| Q6 | 3.8 | One filtered sum. The shape of a KPI card |

The whole TPC-H suite at this scale is a third of a second once the data is loaded. A data analyst product on a laptop does not need a distributed warehouse to feel instant, as long as the scan stays inside an analytical engine.

### Chart queries in the shape Superset compiles

Eight queries a dashboard would actually send: one saved metric expression `SUM(l_extendedprice * (1 - l_discount))`, group-by, a date filter, an order, and a limit. Same metric expression reused by every chart, which is the dataset-metric rule.

Warm run (pass 2):

| Chart | ms | Rows returned |
| --- | ---: | ---: |
| KPI, revenue in 1995 | 2.9 | 1 |
| Monthly revenue, 1994–1996 | 6.5 | 36 |
| Ship mode breakdown, 1995 | 5.9 | 7 |
| Return flag by status | 11.4 | 4 |
| Top 20 customers in the BUILDING segment | 12.5 | 20 |
| Priority mix with a share of total | 17.6 | 5 |
| Top 10 nations, four-table join | 20.2 | 10 |
| Revenue by region and year | 35.0 | 35 |
| **Dashboard, eight charts** | **112** | |

A process-local result cache, the same idea as Superset's Redis data cache, served the same eight frames in **0.0003 ms**. The second view of a dashboard should be a memory read. Superset's implementation also has to serialize JSON and paint React, which this loop does not include. The SQL itself is already cheap enough that a cache miss across a whole dashboard is about a tenth of a second at this scale.

A two-chart check confirmed the semantic-metric rule: both charts embedded the same `SUM(l_extendedprice * (1 - l_discount))` expression, and their totals agreed.

### The pandas path, which is the wrong place to scan

The same questions were then answered the way a notebook or pandas-ai answers them: pull the detail columns into a DataFrame, then group.

Loading 6,001,215 lineitem rows (ship date, price, discount, ship mode, return flag, status, quantity) took **397 ms** and **1,198 MB**.

| Question | SQL (warm) | pandas, after the frame is in memory | pandas including the 397 ms load |
| --- | ---: | ---: | ---: |
| KPI, 1995 revenue | 2.9 ms | 62 ms | 460 ms |
| Monthly revenue | 6.5 ms | 206 ms | 604 ms |
| Return flag by status | 11.4 ms | 560 ms | 957 ms |

The top-10-nations chart is the join case. DuckDB joined four tables, filtered to 1995, grouped, and limited in **20 ms**, returning 10 rows. Building the already-filtered joined frame for pandas took **72 ms**, and the group-by on top of it took another **20 ms**. The SQL pushed the filter and the aggregation down together. The pandas version could only be that close because the extract had already thrown away every other year.

This is the quantitative reason Superset aggregates in the engine and only then hands a small frame to pandas. A conversational tool that pulls the fact table into a dataframe, or that lets a model `read_csv` the raw extract, will be slower and will hit memory walls as soon as the table leaves laptop scale. The 1.2 GB frame was seven columns of one fact table at TPC-H SF1, which is a small warehouse.

## Learnings to build with

These are the decisions the research and the timings support. They are the brief for the data analyst project.

### 1. Own the question. Rent the scan.

The product stores metrics, dimensions, filters, charts, and permissions. DuckDB runs local files and Parquet. A warehouse adapter runs the same compiled SQL when the data is not local. The application process should never hold the fact table.

The first engine is DuckDB. The benchmark is the reason: TPC-H SF1 in 305 ms, a KPI in 3 ms, no server to operate. ClickHouse, Postgres, and Snowflake can be later dialects, the way Superset's engine spec isolates time-grain SQL.

### 2. A metric is a named expression, written before anyone asks a question.

Every chart in the benchmark used one revenue expression. That is Superset's dataset metric and WrenAI's semantic model, and it is the piece pandas-ai and archived Vanna do not have.

A metric needs a name, a SQL expression, a grain (which dimensions it is legal to group by), a format, and a one-line description with the synonyms an analyst would actually say. Relationships between tables are written down too. The compiler refuses a group-by that the grain does not allow.

Changing the expression once changes every chart and every agent answer that names it.

### 3. The agent may only call the compiler.

The agent tools are `list_metrics`, `list_dimensions`, `ask`, and `explain`. `ask` fills a query object: metric names, dimension names, filters, a time range, a limit. The compiler turns that into SQL. The agent sees the SQL and the result. It does not get a raw connection, and it does not get to invent a join that is not in the model.

This is Superset's MCP boundary plus WrenAI's constraint. It is also why row-level security has to be applied in the compiler, as `SqlaTable` does, so a prompt cannot talk the model out of it.

### 4. Cache the logical question.

Use Superset's cache-key rules from the start:

- Hash the metric names, dimensions, filters, and the relative time range.
- Leave the resolved timestamps out of the key when the range is relative.
- Leave "force refresh" out of the key. A nonce makes a forced reload compute once.
- Sort any unordered extra parameters before hashing.

At SF1 the uncached dashboard was 112 ms and the cached one was a memory read. Cache still matters because a real warehouse is slower than DuckDB on a laptop, and because ten people opening the same Monday dashboard should not run the scan ten times.

### 5. pandas is a post-processor.

Pivot, percent of total, and resampling run on the aggregated frame. They do not run on the extract. The timings are the argument: a monthly chart was 6.5 ms in SQL and 206 ms in pandas after a 397 ms, 1.2 GB load. Superset already works this way. Several of the conversational libraries do not.

### 6. Show the SQL next to the number.

Trust in this domain is the ability to read the query. Superset's SQL Lab and its chart "view query" action exist because analysts will not accept a black box. Every answer in the new product should carry the compiled SQL, the metric version, the row count, and the runtime. If the agent and the chart disagree, the SQL is the referee.

### 7. Version the query object, and keep the chart list small.

Superset's `QueryObject` still accepts field names from early versions, and the semantic layer has to reject saved selections whose identity format expired. Start with an explicit version field.

Ship a handful of charts that cover analyst work: one KPI, a time series, a breakdown bar, a table, a top-N. Superset's plugin gallery is a decade of visualization work and is not the hard part. The hard part is the compiler, the metric catalog, and the agent boundary. ECharts or a small Vega-Lite wrapper is enough for the picture.

### 8. Do not start from the Superset codebase.

Superset is the right teacher and the wrong skeleton. It is a Flask and React platform with a metadata migration history, a Celery deployment, and engine dialects for databases we will not support. The useful core is a few ideas, and they fit in a small service:

```
files or warehouse
  -> semantic catalog (metrics, dimensions, joins, synonyms)
    -> query object (versioned)
      -> SQL compiler (DuckDB dialect first)
        -> engine
          -> result cache
            -> chart spec
```

The agent sits beside the chart editor. Both call the compiler. Neither talks to the engine directly.

### A first version that would prove the design

One local DuckDB file. A YAML semantic model with about five metrics on a real table the user already has (orders, events, or a CSV drop). A query object with metrics, dimensions, filters, time range, and limit. A compiler. A page with a question box, the compiled SQL, and three chart types. An agent that can only fill the query object from the catalog. A cache keyed the way Superset keys it. A test suite that includes:

- the cache-key cases already checked above
- a metric used by two charts, with equal totals
- a grain violation that the compiler rejects
- a row-level filter that still appears in the SQL when the question tries to drop it
- TPC-H SF1, or a smaller fixed dataset, as a regression bench so chart SQL cannot quietly get slower

That is small enough to build, and it is the part of Superset, WrenAI, and DuckDB that the star counts and the timings say is worth owning.

## What this note does not claim

- Superset's Python unit tests and frontend tests were not executed. They need the full application.
- The chart timings are DuckDB running SQL of the shape Superset compiles. They do not include Flask, row-level security rendering, JSON serialization, or browser paint. Those add overhead on top of a scan that, at this scale, is already under 40 ms per chart.
- Peer projects other than Superset were compared from their public descriptions and star counts, not from a full source read.
- Stars measure attention. Metabase is easier for a non-SQL user. DuckDB is the better engine. WrenAI has the cleaner agent boundary. Superset is the project that combined exploration, a metric layer, and a chart platform long enough to become the default open-source answer, which is why its core is the one to study.
