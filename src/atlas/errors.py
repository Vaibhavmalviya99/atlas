"""Failures a caller can catch without parsing message text."""


class AtlasError(Exception):
    """Base error for catalog and query failures."""


class CatalogError(AtlasError):
    """The semantic catalog itself is invalid."""


class QueryValidationError(AtlasError):
    """A question does not match the catalog contract."""


class GrainError(QueryValidationError):
    """A dimension is outside a metric's declared grain."""
