# Python API reference

[← Back to overview](index.md)

Full reference for `diff()`, `DiffResult`, result models, the exception
hierarchy, and the `main()` command-line entry point. See the
[overview](index.md#quick-start) for a quick-start example.

The public API is annotated and the package ships a `py.typed` marker
([PEP 561](https://peps.python.org/pep-0561/)), so type checkers such as mypy
and pyright use its annotations directly.

## Comparing sources

```python
from jsonl_diff import ChangeOperation, diff

with diff(
        "old.jsonl.gz",
        "new.jsonl.gz",
        key=("country", "customerId"),
        ignore=("/updated_at",),
        where="country == `\"ES\"`",
        duplicates="error",
        schema_diff=True,
        schema_ignore=("/metadata",),
        format="jsonl",
        field_diff=True,
) as result:
    print(result.summary)

    for change in result.changes(ChangeOperation.MODIFIED):
        print(change.key, change.old_line, change.new_line, change.patch)

    for change in result.schema_changes():
        print(change.operation, change.path)
```

The callable signature is:

```python
from typing import Any, Optional, Sequence, Union

from jsonl_diff import DiffResult, DuplicatePolicy, MissingKeyPolicy


def diff(
        old: Any,
        new: Any,
        *,
        key: Union[str, Sequence[str]],
        ignore: Sequence[str] = (),
        where: Optional[str] = None,
        duplicates: Union[str, DuplicatePolicy] = DuplicatePolicy.ERROR,
        missing_key: Union[str, MissingKeyPolicy] = MissingKeyPolicy.ERROR,
        schema_diff: bool = False,
        schema_ignore: Sequence[str] = (),
        format: str = "jsonl",
        field_diff: bool = False,
) -> DiffResult:
    ...
```

Parameters:

- `old`, `new`: path (`str`/`os.PathLike`), `file://` or HTTP/HTTPS URL, or a
  file-like object. A file-like object may be binary or text; it is read in
  1 MiB chunks and need not be seekable. Text is encoded as UTF-8; read
  errors raise `InputError`.
- `key`: identity field name, or a sequence of names for a composite identity.
- `ignore`: RFC 6901 pointers excluded from content comparison.
- `where`: JMESPath expression selecting the participating records.
- `duplicates`: `DuplicatePolicy` or its value; `"error"` (default) rejects
  duplicates, `"first"`/`"last"` keep that occurrence.
- `missing_key`: `MissingKeyPolicy` or its value; `"error"` (default) rejects
  absent identity fields, `"null"` treats them as `null`.
- `schema_diff`: compare observed fields, types, nullability, and requiredness.
- `schema_ignore`: RFC 6901 pointers excluded from schema profiling; requires
  `schema_diff=True`.
- `format`: `"jsonl"` (default) or `"json"` for one top-level array.
- `field_diff`: compute RFC 6902 patches for modified records.

`diff()` creates a comparison session without opening either source. Entering
its context fully reads, indexes, and validates both sources before exposing
the result. `DiffResult.changes()` is then a lazy iterator over the disk-backed
result rather than a list held in memory.

Entering the context indexes OLD and NEW in separate worker processes, so code
that starts a comparison must sit behind an `if __name__ == "__main__":` guard.
See [Parallel indexing → Application entry points](parallel-indexing.md#application-entry-points).

`format="jsonl"` (the default) reads one JSON object per line. Use
`format="json"` for sources containing one top-level JSON array; its elements
are parsed incrementally with `ijson`, and reported locations are one-based
element ordinals instead of physical lines. Both formats support the same
sources.

Using `DiffResult` as a context manager is required: it owns the temporary
resources and removes its private workspace on exit. A result cannot be entered
more than once. Its summary remains available after closing; iterating changes
requires the context to remain open.

All queries inside one context reuse the same index, so `summary`, `changes()`,
`schema_changes()`, `field_summary()`, and `duplicates()` can be called any
number of times without reading the sources again. Prefer one context over
several `diff()` calls, since each new context indexes both sources from
scratch.

## Command-line entry point (`main`)

`main(argv=None) -> int` runs the command-line interface from Python code:

```python
from jsonl_diff import main

raise SystemExit(main(["old.jsonl", "new.jsonl", "--key", "id"]))
```

It returns `0` when no differences were found, `1` when differences,
tolerated duplicates, or schema changes were found, and `2` on input,
resource, or output failure. Invalid usage does not return:
`parser.error()` raises `SystemExit(3)`, and `--help` exits with
`SystemExit(0)`, so callers embedding the CLI must be prepared to catch
`SystemExit`. When `argv` is `None`, the arguments default to `sys.argv[1:]`.

The installed `jsonl-diff` console entry point calls `jsonl_diff:main`, and
the module guard `if __name__ == "__main__": sys.exit(main())` makes
`python -m jsonl_diff` behave the same way.

`--version` prints `jsonl-diff <version>` and exits with code 0. `jsonl_diff.__version__` exposes the same version to the Python API; it is read from the installed package metadata, so importing the module from a source checkout without installing it raises `PackageNotFoundError`.

## Result models

`result.summary` is an immutable `Summary`:

```python
Summary(
    equal=10,
    added=2,
    deleted=1,
    modified=3,
    old_duplicates=2,
    new_duplicates=1,
)
```

It exposes integer fields `equal`, `added`, `deleted`, `modified`,
`old_duplicates`, and `new_duplicates`, plus booleans `different`,
`has_duplicates`, `has_schema_changes`, and `has_issues`, also available
directly as read-only `DiffResult` properties.

With `schema_diff=True`, `Summary.schema` and `result.schema_summary` contain
an immutable `SchemaSummary` with `fields_added`, `fields_removed`,
`types_changed`, `nullability_changed`, and `requiredness_changed`. Without
schema diff they are `None`.

Each item from `result.changes()` is an immutable `Change` with:

- `operation`: a `ChangeOperation` enum value (`ADDED`, `DELETED`, or `MODIFIED`);
- `key`: a typed tuple in normalized identity-field order;
- `old` and `new`: optional `SourceLocation(source, line)` values, where `source`
  is `"OLD"` or `"NEW"`;
- `old_line` and `new_line`: convenience properties returning a one-based
  line (physical line for JSONL; one-based element ordinal for
  `--format json`) or `None`;
- `patch`: field-level changes for modified records with `field_diff=True`,
  otherwise `None`.

For additions, `old`/`old_line` are `None`; for deletions, `new`/`new_line` are
`None`; modifications have both locations. Location sources are labeled `OLD`
and `NEW`.

With `field_diff=True`, modified changes carry `Change.patch`, a tuple of
`FieldChange(op, path, old, value)` where `op` is a `FieldOperation` (`str`
enum: `"add"`, `"remove"`, `"replace"`); otherwise `patch` is `None`. Values
keep their parsed types, so a `Change` with a patch may not be hashable.
Entering the context fails with `InputError` if a JSONL source changed after
indexing; `format="json"` bodies are staged during indexing instead. See
[Field-level patches](details-format.md#field-level-patches).

```python
with diff("old.jsonl", "new.jsonl", key="id", field_diff=True) as result:
    for change in result.changes(ChangeOperation.MODIFIED):
        for field in change.patch:
            print(change.key, field.op, field.path, field.old, field.value)
```

`result.field_summary()` lazily yields immutable `FieldSummary` values, one
per RFC 6901 `path`, with integer `added`, `removed`, and `replaced` counts,
ordered by path like the details report. Totals are computed on first use and
stored in the temporary index, so repeated calls do not recompute patches:

```python
with diff("old.jsonl", "new.jsonl", key="id", field_diff=True) as result:
    for item in result.field_summary():
        print(item.path, item.added, item.removed, item.replaced)
```

Field-summary iteration requires an open result and raises `RuntimeError` when
field diff was not enabled. It is empty when no records were modified.

Pass a `ChangeOperation` to filter without materializing all changes:

```python
with diff("old.jsonl", "new.jsonl", key="id") as result:
    added = result.changes(ChangeOperation.ADDED)
    for change in added:
        print(change.key, change.new_line)
```

With `duplicates="first"` or `"last"`, `result.duplicates()` lazily yields one
immutable `Duplicate` per discarded occurrence, exposing `key`, `source`,
`selected`/`discarded` locations and lines, and `content_equal` (canonical
content equality after ignored fields are removed):

```python
with diff("old.jsonl", "new.jsonl", key="id", duplicates="first") as result:
    for duplicate in result.duplicates():
        print(
            duplicate.source,
            duplicate.key,
            duplicate.selected_line,
            duplicate.discarded_line,
            duplicate.content_equal,
        )
```

Duplicate iteration, like change iteration, requires the context to remain
open. Summary duplicate counts remain available after closing.

`result.schema_changes()` lazily yields immutable `SchemaChange` values ordered
by RFC 6901 path (for the same path: `types_changed`, `nullability_changed`,
`requiredness_changed`), each with a `SchemaChangeOperation`, `path`, and
optional OLD/NEW `SchemaFieldProfile` (`parent_objects`, `present`, `missing`,
`nulls`, `types`, `type_counts`, `nullable`, `required`). Pass an operation to
filter the iterator:

```python
from jsonl_diff import SchemaChangeOperation

with diff("old.jsonl", "new.jsonl", key="id", schema_diff=True) as result:
    for change in result.schema_changes(SchemaChangeOperation.TYPES_CHANGED):
        print(change.path, change.old.types, change.new.types)
```

Schema iteration requires an open result and raises `RuntimeError` when schema
diff was not enabled. Schema summary values remain available after closing.

Key components use the parsed JSON types: integers are `int` and other numbers
`decimal.Decimal` (`7` → `7`, `1.50` → `Decimal("1.50")`). Object member order
is canonicalized, array order is significant, and number representation is
significant for identity: `1` and `1.0` are different records even though they
compare equal in Python.

## Configuration object (`DiffConfig`)

`result.config` is the frozen `DiffConfig` built from the arguments passed to `diff()`, with values normalized as follows:

- `key`: identity field names, sorted lexicographically; repeated or empty names are rejected with `ConfigurationError`.
- `ignore` / `schema_ignore`: RFC 6901 pointers with duplicates removed, in first-seen order.
- `where`: the filter expression as passed; `where_expression` is the compiled JMESPath expression (`None` when no filter was given).
- `duplicates` / `missing_key`: the resolved `DuplicatePolicy` / `MissingKeyPolicy` values.
- `format`: `"jsonl"` (default) or `"json"`.
- `schema_diff`, `field_diff`: booleans as passed.

The object is immutable; a later `diff()` call does not affect a result that is already open.

## API errors

The public error hierarchy starts with `JsonlDiffError`:

- `ConfigurationError`: invalid options (identity fields, ignore pointers,
  `where` expression, `duplicates`, `missing_key`, `format`, or
  `schema_ignore` without `schema_diff`); also a `ValueError`;
- `InputError`: an invalid source or record, or a source changed during a
  field-diff reread; exposes `source` and optional `line`. Ignore pointers
  that traverse an array are reported this way when a record contains one;
- `DuplicateKeyError`: an `InputError` with `key` and the first/repeated
  lines (physical line for JSONL; one-based element ordinal for
  `--format json`) in `lines`;
- `ResourceError`: the temporary index or indexing workers cannot be created,
  accessed, or written.

Failures while entering the result's context clean up the temporary workspace
before the exception is raised.
