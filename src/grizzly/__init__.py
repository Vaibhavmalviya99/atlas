"""Grizzly domain kernel.

Step 1 exposes the catalog, the versioned question, and cache identity.
Compilation and execution arrive in later steps.
"""

from grizzly.cachekey import cache_key
from grizzly.catalog import Catalog, load_catalog
from grizzly.errors import CatalogError, GrainError, GrizzlyError, QueryValidationError
from grizzly.query import (
    Filter,
    OrderBy,
    QueryObject,
    TimeRange,
    query_from_dict,
    validate_query,
)

__version__ = "0.1.0"

__all__ = [
    "GrizzlyError",
    "Catalog",
    "CatalogError",
    "Filter",
    "GrainError",
    "OrderBy",
    "QueryObject",
    "QueryValidationError",
    "TimeRange",
    "cache_key",
    "load_catalog",
    "query_from_dict",
    "validate_query",
]
