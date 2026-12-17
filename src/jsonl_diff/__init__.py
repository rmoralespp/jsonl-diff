"""Strict, disk-backed reconciliation of JSON Lines datasets."""

from types import FunctionType

from ._cli import main  # noqa: F401
from ._models import (  # noqa: F401
    Change,
    ChangeOperation,
    ConfigurationError,
    DiffConfig,
    Duplicate,
    DuplicateKeyError,
    DuplicatePolicy,
    FieldChange,
    FieldOperation,
    FieldSummary,
    IdentityKey,
    InputError,
    JsonIdentityValue,
    JsonlDiffError,
    MissingKeyPolicy,
    ResourceError,
    SchemaChange,
    SchemaChangeOperation,
    SchemaFieldProfile,
    SchemaSummary,
    SourceLocation,
    Summary,
)
from ._result import DiffResult, diff  # noqa: F401
from ._version import __version__  # noqa: F401

__all__ = [
    "Change",
    "ChangeOperation",
    "ConfigurationError",
    "DiffConfig",
    "DiffResult",
    "Duplicate",
    "DuplicateKeyError",
    "DuplicatePolicy",
    "FieldChange",
    "FieldOperation",
    "FieldSummary",
    "IdentityKey",
    "InputError",
    "JsonIdentityValue",
    "JsonlDiffError",
    "MissingKeyPolicy",
    "ResourceError",
    "SchemaChange",
    "SchemaChangeOperation",
    "SchemaFieldProfile",
    "SchemaSummary",
    "SourceLocation",
    "Summary",
    "__version__",
    "diff",
    "main",
]

# Present the public API under its import path in reprs, tracebacks, and pickles.
for _name in __all__:
    _obj = globals()[_name]
    if isinstance(_obj, (type, FunctionType)):
        _obj.__module__ = __name__
del _name, _obj
