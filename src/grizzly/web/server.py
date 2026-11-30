"""One local page. It builds a question and never takes a SQL string."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import duckdb

from grizzly.ask import ask
from grizzly.cache import ResultCache
from grizzly.errors import GrizzlyError
from grizzly.execute import open_shop
from grizzly.query import LIST_OPERATORS, Filter, OrderBy, QueryObject, TimeRange
from grizzly.web.render import Form, render


class App:
    def __init__(self, examples: Path) -> None:
        self.catalog, self.connection = open_shop(
            examples / "shop.yaml",
            examples / "shop.sql",
        )
        self.cache = ResultCache()
        self.lock = threading.Lock()


def find_examples() -> Path:
    cwd = Path.cwd() / "examples"
    if (cwd / "shop.yaml").is_file():
        return cwd
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "examples"
        if (candidate / "shop.yaml").is_file():
            return candidate
    raise FileNotFoundError("Could not find examples/shop.yaml. Start from the repo root.")


def parse_form(query: str) -> Form:
    parsed = parse_qs(query, keep_blank_values=True)
    if query == "":
        return Form()

    def one(name: str, default: str = "") -> str:
        values = parsed.get(name)
        if not values:
            return default
        return values[-1]

    return Form(
        view=one("view", "number"),
        metrics=tuple(parsed.get("metric", ())),
        range_mode=one("range_mode", "relative"),
        range_name=one("range", "last_30_days"),
        start=one("start"),
        end=one("end"),
        tenant=one("tenant", "acme"),
        grain=one("grain", "month"),
        breakdown=one("breakdown", "segment"),
        table_dimensions=tuple(parsed.get("group", ())),
        filter_dimension=one("filter_dimension"),
        filter_operator=one("filter_operator", "eq"),
        filter_value=one("filter_value"),
        limit=one("limit"),
        force=one("force") == "1",
    )


def question_from_form(form: Form) -> QueryObject:
    """Turn the page's fields into a question. There is no SQL field."""
    if form.view not in {"number", "series", "breakdown", "table"}:
        raise GrizzlyError(f"Unknown view '{form.view}'.")
    filters = _filters(form)
    limit = _limit(form.limit)
    shared: dict[str, Any] = {
        "version": 1,
        "metrics": form.metrics,
        "filters": filters,
        "time_range": _time_range(form),
        "extras": (("tenant_id", form.tenant),),
        "limit": limit,
        "force": form.force,
        "force_nonce": "refresh" if form.force else None,
    }
    if form.view == "number":
        return QueryObject(**shared)
    if form.view == "series":
        return QueryObject(
            **shared,
            dimensions=("order_date",),
            time_dimension="order_date",
            time_grain=form.grain,
            order_by=(OrderBy("order_date", False),),
        )
    if form.view == "breakdown":
        return QueryObject(
            **shared,
            dimensions=(form.breakdown,),
            order_by=(OrderBy(form.metrics[0], True),) if form.metrics else (),
        )
    order_by = (OrderBy(form.table_dimensions[0], False),) if form.table_dimensions else ()
    return QueryObject(**shared, dimensions=form.table_dimensions, order_by=order_by)


def serve(
    host: str = "127.0.0.1",
    port: int = 8765,
    examples: Path | None = None,
) -> ThreadingHTTPServer:
    app = App(examples or find_examples())

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parts = urlsplit(self.path)
            if parts.path != "/":
                self._send(404, "Not found.")
                return
            form = parse_form(parts.query)
            try:
                question = question_from_form(form)
                with app.lock:
                    result = ask(app.catalog, app.connection, question, app.cache)
            except (GrizzlyError, duckdb.Error) as exc:
                page = render(app.catalog, form, error=str(exc))
                self._send(400, page)
                return
            self._send(200, render(app.catalog, form, result=result))

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send(self, status: int, body: str) -> None:
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Open the shop page.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = serve(args.host, args.port)
    url = f"http://{args.host}:{server.server_address[1]}"
    print(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


def _time_range(form: Form) -> TimeRange:
    if form.range_mode == "relative":
        return TimeRange(
            dimension="order_date",
            mode="relative",
            expression=form.range_name,
        )
    if form.range_mode != "absolute":
        raise GrizzlyError(f"Unknown time range '{form.range_mode}'.")
    start = form.start.strip()
    end = form.end.strip()
    if not start or not end:
        raise GrizzlyError("A fixed range needs a start and an end.")
    return TimeRange(dimension="order_date", mode="absolute", start=start, end=end)


def _filters(form: Form) -> tuple[Filter, ...]:
    if not form.filter_dimension:
        return ()
    raw = form.filter_value.strip()
    if not raw:
        raise GrizzlyError("Filter needs a value.")
    if form.filter_operator in LIST_OPERATORS:
        values = tuple(part.strip() for part in raw.split(",") if part.strip())
        return (Filter(form.filter_dimension, form.filter_operator, values),)
    return (Filter(form.filter_dimension, form.filter_operator, raw),)


def _limit(raw: str) -> int | None:
    text = raw.strip()
    if not text:
        return None
    if not text.isdigit():
        raise GrizzlyError("Limit has to be a whole number.")
    return int(text)
