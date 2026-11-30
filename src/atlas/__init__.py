"""Atlas domain kernel.

Step 1 exposes the catalog, the versioned question, and cache identity.
Compilation and execution arrive in later steps.
"""

from atlas.cachekey import cache_key
from atlas.catalog import Catalog, load_catalog
from atlas.errors import AtlasError, CatalogError, GrainError, QueryValidationError
from atlas.query import (
    Filter,
    OrderBy,
    QueryObject,
    TimeRange,
    query_from_dict,
    validate_query,
)

__version__ = "0.1.0"

__all__ = [
    "AtlasError",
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
