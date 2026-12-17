"""Public errors, enums, configuration, and result records."""

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, Optional, Sequence, Tuple, Union

from ._encoding import _canonical_text

JsonIdentityValue = Union[str, Decimal, bool, int, None, list, dict]
IdentityKey = Tuple[JsonIdentityValue, ...]


class JsonlDiffError(Exception):
    """Base exception for jsonl-diff failures."""


class ConfigurationError(JsonlDiffError, ValueError):
    """Raised when comparison options are invalid."""


class InputError(JsonlDiffError):
    """Raised when an input source or record is invalid."""

    def __init__(self, message: str, source: str, line: Optional[int] = None):
        self.source = source
        self.line = line
        location = " in {}".format(source)
        if line is not None:
            location += " at line {}".format(line)
        super().__init__("{}{}".format(message, location))


class DuplicateKeyError(InputError):
    """Raised when an identity occurs more than once in one source."""

    def __init__(self, key: IdentityKey, source: str, lines: Sequence[int]):
        self.key = key
        self.lines = tuple(lines)

        message = "duplicate key {} on lines {}".format(
            _canonical_text(list(key)),
            ", ".join(str(line) for line in lines),
        )
        super().__init__(message, source)


class ResourceError(JsonlDiffError):
    """Raised when the temporary index or its indexing workers cannot be created, accessed, or written."""


class ChangeOperation(str, Enum):
    """A changed record classification."""

    ADDED = "added"
    DELETED = "deleted"
    MODIFIED = "modified"


class DuplicatePolicy(str, Enum):
    """How duplicate identities are handled."""

    ERROR = "error"
    FIRST = "first"
    LAST = "last"


class MissingKeyPolicy(str, Enum):
    """How an absent identity field is handled."""

    ERROR = "error"
    NULL = "null"


class SchemaChangeOperation(str, Enum):
    """An observed schema change classification."""

    FIELD_ADDED = "field_added"
    FIELD_REMOVED = "field_removed"
    TYPES_CHANGED = "types_changed"
    NULLABILITY_CHANGED = "nullability_changed"
    REQUIREDNESS_CHANGED = "requiredness_changed"


class FieldOperation(str, Enum):
    """An RFC 6902 operation kind used by field-level patches."""

    ADD = "add"
    REMOVE = "remove"
    REPLACE = "replace"


@dataclass(frozen=True)
class SourceLocation:
    """A physical source location."""

    source: str
    line: int


@dataclass(frozen=True)
class SchemaFieldProfile:
    """Observed statistics for one object field."""

    path: str
    parent_objects: int
    present: int
    nulls: int
    boolean_count: int
    integer_count: int
    number_count: int
    string_count: int
    object_count: int
    array_count: int

    @property
    def missing(self) -> int:
        """Return the number of parent objects without this field."""
        return self.parent_objects - self.present

    @property
    def nullable(self) -> bool:
        """Return whether an explicit null was observed."""
        return bool(self.nulls)

    @property
    def required(self) -> bool:
        """Return whether the field was present in every observed parent object."""
        return self.present == self.parent_objects

    @property
    def type_counts(self) -> Dict[str, int]:
        """Return observed non-null JSON types and their frequencies."""
        counts = (
            ("boolean", self.boolean_count),
            ("integer", self.integer_count),
            ("number", self.number_count),
            ("string", self.string_count),
            ("object", self.object_count),
            ("array", self.array_count),
        )
        return {name: count for name, count in counts if count}

    @property
    def types(self) -> Tuple[str, ...]:
        """Return observed non-null JSON types in stable order."""
        return tuple(self.type_counts)


@dataclass(frozen=True)
class SchemaChange:
    """One observed field, type, nullability, or requiredness change."""

    operation: SchemaChangeOperation
    path: str
    old: Optional[SchemaFieldProfile]
    new: Optional[SchemaFieldProfile]


@dataclass(frozen=True)
class SchemaSummary:
    """Observed schema change totals."""

    fields_added: int = 0
    fields_removed: int = 0
    types_changed: int = 0
    nullability_changed: int = 0
    requiredness_changed: int = 0

    @property
    def different(self) -> bool:
        """Return whether any observed schema changes were found."""
        return any((
            self.fields_added,
            self.fields_removed,
            self.types_changed,
            self.nullability_changed,
            self.requiredness_changed,
        ))


@dataclass(frozen=True)
class Summary:
    """Comparison totals."""

    equal: int
    added: int
    deleted: int
    modified: int
    old_duplicates: int = 0
    new_duplicates: int = 0
    schema: Optional[SchemaSummary] = None

    @property
    def different(self) -> bool:
        """Return whether any changed records were found."""
        return bool(self.added or self.deleted or self.modified)

    @property
    def has_duplicates(self) -> bool:
        """Return whether either source contained duplicate identities."""
        return bool(self.old_duplicates or self.new_duplicates)

    @property
    def has_schema_changes(self) -> bool:
        """Return whether observed schema changes were found."""
        return self.schema is not None and self.schema.different

    @property
    def has_issues(self) -> bool:
        """Return whether record, duplicate, or observed schema issues were found."""
        return self.different or self.has_duplicates or self.has_schema_changes


@dataclass(frozen=True)
class DiffConfig:
    """Normalized comparison configuration."""

    key: Tuple[str, ...]
    ignore: Tuple[str, ...] = ()
    where: Optional[str] = None
    duplicates: DuplicatePolicy = DuplicatePolicy.ERROR
    where_expression: Any = None
    schema_diff: bool = False
    schema_ignore: Tuple[str, ...] = ()
    format: str = "jsonl"
    missing_key: MissingKeyPolicy = MissingKeyPolicy.ERROR
    field_diff: bool = False


@dataclass(frozen=True)
class FieldChange:
    """
    One RFC 6902 operation between the OLD and NEW versions of a modified record.

    `op` is a `FieldOperation`, and `path` is an RFC 6901 pointer. `old` is
    meaningful for `remove` and `replace`; `value` for `add` and `replace`.
    """

    op: FieldOperation
    path: str
    old: Any = None
    value: Any = None


@dataclass(frozen=True)
class FieldSummary:
    """Field-level operation totals for one RFC 6901 path across modified records."""

    path: str
    added: int
    removed: int
    replaced: int


@dataclass(frozen=True)
class Change:
    """One added, deleted, or modified identity."""

    operation: ChangeOperation
    key: IdentityKey
    old: Optional[SourceLocation]
    new: Optional[SourceLocation]
    # Populated for modified identities only when `field_diff` is enabled.
    patch: Optional[Tuple[FieldChange, ...]] = None

    @property
    def old_line(self) -> Optional[int]:
        """Return the OLD line (physical line for JSONL; one-based element ordinal for --format json), when present."""
        return None if self.old is None else self.old.line

    @property
    def new_line(self) -> Optional[int]:
        """Return the NEW line (physical line for JSONL; one-based element ordinal for --format json), when present."""
        return None if self.new is None else self.new.line


@dataclass(frozen=True)
class Duplicate:
    """One occurrence discarded by a tolerant duplicate policy."""

    key: IdentityKey
    selected: SourceLocation
    discarded: SourceLocation
    content_equal: bool

    @property
    def source(self) -> str:
        """Return the source containing the duplicate identity."""
        return self.selected.source

    @property
    def selected_line(self) -> int:
        """
        Return the line selected by the duplicate policy (physical line
        for JSONL; one-based element ordinal for --format json).
        """
        return self.selected.line

    @property
    def discarded_line(self) -> int:
        """
        Return the line discarded by the duplicate policy (physical line
        for JSONL; one-based element ordinal for --format json).
        """
        return self.discarded.line
