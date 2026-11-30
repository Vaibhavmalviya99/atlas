import re
import threading
from datetime import date, timedelta
from decimal import Decimal
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from grizzly.web.server import serve
from tests.shop_fixture import EXAMPLES


def _start():
    server = serve("127.0.0.1", 0, EXAMPLES)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def _stop(server) -> None:
    server.shutdown()
    server.server_close()


def _get(server, **query) -> tuple[int, str]:
    port = server.server_address[1]
    target = f"http://127.0.0.1:{port}/"
    if query:
        target += "?" + urlencode(query, doseq=True)
    try:
        with urlopen(target, timeout=5) as response:
            return response.status, response.read().decode()
    except HTTPError as exc:
        return exc.code, exc.read().decode()


def _column(body: str, name: str) -> list[Decimal]:
    found = re.findall(rf'data-col="{name}">([^<]*)', body)
    return [Decimal(item) for item in found if item]


def test_page_shows_each_view_the_sql_and_a_bad_group() -> None:
    server = _start()
    try:
        status, home = _get(server)
        assert status == 200
        assert "Single number" in home
        assert "Time series" in home
        assert "Breakdown" in home
        assert "Table" in home
        assert _column(home, "revenue") == [Decimal("290")]
        assert "sum(orders.amount * (1 - orders.discount))" in home
        assert "ran now" in home

        status, series = _get(
            server,
            view="series",
            metric="revenue",
            range="last_90_days",
            tenant="acme",
            grain="month",
        )
        assert status == 200
        assert "date_trunc(" in series
        assert "orders.order_date) AS order_date" in series
        assert sum(_column(series, "revenue")) == Decimal("370")
        assert len(_column(series, "revenue")) >= 2

        status, breakdown = _get(
            server,
            view="breakdown",
            metric=["revenue", "order_count"],
            range="last_30_days",
            tenant="acme",
            breakdown="segment",
        )
        assert status == 200
        assert "BUILDING" in breakdown
        assert "AUTOMOBILE" in breakdown
        assert set(_column(breakdown, "revenue")) == {Decimal("140"), Decimal("150")}

        status, table = _get(
            server,
            view="table",
            metric="revenue",
            range="last_30_days",
            tenant="acme",
            group="segment",
        )
        assert status == 200
        assert set(_column(table, "revenue")) == {Decimal("140"), Decimal("150")}

        status, filtered = _get(
            server,
            view="number",
            metric=["revenue", "order_count"],
            range="last_30_days",
            tenant="acme",
            filter_dimension="status",
            filter_operator="eq",
            filter_value="F",
        )
        assert status == 200
        assert _column(filtered, "revenue") == [Decimal("240")]

        status, other = _get(
            server,
            view="number",
            metric="revenue",
            range="last_30_days",
            tenant="other",
        )
        assert status == 200
        assert _column(other, "revenue") == [Decimal("500")]

        status, refused = _get(
            server,
            view="breakdown",
            metric="avg_order_value",
            range="last_30_days",
            tenant="acme",
            breakdown="nation",
        )
        assert status == 400
        assert "outside the grain" in refused
    finally:
        _stop(server)


def test_fixed_dates_change_the_rows_and_the_sql() -> None:
    today = date.today()
    recent_start = (today - timedelta(days=10)).isoformat()
    recent_end = (today + timedelta(days=1)).isoformat()
    older_start = (today - timedelta(days=50)).isoformat()
    older_end = (today - timedelta(days=30)).isoformat()
    server = _start()
    try:
        status, recent = _get(
            server,
            view="number",
            metric="revenue",
            range_mode="absolute",
            start=recent_start,
            end=recent_end,
            tenant="acme",
        )
        assert status == 200
        assert _column(recent, "revenue") == [Decimal("290")]
        assert recent_start in recent
        assert recent_end in recent
        assert "current_date" not in recent

        status, older = _get(
            server,
            view="number",
            metric="revenue",
            range_mode="absolute",
            start=older_start,
            end=older_end,
            tenant="acme",
        )
        assert status == 200
        assert _column(older, "revenue") == [Decimal("80")]
        assert "ran now" in older

        status, missing = _get(
            server,
            view="number",
            metric="revenue",
            range_mode="absolute",
            start=recent_start,
            tenant="acme",
        )
        assert status == 400
        assert "start and an end" in missing
    finally:
        _stop(server)


def test_the_second_request_comes_from_the_cache() -> None:
    server = _start()
    try:
        query = {
            "view": "number",
            "metric": "revenue",
            "range": "last_30_days",
            "tenant": "acme",
        }
        _status, first = _get(server, **query)
        _status, second = _get(server, **query)
        _status, refreshed = _get(server, force="1", **query)
        assert "ran now" in first
        assert "from the cache" not in first
        assert "from the cache" in second
        assert "ran now" in refreshed
    finally:
        _stop(server)
