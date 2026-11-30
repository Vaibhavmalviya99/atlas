from grizzly.cache import ResultCache
from grizzly.execute import execute_query
from grizzly.query import QueryObject, TimeRange
from tests.shop_fixture import shop


class _Counter:
    def __init__(self, connection) -> None:
        self.connection = connection
        self.calls = 0

    def execute(self, sql, params=None):
        self.calls += 1
        if params:
            return self.connection.execute(sql, params)
        return self.connection.execute(sql)


def _question(tenant: str = "acme", force: bool = False) -> QueryObject:
    return QueryObject(
        version=1,
        metrics=("revenue",),
        time_range=TimeRange(
            dimension="order_date",
            mode="relative",
            expression="last_30_days",
        ),
        extras=(("tenant_id", tenant),),
        force=force,
        force_nonce="again" if force else None,
    )


def test_the_same_question_scans_once() -> None:
    catalog, connection = shop()
    counted = _Counter(connection)
    cache = ResultCache()
    question = _question()
    first = cache.run(question, catalog, counted)
    second = cache.run(question, catalog, counted)
    assert counted.calls == 1
    assert first.cached is False
    assert second.cached is True
    assert second.rows == first.rows
    assert second.sql == first.sql
    assert len(cache) == 1


def test_force_runs_again_and_a_different_tenant_is_a_different_key() -> None:
    catalog, connection = shop()
    counted = _Counter(connection)
    cache = ResultCache()
    cache.run(_question(), catalog, counted)
    cache.run(_question(), catalog, counted)
    refreshed = cache.run(_question(force=True), catalog, counted)
    other = cache.run(_question("other"), catalog, counted)
    direct = execute_query(_question("other"), catalog, connection)
    assert counted.calls == 3
    assert refreshed.cached is False
    assert other.cached is False
    assert other.rows == direct.rows
