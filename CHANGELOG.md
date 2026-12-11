# Changelog

## Unreleased

* **Changed:** The `--details` report writes change events as bytes, splicing the already-canonical
  identities and changed values instead of decoding and re-encoding them. Report content is
  unchanged; the details phase is faster ([Docs] E4).
* **Changed:** Details report lines now end with `\n` on every platform; Windows previously wrote `\r\n`.
* **Added:** `--version` prints the installed version and exits, and `jsonl_diff.__version__` exposes
  the version to the Python API ([Docs] G1).
* **Added:** The `--details` report `meta` now records `"format": "jsonl"` or `"json"`, so a report
  states which input format its line numbers refer to ([Docs] G6).
* **Added:** `jsonl_diff.__all__` defines the public API surface (`diff`, `main`, result models,
  enums, exceptions, `DiffConfig`, `__version__`); `DiffConfig` is documented in the Python API
  guide ([Docs] G9).
* **Added:** New "Security / Untrusted inputs" guidance for remote sources: no timeout, authentication
  or decompressed-size limit is applied, so untrusted URLs should be downloaded and validated first
  ([Docs] G2).
* **Added:** Troubleshooting guide (`docs/troubleshooting.md`) covering the common `InputError`,
  `ResourceError`, duplicate-key and exit-code failures and what to do about them ([Docs] G3).
* **Added:** "Limits" guidance: empty inputs, `--where` matching nothing, disk use, and the absence
  of record-size and memory limits ([Docs] G5).
* **Added:** Migration guide (`docs/migration.md`) collecting the breaking changes from v0.1.x/0.2.x
  ([Docs] G12).
* **Added:** Documentation index (`docs/index.md`) listing every guide ([Docs] M2).
* **Fixed:** A `null` single-field identity now reports `identity field ... must not be null for a
  single-field identity` instead of the misleading `must be a non-null scalar`; objects and arrays
  remain valid identities ([Docs] E1).
* **Docs:** Correct the `schema_change` ordering to "ordered by RFC 6901 path; for the same path, in
  the fixed order `types_changed`, `nullability_changed`, `requiredness_changed`" ([Docs] E2).
* **Docs:** Replace "physical line" with "line (physical line for JSONL; one-based element ordinal
  for `--format json`)" wherever input positions are described, including `DuplicateKeyError.lines`
  and `Change.old_line`/`new_line` ([Docs] E3).
* **Docs:** Remove unreproducible performance figures; see `docs/benchmarks.md` for the measurement
  methodology that future figures must follow ([Docs] E4).
* **Docs:** Align the README development commands with CI (`uv sync --locked ...`,
  `uv run pytest tests/ --cov=jsonl_diff --cov-report=xml:coverage.xml`) ([Docs] E5).
* **Docs:** Entering the context indexes and validates both sources as read during indexing; only
  JSONL sources with `--field-diff` are re-verified afterwards ([Docs] E6).
* **Docs:** Field-diff reread disk use is roughly the combined canonical size of the OLD and NEW
  bodies of modified records, plus the `(side, identity)` index ([Docs] E7).
* **Docs:** Document `main(argv)` returning an `int`, and that `parser.error()`/`--help` raise
  `SystemExit` (3 and 0) instead of returning ([Docs] G8).
* **Docs:** Specify the file-like object protocol: binary or text, read in 1 MiB chunks, need not be
  seekable, text encoded as UTF-8, read errors raise `InputError` ([Docs] G10).
* **Docs:** Document ZIP/TAR archives as unsupported sources: `jsonl-diff` reads through
  `py-jsonl`'s `load()`/`open_stream()`, which do not open archives; a `.zip` source fails with
  `InputError` ("invalid input (...)") ([Docs] G11).
* **Docs:** Installation notes per operating system (Linux, macOS, Windows), including the
  `if __name__ == "__main__":` guard required by the `spawn` start method ([Docs] G4).
* **Docs:** Add a full `--schema-diff` stdout example showing the `Observed schema:` section
  ([Docs] G7).
* **Docs:** Reduce README duplication: the README keeps summaries and links, each fact lives in its
  canonical document ([Docs] M1).
* **Docs:** Note that the string `"-"` is CLI-only; in the Python API pass `sys.stdin.buffer`
  (or any binary file-like object) ([Docs] M6).
* **Docs:** Failures while entering the result's context clean up the temporary workspace before the
  exception is raised ([Docs] M3).
* **Docs:** `--where` decimal arithmetic uses the default `decimal` context (28-digit precision);
  `to_string()` preserves input member order, escapes non-ASCII as `\uXXXX`, and leaves ASCII
  unchanged ([Docs] M4).
* **Docs:** Clarify the multiprocessing start method wording, stating the default per Python version
  with a reference to the official `multiprocessing` documentation ([Docs] M5).
* **Docs:** `--details` pointing to a directory or an unwritable location fails with exit code 2
  after indexing; the target is only checked for aliasing with OLD/NEW, not for writability
  ([Docs] M8).
