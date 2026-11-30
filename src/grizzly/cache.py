"""Remember a result so the same question does not scan twice."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from grizzly.cachekey import cache_key
from grizzly.catalog import Catalog
from grizzly.execute import QueryResult, execute_query
from grizzly.query import QueryObject


class ResultCache:
    """Process-local cache. The key is the one ``cache_key`` already builds."""

    def __init__(self) -> None:
        self._items: dict[str, QueryResult] = {}

    def run(self, query: QueryObject, catalog: Catalog, connection: Any) -> QueryResult:
        key = cache_key(query, catalog)
        if not query.force:
            found = self._items.get(key)
            if found is not None:
                return replace(found, cached=True)
        result = execute_query(query, catalog, connection)
        self._items[key] = result
        return result

    def __len__(self) -> int:
        return len(self._items)
