# Limits

[← Back to README](../README.md)

What `jsonl-diff` does not bound, and what to expect at the edges: empty
inputs, filters that match nothing, unwritable report targets, very large
identities, and disk use. There is no explicit size limit on records,
identities, or inputs in `jsonl_diff.py`; the practical limits are disk
space and the SQLite index.

## Empty inputs and filters that match nothing

- **Empty inputs (0 records).** The code contains no minimum-record check,
  so two empty inputs compare successfully: every count is `0` and the CLI
  exits with code `0`. An empty OLD against a non-empty NEW reports every
  NEW record as `added` (and vice versa for `deleted`).
- **`--where` matching nothing.** Filtered-out records do not participate in
  the comparison at all: they cannot trigger duplicates, do not profile the
  schema, and do not count. If the filter matches nothing on either side,
  the result is the same all-zero summary as for empty inputs (exit code
  `0`).

## `--details` to a directory or unwritable path

If `--details` points to a directory or a location that cannot be written,
the report write fails with exit code `2` after indexing
(`ERROR: output failed (<ExceptionType>)`; `IsADirectoryError` for a
directory). The target is only checked for aliasing with OLD/NEW before the
run, not for writability. See [Troubleshooting](troubleshooting.md).

## Very large identities

There is no explicit limit on identity size. Identities are stored as
canonical bytes in the SQLite index, so a very large identity field (for
example a huge object or array used as a key) grows the index and the
comparison work proportionally. Identity fields must be top-level JSON
values; nested identity paths are not supported.

## Disk use

The comparison is disk-backed. As a rule of thumb, allow free space for
approximately:

> index + staged inputs + field-diff bodies

- **Index.** One SQLite database per input during parallel indexing, merged
  into a final `index.sqlite3`. The index stores the typed canonical
  identity, original line, content length, and SHA-256 digest per selected
  record (not the full canonical content, except for modified records with
  field diff). During the merge, the growing final database coexists with
  the two worker databases, so peak workspace usage can be approximately
  twice the final index size (see
  [Parallel indexing](parallel-indexing.md#temporary-storage)).
- **Staged inputs.** File-like objects and stdin are copied in full into the
  temporary workspace (their encoded size), so stream inputs need that much
  extra disk. Local paths and URLs are not staged.
- **Field-diff bodies.** With `--field-diff`, the canonical bodies of
  modified records are stored in a temporary table (JSONL sources are
  re-read after indexing; `--format json` sources stage each record's body
  while indexing). Bodies are flushed in batches of 2048 records or 8 MiB
  of canonical content, whichever comes first
  (`_INSERT_BATCH = 2048`, `_FIELD_BODY_BATCH_BYTES = 8 * 1024 * 1024`),
  so a single oversized body is flushed immediately rather than buffered.

All temporary files live in a private workspace under the operating-system
temporary directory and are removed when the result context closes (or when
`close()` is called). If cleanup fails, a warning is emitted instead of an
exception (see [Troubleshooting](troubleshooting.md#cleanup-warnings)).

## Memory

There is no explicit RAM limit and no input-size cap: records are parsed
incrementally and the index lives on disk. Memory is bounded in practice by
SQLite's buffers and by the field-diff batching above (at most 2048 bodies
or 8 MiB of canonical content buffered before a flush). A single record must
still fit in memory while it is parsed and canonicalized.
