# Troubleshooting

[← Back to README](../README.md)

Common errors, what they mean, and what to do. Messages below are quoted
from `jsonl_diff.py`; exit codes are defined once in the
[README](../README.md#exit-codes).

## Duplicate identity: `duplicate key … on lines …`

```
ERROR: duplicate key [2] on lines 1, 4 in OLD
```

A `DuplicateKeyError` (an `InputError`) raised when the same identity occurs
more than once in one source and `--duplicates` is `error` (the default).
The message names the canonical key, the physical lines (JSONL) or one-based
element ordinals (`--format json`) of the first and repeated occurrences, and
the source.

**Action:** either fix the input so each identity is unique, or choose
explicitly which occurrence to keep:

```bash
jsonl-diff old.jsonl new.jsonl --key id --duplicates first   # or: last
```

Tolerated duplicates are counted per source and still make the CLI exit with
code `1`.

## Input changed during comparison: `source changed during comparison`

```
ERROR: source changed during comparison in OLD at line 12
```

An `InputError` raised during the field-diff reread: a JSONL source read
again after indexing no longer matches what was indexed (a record's content
or length changed, or a record disappeared). Only JSONL sources with
`--field-diff` are re-verified; without `--field-diff`, or with
`--format json`, a source that changes after indexing is not detected.

**Action:** do not modify, replace, or truncate either input while a
comparison is running, then re-run. If the input is a live feed, snapshot it
to a local file first.

## Invalid input: `invalid input (<ExceptionType>)`

```
ERROR: invalid input (ValueError) in OLD at line 7
```

An `InputError` wrapping a read or decode failure: malformed JSON, a record
that is not a JSON object (`each record must be a JSON object`), a blank line,
`NaN`/infinities, or a failed HTTP fetch (see [Security](security.md)). The
message names the source and the line when it is known.

**Action:** inspect the reported line (or the reported URL) and fix the
record or the fetch. Malformed input is rejected before any result is
produced.

## Worker or index failures: `could not …`

These are `ResourceError`s; the CLI prints them as `ERROR: …` and exits with
code `2`.

| Message | Likely cause | Action |
|---|---|---|
| `could not start indexing workers` | Worker processes could not be spawned | Check available memory/processes and re-run; a transient failure may succeed on retry |
| `could not create the temporary index` | The temporary workspace could not be created | Check free disk space and `TMPDIR` permissions |
| `could not build the temporary index` | A worker database could not be merged, or the sequential recovery pass hit a database error | Check free disk space; re-run |
| `could not write the temporary index` | The index could not be written (disk full or I/O error) | Free disk space and re-run |
| `could not write the temporary input` | A staged stream/stdin copy or a field-diff body batch could not be written | Free disk space and re-run |
| `could not read the temporary input` | A staged input could not be re-read | Free disk space; the workspace may have been removed externally — re-run |

A worker failure never produces a partial result: the parent discards the
worker databases and re-indexes sequentially, reproducing the same error
with the same message, source, and line (OLD before NEW). If the failure was
transient and does not recur, the comparison can still finish successfully.

## Cleanup warnings

```
UserWarning: could not close temporary database: …
UserWarning: could not remove temporary files: …
```

These are warnings, not errors: the comparison result is still valid, but a
temporary file or database could not be removed. On Windows this can happen
when a staged input is still locked by an open handle (see CHANGELOG v0.2.3).
The exit code is unaffected.

**Action:** check the temporary directory for leftover `tmp*` files and
remove them manually if they remain.

## Exit code 1 is not an error

Exit code `1` means differences were found: changed records, tolerated
duplicates, or schema changes (when `--schema-diff` is on). It does not mean
the comparison failed. To see only whether a comparison succeeded, check for
exit code `2` (input/resource/output failure) or `3` (invalid usage).

## Exit code 2 vs 3

- **Exit 2** — the comparison ran but failed: bad input, unreadable source,
  resource failure, or output failure. Examples: `invalid input (…)`,
  `duplicate key …`, `could not build the temporary index`, and a
  `--details` target that cannot be written (reported as
  `ERROR: output failed (<ExceptionType>)`, for example
  `IsADirectoryError`).
- **Exit 3** — the invocation itself is invalid and is rejected before any
  input is read: `--field-diff` without `--details`, `--schema-ignore`
  without `--schema-diff`, `--details` empty or the same file as OLD/NEW,
  both inputs from stdin, or an invalid `--key`, `--where`, or policy value.
  The CLI prints a usage message and `jsonl-diff: error: …` on stderr.

## Invalid `--details` target

If `--details` points to a directory or an unwritable location, the report
write fails with exit code `2` (`ERROR: output failed (<ExceptionType>)`,
for example `IsADirectoryError` for a directory) after indexing. The target is only checked for aliasing with OLD/NEW before the
run, not for writability — so choose a writable path in an existing
directory.
