# Comparison semantics

[← Back to overview](index.md)

Full rules governing how `jsonl-diff` parses records, defines identity,
filters records, compares content, and orders output. See
[Installation](installation.md) and the [CLI reference](cli.md) for usage.

## Strict JSONL records

- Every physical line must be non-blank, valid JSON containing exactly one top-level object.
- Local paths and binary streams are decoded as UTF-8. Text streams are
  already decoded, while URL response charset handling follows `py-jsonl`
  (defaulting to UTF-8 when no charset is declared).
- Blank lines, malformed JSON, `NaN`, `Infinity`, and `-Infinity` are errors.
- Duplicate object property names within a record follow JSON's last-wins
  semantics: the last occurrence of a repeated name is kept.
- Top-level arrays, strings, numbers, booleans, and `null` are rejected.
- Input errors identify `OLD` or `NEW` and include the line (physical line
  for JSONL; one-based element ordinal for `--format json`) when available.
- Integer literals longer than CPython's `int_max_str_digits` limit (4300
  digits by default) are rejected by the `msgspec` decoder, as are decimal
  conversion failures, including exponents outside the representable range.
  Large representable exponents remain supported.

No normal summary or details output begins until both inputs pass complete
input and duplicate validation.

## Identity and duplicates

Identity fields are top-level object-member names. Each component must exist
and be a JSON value: a string, number, boolean, object, or array. `null` is
allowed only as one component of a composite (multi-field) identity; a
single-field identity may not be `null`, since that would collapse every `null`
record into one identity. Uniqueness is always enforced on the complete
identity tuple, so a tuple of only `null` values can still collide. Nested
identity paths and automatic key detection are not supported.

By default, a record missing a configured identity field aborts the comparison
with `InputError`. Set `missing_key="null"` (`--missing-key null` on the CLI)
to treat a missing field like an explicit `null`, with the same rules: allowed
in composite identities, rejected in single-field identities.

Composite identity field names are sorted lexically before their values are
extracted. Consequently, `key=("b", "a")` and `key=("a", "b")` both produce
keys in `(a, b)` order and match identically. Repeated or empty identity-field
names are configuration errors. On the CLI, `--key` names are trimmed of
surrounding whitespace before this check, so `--key " country , customer "`
is equivalent to `--key country,customer`.

JSON types remain significant: `"1"` is different from `1`, and `true` is
different from `1`. Object member order is ignored recursively, while array
element order is significant. Numeric identity components preserve their
parsed representation, so `1` and `1.0`, `1.0` and `1.00`, or `1000` and
`1e3` identify different records. Parsing may normalize equivalent lexical
spellings; for example, `1` and `1e0` have the same parsed representation and
identify the same record.

Every normalized identity must be unique within OLD and within NEW by default.
The first duplicate aborts the comparison; `DuplicateKeyError` reports the
first occurrence and the repeated line (physical line for JSONL; one-based
element ordinal for `--format json`). Set `duplicates="first"` to keep
the first occurrence or `duplicates="last"` to keep the last occurrence and
its line (physical line for JSONL; one-based element ordinal for
`--format json`). These tolerant policies depend on physical input order.

Tolerated duplicates remain data-quality findings: they do not abort indexing,
but each discarded occurrence is counted separately for OLD and NEW, exposed
through `DiffResult.duplicates()`, and causes CLI exit code `1`. Counts use
additional-occurrence semantics: if one identity occurs three times, one
occurrence is selected and two are counted as duplicates. Duplicate
diagnostics also indicate whether the discarded and selected canonical
contents are equal after applying `--ignore`.

## Ignored object members