* **Tests:** Add tests pinning the `.zip` rejection for JSONL and `--format json` inputs
  ([Docs] G11).

## v0.3.4

* **Changed:** Update msgspec version to `v0.23.0`

## v0.3.3

* **Changed:** With `format="json"` / `--format json` and field diff, workers stage each record's
  canonical body while indexing, so patches no longer reparse both arrays or read the sources twice
  (second pass ~4x faster on 1M records). Temporary disk use grows by about the normalized size
  of both inputs during `__enter__`, before the result is returned, and a JSON source changed after indexing is no
  longer detected because it is not reread (#31, [Docs] M7).
* **Changed:** Update test dependencies `coverage` to 7.17.1 and `pytest` to 9.2.0.
* **Changed:** `jsonl-diff --help` now describes every option and the exit codes.
* **Docs:** Document stdin and `file://` sources, the `diff()` parameters, and the `meta` fields
  (`format` is not recorded); align the README CLI synopsis with the actual usage, correct the
  `ConfigurationError`/`ResourceError` descriptions, and remove duplicated or implementation-level detail.
* **Docs:** Normalize CHANGELOG formatting.
* **Removed:** The dead documentation-site URL and unused Zensical/MkDocs/Sphinx
  setup; project docs remain in `README.md` and `docs/`.

## v0.3.2

* **Added:** `DiffResult.field_summary()` yields per-path
  `FieldSummary(path, added, removed, replaced)` totals across modified
  records, ordered by path to match the details report; requires
  `field_diff=True` (#29).
* **Fixed:** Reject an empty or whitespace-only `--details` path with exit code `3` instead of
  completing the comparison without writing the details report.
* **Fixed:** Prevent `--details` from overwriting OLD or NEW supplied as a `file://` URI, including hard-link
  aliases, by checking filesystem identity and rejecting the output with exit code `3`.
* **Fixed:** Preserve fractional and exponent literals in `--where` / `where=` as `Decimal` and support
  decimal values in JMESPath numeric functions; prevent `to_number()` truncation while retaining `to_string()`
  member order and ASCII escaping.
* **Fixed:** Follow JMESPath truthiness in `--where` / `where=`, keeping numeric zero values instead of
  discarding records or misclassifying modifications as additions or deletions.
* **Fixed:** Flush field-diff body batches when they reach 8 MiB of canonical content or 2048 records,
  avoiding excessive buffering of large modified records; oversized bodies are flushed immediately.
* **Fixed:** Report decimal conversion failures while reading JSONL or JSON arrays as `InputError` with CLI
  exit code `2`, instead of an uncaught traceback; large representable exponents remain supported.
* **Changed:** Remove unreachable type checks in schema profiling and identity extraction; parsed input only
  yields JSON types, and numbers that are not integers are always `Decimal`. Behavior is unchanged.
* **Tests:** Expand coverage from 97% to 100%.
* **Tests:** Make extreme-exponent regressions independent of the Decimal backend's supported range,
  preserving valid inputs and checking decimal reader error handling explicitly.

## v0.3.1

* **Added:** `--field-diff` (requires `--details`) and `diff(..., field_diff=True)`
  add an RFC 6902 `patch` to modified changes and per-path `field_summary`
  records (`Change.patch`, `FieldChange`, `FieldOperation`).
* **Changed (breaking):** Python API keys return JSON integers as `int` instead of `Decimal`; they
  compare and hash equal, and details output is unchanged.

## v0.2.3

* **Changed:** Refresh `uv.lock` updating dev/docs dependencies. Runtime dependency constraints are unchanged.
* **Fixed:** Close the input reader when indexing fails mid-stream (e.g. a duplicate key error after the
  first batch). The open handle kept the staged input locked, so on Windows the temporary workspace could
  not be removed and `could not remove temporary files` was emitted.

## v0.2.2

* **Added:** Support Python 3.15 in classifiers and CI (lint and coverage).
* **Added:** Document single-pass indexing for summary, schema diff, and details, including querying the
  details report afterward (README, details format, Python API).
* **Changed:** Require `ijson>=3.6.0`, `py-jsonl==1.5.4`, `jmespath>=1.1.0`,
  and `msgspec>=0.22.0`. Python 3.15 wheels enable the native `yajl2_c`
  backend instead of the slower pure-Python fallback.
* **Changed:** Optimize `DiffResult.changes()` with SQLite queries, scanning OLD once for unfiltered iteration and using
  dedicated queries for operation filters (~1.5x and ~3x faster, respectively, on 1M records). Output and
  ordering remain unchanged.
* **Changed:** Reduce `--schema-diff` indexing overhead by ~37% with exact-class type lookups, `(parent, name)` field
  keys, and deferred JSON Pointer construction.
* **Changed:** Measure coverage in parallel indexing workers
  (`concurrency = ["multiprocessing"]`, `patch = ["subprocess"]`).
* **Fixed:** Reject `--details FILE` with exit code `3` if it matches OLD or NEW, preventing input files from
  being overwritten.
* **Fixed:** Terminate indexing workers on interruption or startup failure before removing the temporary
  workspace. Report startup failures as `could not start indexing workers` (exit code `2`) instead of `output failed`.
* **Tests:** Expand coverage from 82% to 98%, adding tests for result lifecycle, cleanup warnings, resource
  errors, stream staging, ignore paths, `--where` errors, schema flush boundaries, and CLI edge cases.

## v0.2.1

* **Changed:** Speed up incremental JSON array parsing: pass top-level JSON array streams directly to
  `ijson.items()`, keeping token parsing and item construction in the native `yajl2_c` pipeline, while preserving
  incremental reads and exact numeric semantics.
* **Changed:** Always index OLD and NEW in parallel worker processes. File-like inputs and stdin are staged
  in the temporary workspace so workers and error recovery can reopen them.
* **Removed (breaking):** Remove the `--max-temp` CLI option and `max_temp` Python API parameter, including
  workspace accounting and SQLite page limits.
* **Changed:** Speed up array number normalization.
* **Changed:** Speed up identity extraction with precompiled C-level field lookups while preserving
  missing-field and null-key behavior.
* **Changed (breaking):** Make `msgspec` a required dependency and the single JSONL decoder and JSON encoder
  for identities, content, and details, removing optional fallback behavior and recursive Python
  canonicalization.
* **Changed (breaking):** Require Python 3.10+, matching `msgspec 0.21.1`.
* **Changed (breaking):** Identity and content comparison now preserve parsed numeric representation; for
  example, `1` and `1.0`, or `1.0` and `1.00`, are different.

## v0.1.5

* **Added:** Allow objects and arrays as identity.
* **Changed:** Use locked uv modes in CI and CD.

## v0.1.4

* **Added:** `--missing-key {error,null}` and `missing_key=` control how missing
  identity fields are handled. `error` (default) preserves the prior
  `InputError` behavior. `null` treats missing fields like explicit `null`:
  allowed for composite identities.
* **Added:** Top-level JSON array input with `--format json` and `format="json"`, parsed incrementally with `ijson`
  through `py-jsonl.open_stream()`. JSONL remains the default format.

## v0.1.3

* **Added:** Optional `msgspec` accelerator (`pip install jsonl-diff[speedups]`, Python 3.10+) for C-based decoding and
  canonicalization, speeding up large diffs ~2x end-to-end. Falls back to pure Python with identical
  results, except that the accelerator rejects integer literals longer than CPython's ~4300-digit limit.
  Superseded in v0.2.1, where `msgspec` became required.
* **Changed:** Speed up record canonicalization ~4x on large datasets with faster string escaping,
  serialization, and integral-value hashing. Comparison results and identity/`--details` key notation are
  unchanged.
* **Changed:** Speed up the disk-backed SQLite index phase with batched inserts, optimized change-summary
  queries, tuned connection settings (~4x faster reads). Duplicate detection and results are unchanged.
* **Changed:** Duplicate object property names now follow JSON last-wins semantics instead of raising an
  error, in both `msgspec` and pure-Python parsers.

## v0.1.2

* **Added:** `--schema-diff` and `schema_diff=True` compare disk-backed observed field profiles, reporting added/removed
  fields and changes in types, nullability, and requiredness. `--schema-ignore` provides independent RFC 6901
  exclusions for schema profiling.
* **Added:** Tolerated duplicate identities are counted per source and exposed as deterministic API and
  `--details` diagnostics with selected/discarded physical lines and canonical-content equality.
* **Changed:** Tolerated duplicates now produce CLI exit code `1`, even when the selected OLD and NEW
  records otherwise compare equal.
* **Docs:** Clarify that composite identities may contain `null` components, but uniqueness is always
  enforced on the complete identity tuple.
* **Changed:** Internal JSON value types now distinguish parser-produced `Decimal` numbers from native
  Python `int`/`float` values accepted only by numeric canonicalization helpers.
* **Changed:** Compile `--where` expressions once and reuse them during indexing.
* **Fixed:** Trim whitespace from `--key` names and reject empty values correctly.
* **Fixed:** Links to documentation files referenced from the README file.
* **Fixed:** Details JSONL writes ordinary counters, line numbers, keys, and field values without forcing
  scientific notation.

## v0.1.1

* **Added:** `--where` to filter which records participate in the comparison using a JMESPath expression.
* **Changed:** The tmp SQLite index no longer stores the full canonical content BLOB.
* **Changed:** A `null` value is now accepted for a component of a composite (multi-field) `--key`.
* **Changed:** README synthesized into a quick-start-focused overview; detailed reference material moved to
  `docs/`.

## v0.1.0

* **Added:** Initial commit (MVP).
* **Added:** README badges.
