"""HTML for the shop page. One question, four ways to look at the result."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Any

from grizzly.catalog import Catalog
from grizzly.execute import QueryResult
from grizzly.query import OPERATORS, RELATIVE_RANGES


@dataclass(frozen=True)
class Form:
    view: str = "number"
    metrics: tuple[str, ...] = ("revenue", "order_count")
    range_mode: str = "relative"
    range_name: str = "last_30_days"
    start: str = ""
    end: str = ""
    tenant: str = "acme"
    grain: str = "month"
    breakdown: str = "segment"
    table_dimensions: tuple[str, ...] = ("segment",)
    filter_dimension: str = ""
    filter_operator: str = "eq"
    filter_value: str = ""
    limit: str = ""
    force: bool = False


_RANGES = (
    ("today", "Today"),
    ("yesterday", "Yesterday"),
    ("last_7_days", "Last 7 days"),
    ("last_30_days", "Last 30 days"),
    ("last_90_days", "Last 90 days"),
    ("current_month", "This month"),
    ("current_year", "This year"),
    ("previous_month", "Previous month"),
    ("previous_year", "Previous year"),
)

_MODES = (
    ("relative", "Relative"),
    ("absolute", "Fixed dates"),
)

_VIEWS = (
    ("number", "Single number"),
    ("series", "Time series"),
    ("breakdown", "Breakdown"),
    ("table", "Table"),
)


def render(
    catalog: Catalog,
    form: Form,
    result: QueryResult | None = None,
    error: str | None = None,
) -> str:
    grains = catalog.dimension("order_date").time_grains
    body = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Grizzly</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<h1>Grizzly</h1>",
        "<p>Shop orders. The tenant filter always applies. "
        "The rows are in <code>examples/shop.sql</code>. "
        "For acme, the last 30 days add up to 290 across 3 orders.</p>",
        _form(catalog, form, grains),
    ]
    if error:
        body.append(f'<p class="error">{escape(error)}</p>')
    elif result is not None:
        body.append(_status(result))
        if form.view == "number":
            body.append(_numbers(result))
        elif result.rows:
            body.append(_bars(result))
        body.append(_table(result))
        body.append("<h2>SQL</h2>")
        body.append(f"<pre>{escape(result.sql)}</pre>")
    body.append("</body></html>")
    return "\n".join(body)


def _form(catalog: Catalog, form: Form, grains: tuple[str, ...]) -> str:
    metrics = []
    for metric in catalog.metrics:
        checked = " checked" if metric.name in form.metrics else ""
        metrics.append(
            f'<label><input type="checkbox" name="metric" value="{escape(metric.name)}"'
            f"{checked}> {escape(metric.name)}</label>"
        )
    groups = []
    for dimension in catalog.dimensions:
        checked = " checked" if dimension.name in form.table_dimensions else ""
        groups.append(
            f'<label><input type="checkbox" name="group" value="{escape(dimension.name)}"'
            f"{checked}> {escape(dimension.name)}</label>"
        )
    filter_dims = ['<option value="">No filter</option>']
    for dimension in catalog.dimensions:
        filter_dims.append(
            _option(dimension.name, dimension.name, form.filter_dimension)
        )
    return "\n".join(
        [
            '<form method="get">',
            _select("view", "Show", _VIEWS, form.view),
            "<fieldset><legend>Metrics</legend>" + " ".join(metrics) + "</fieldset>",
            "<fieldset><legend>Time</legend>",
            _select("range_mode", "Kind", _MODES, form.range_mode),
            _select("range", "Relative range", _RANGES, form.range_name),
            _labeled("start", "From", form.start, "date"),
            _labeled("end", "To", form.end, "date"),
            "<p>Fixed dates use From and To. To is not included.</p>",
            "</fieldset>",
            _labeled("tenant", "Tenant", form.tenant),
            _select("grain", "Time grain", tuple((grain, grain) for grain in grains), form.grain),
            _select(
                "breakdown",
                "Breakdown",
                tuple((item.name, item.name) for item in catalog.dimensions),
                form.breakdown,
            ),
            "<fieldset><legend>Table groups</legend>" + " ".join(groups) + "</fieldset>",
            "<fieldset><legend>Filter</legend>",
            f'<select name="filter_dimension">{"".join(filter_dims)}</select>',
            _select(
                "filter_operator",
                "Operator",
                tuple((item, item) for item in sorted(OPERATORS)),
                form.filter_operator,
                bare=True,
            ),
            _labeled("filter_value", "Value", form.filter_value),
            "</fieldset>",
            _labeled("limit", "Limit", form.limit),
            f'<label><input type="checkbox" name="force" value="1"'
            f'{" checked" if form.force else ""}> Run again</label>',
            '<button type="submit">Show</button>',
            "</form>",
        ]
    )


def _numbers(result: QueryResult) -> str:
    if not result.rows:
        return "<p>No rows.</p>"
    blocks = []
    for name, value in zip(result.columns, result.rows[0], strict=True):
        blocks.append(
            f'<p data-metric="{escape(name)}"><span>{escape(name)}</span>'
            f"<strong>{escape(_cell(value))}</strong></p>"
        )
    return '<div class="numbers">' + "".join(blocks) + "</div>"


def _bars(result: QueryResult) -> str:
    label_at = 0
    value_at = 1 if len(result.columns) > 1 else 0
    values = [result.rows[index][value_at] for index in range(len(result.rows))]
    peak = max((_plain(value) for value in values), default=0)
    peak = peak or 1
    rows = []
    for row in result.rows:
        width = max(_plain(row[value_at]), 0) / peak * 100
        rows.append(
            "<div>"
            f"<span>{escape(_cell(row[label_at]))}</span>"
            f'<div class="track"><div class="fill" style="width: {width:.4f}%"></div></div>'
            f"<span>{escape(_cell(row[value_at]))}</span>"
            "</div>"
        )
    heading = escape(result.columns[value_at])
    return f'<h2>{heading}</h2><div class="bars">' + "".join(rows) + "</div>"


def _table(result: QueryResult) -> str:
    head = "".join(f"<th>{escape(name)}</th>" for name in result.columns)
    body = []
    for row in result.rows:
        cells = []
        for name, value in zip(result.columns, row, strict=True):
            cells.append(
                f'<td data-col="{escape(name)}">{escape(_cell(value))}</td>'
            )
        body.append("<tr>" + "".join(cells) + "</tr>")
    return "<table><thead><tr>" + head + "</tr></thead><tbody>" + "".join(body) + "</tbody></table>"


def _status(result: QueryResult) -> str:
    where = "from the cache" if result.cached else f"ran now, {result.runtime_ms:.1f} ms"
    noun = "row" if result.row_count == 1 else "rows"
    return f'<p class="status">{result.row_count} {noun}, {where}</p>'


def _select(
    name: str,
    label: str,
    options: tuple[tuple[str, str], ...],
    selected: str,
    bare: bool = False,
) -> str:
    rendered = "".join(_option(value, text, selected) for value, text in options)
    control = f'<select name="{escape(name)}">{rendered}</select>'
    if bare:
        return control
    return f"<label>{escape(label)} {control}</label>"


def _option(value: str, text: str, selected: str) -> str:
    mark = " selected" if value == selected else ""
    return f'<option value="{escape(value)}"{mark}>{escape(text)}</option>'


def _labeled(name: str, label: str, value: str, kind: str = "text") -> str:
    return (
        f'<label>{escape(label)} '
        f'<input type="{escape(kind)}" name="{escape(name)}" value="{escape(value)}"></label>'
    )


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "quantize"):
        text = format(value, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text
    if isinstance(value, float):
        return format(value, "f").rstrip("0").rstrip(".")
    if hasattr(value, "isoformat"):
        return value.isoformat().replace("T00:00:00", "")
    return str(value)


def _plain(value: Any) -> float:
    if value is None:
        return 0
    return float(value)


_CSS = """
body { font: 16px/1.45 system-ui, sans-serif; margin: 2rem auto; max-width: 52rem;
       padding: 0 1rem; color: #222; }
form { display: grid; gap: 0.75rem; margin: 1.5rem 0; }
fieldset { border: 1px solid #ccc; }
label { display: inline-block; margin-right: 0.75rem; }
.numbers { display: flex; gap: 2rem; }
.numbers strong { display: block; font-size: 2rem; }
.bars div { display: grid; grid-template-columns: 8rem 1fr 5rem; gap: 0.5rem;
            align-items: center; margin: 0.25rem 0; }
.track { background: #eee; height: 0.75rem; }
.fill { background: #333; height: 100%; }
table { border-collapse: collapse; width: 100%; margin-top: 1rem; }
th, td { text-align: left; padding: 0.3rem 0.5rem; border-bottom: 1px solid #ddd; }
pre { overflow: auto; background: #f6f6f6; padding: 1rem; }
.error { color: #9f1239; }
code { font-size: 0.95em; }
"""

# Imported for the form. Kept here so a typo in the catalog ranges fails loudly.
assert set(dict(_RANGES)) == RELATIVE_RANGES