Ignore expressions are exact
[RFC 6901 JSON Pointers](https://www.rfc-editor.org/rfc/rfc6901). Escapes such
as `~1` for `/` and `~0` for `~` are supported. An absent path is harmless,
and `/updated_at` does not match `/metadata/updated_at`.

Ignores are applied symmetrically before content canonicalization. A pointer
may remove an entire array-valued object member, but it may not traverse an
array or address an array element; a record where it would is reported as
`InputError`. Ignoring a top-level identity field is a `ConfigurationError`.
Wildcards, JSONPath, and recursive name matching are not supported.

## Filtering with `--where`

`--where` accepts a [JMESPath](https://jmespath.org/) expression, evaluated
against each raw record as it is parsed, before identity extraction, before
`--ignore` removal, and before canonicalization. Only records for which the
expression evaluates to a truthy value participate in the comparison; the
rest are skipped as if they were absent from that source. Skipped records are
never indexed, so they cannot be reported as `added`, `deleted`, or
`modified`, and they never trigger duplicate-key detection or contribute to
duplicate counts.

Truthiness follows JMESPath: only `false`, `null`, `""`, `[]`, and `{}` are
false. Numbers, including `0` and `0.0`, are true.

`--key`, `--where`, and `--ignore` have distinct responsibilities: `--key`
defines identity, `--where` defines which records participate, and `--ignore`
defines which fields are excluded from content comparison once a record has
been selected.

The expression is parsed and validated once, before either input is read; an
invalid expression is a `ConfigurationError` (CLI exit code `3`). `--where` is
applied independently to OLD and to NEW, so a record may be filtered out of one
side and kept on the other, which is reported like any other addition or
deletion.

JSON literals in a JMESPath expression are written between backticks, so a
string value must be quoted twice: `` `"ES"` ``. The bare form `` `ES` `` also
works but is a deprecated JMESPath syntax that raises a
`PendingDeprecationWarning`.

Fractional and exponent literals, including numbers inside array and object
literals, are parsed as `Decimal`, like input values. Numeric functions accept
these values as numbers: `` amount == `0.1` `` matches an input value of `0.1`,
and `to_number()` does not truncate decimal values. Numeric comparisons use
numeric value, not the representation-sensitive rules used for record identity
and content. Decimal arithmetic uses the default `decimal` context (28-digit
precision). `to_string()` serializes decimals as JSON numbers, including inside
arrays and objects, rather than turning them into quoted strings; it preserves
input member order, escapes non-ASCII as `\uXXXX`, leaves ASCII unchanged, and
returns an argument that is already a string unchanged.

## Empty inputs

There is no minimum-record check: two empty inputs compare successfully, every
count `0`, exit code `0`. An empty OLD against a non-empty NEW reports every
NEW record as `added` (and vice versa for `deleted`). A `--where` filter
matching nothing yields the same all-zero summary.

## Observed schema diff

`schema_diff=True` / `--schema-diff` profiles the structure observed in each
filtered source and reports added or removed fields plus changes in types,
nullability, and requiredness. This is data-driven inference, not validation
against a declared schema: the absence of nulls or missing fields only
describes the records read during that comparison.

Profiles use RFC 6901 JSON Pointer paths and traverse nested objects. Arrays
are terminal values; array elements and positional paths are not profiled.
For every field, the profile records parent-object occurrences and how often
the field was present, missing, or explicitly `null`, plus frequencies for the
non-null types `boolean`, `integer`, `number`, `string`, `object`, and `array`.

A field is observed as required when it is present in every occurrence of its
parent object. Nested requiredness is therefore relative to parent-object
occurrences, not to the number of root records. A field is observed as nullable
when at least one explicit `null` occurs. Missing and `null` remain distinct.
Numbers with no fractional value, including `1.0`, are classified as
`integer`; other numbers are `number`.

`--where` runs before profiling, so skipped records do not contribute.
`--ignore` remains specific to content reconciliation and does not hide schema
changes. Repeatable `--schema-ignore POINTER` exclusions apply only to schema
profiling and require `--schema-diff`. Like content ignores, schema ignores may
remove an entire array-valued member but may not traverse an array.

Tolerated duplicate occurrences all contribute to the physical source profile,
including occurrences discarded by `first` or `last`. Consequently, schema
results do not depend on which duplicate occurrence is selected for record
reconciliation. Schema changes cause CLI exit code `1`.

## Canonical content and numbers

Records with the same identity are compared after ignored members are removed:

- JSON object property order is insignificant at every depth.
- Array order is significant.
- Unicode strings are compared by code-point sequence; no Unicode
  normalization is applied.
- Integer tokens are parsed as `int`; tokens containing a fraction or exponent
  are parsed as `Decimal`. Content comparison preserves the resulting numeric
  representation, so `1.0` and `1.00`, `1000` and `1e3`, or `0` and `-0.0`
  are different. Parsing may normalize equivalent lexical spellings, so this
  is representation-sensitive comparison rather than byte-for-byte source
  comparison.
- Arbitrary-precision integers and decimal values are not rounded through
  binary floating point.

Canonical content is reduced to its length and a SHA-256 digest before being
stored; content is considered equal when both match. A length+SHA-256 match
is treated as proof of equality (the same trade-off relied upon by tools such
as `git` and `rsync`); the full canonical bytes are not retained for
comparison. `msgspec` writes `Decimal` values as JSON numbers and preserves
their parsed scale/exponent representation without expanding a large exponent
into a large string of zeroes.

Field-level patches apply the same rules per field; see
[Field-level patches](details-format.md#field-level-patches).

## Determinism

Summary counts do not depend on either source's physical record order.
Changes, including details records, use the stable lexical byte order of each
canonical typed identity. This is a reproducibility guarantee, not numeric,
locale-aware, or human-oriented sorting.
