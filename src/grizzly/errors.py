"""Errors for a bad catalog or a bad question."""


class GrizzlyError(Exception):
    """Base error for catalog and query failures."""


class CatalogError(GrizzlyError):
    """The catalog file is invalid."""


class QueryValidationError(GrizzlyError):
    """A question does not match the catalog."""


class GrainError(QueryValidationError):
    """A dimension is outside a metric's declared grain."""
