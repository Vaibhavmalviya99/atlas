"""Failures a caller can catch without parsing message text."""


class GrizzlyError(Exception):
    """Base error for catalog and query failures."""


class CatalogError(GrizzlyError):
    """The semantic catalog itself is invalid."""


class QueryValidationError(GrizzlyError):
    """A question does not match the catalog contract."""


class GrainError(QueryValidationError):
    """A dimension is outside a metric's declared grain."""
