# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Versioning policy

The public contract covered by Semantic Versioning is:

- the command-line interface: options, arguments, defaults, and exit codes;
- the machine-readable output: the `--details` report and `--schema-diff` formats;
- the Python API exported in `jsonl_diff.__all__`.

Private submodules (`jsonl_diff._*`) and the human-readable summary text are
not part of the contract.

While the project is in `0.x`, a release that breaks the contract increments
the **minor** version (`0.3.x` → `0.4.0`); every other release increments the
**patch** version. From `1.0.0` on, breaking changes increment the major
version. Breaking changes are always listed with the **Breaking:** category.

Entry categories: **Added**, **Changed**, **Breaking**, **Deprecated**,
**Removed**, **Fixed**, **Security**, **Docs**, **Tests**.

## [Unreleased]

* **Tests:** Check JSONL self-comparison, record order independence, and invalid input diagnostics with Hypothesis (#92).
* **Changed:** CI no longer runs on macOS: its hosted runners often stay queued long enough to fail the required check. Windows still covers the `spawn` start method.
* **Changed:** Indexing is faster: the per-record loop resolves the configuration and compiled helpers once instead of on every record, and the tolerated duplicate policies (`first`/`last`) now insert in batches — one existence query and one bulk insert per batch instead of one statement per record — with identical results.

## [0.4.0] - 2026-12-17

* **Added:** `--version` prints the installed version and exits; `jsonl_diff.__version__` exposes it to the Python API.
* **Added:** The `--details` report `meta` now records `"format": "jsonl"` or `"json"`, so a report states which input format its line numbers refer to.
* **Added:** `jsonl_diff.__all__` defines the public API surface (`diff`, `main`, result models, enums, exceptions, `DiffConfig`, `__version__`).
* **Added:** Limits guidance: empty inputs, `--where` matching nothing, disk use, and the absence of record-size and memory limits.
* **Changed:** The `--details` report writes change events as bytes, splicing canonical identities and changed values instead of decoding and re-encoding them; report content is unchanged.
* **Changed:** Details report lines end with `\n` on every platform; Windows previously wrote `\r\n`.
* **Breaking:** Importing the module without installing it now raises `PackageNotFoundError`: `__version__` is read from the installed package metadata, so `python -m jsonl_diff` and `python jsonl_diff.py` from a source checkout without installing no longer work; install the package (or run it with `uv run`) first.
* **Fixed:** A `null` single-field identity now reports `identity field ... must not be null for a single-field identity` instead of the misleading `must be a non-null scalar`; objects and arrays remain valid identities.
* **Docs:** Correct the `schema_change` ordering, the "physical line" wording, the context-entry validation claim, and the field-diff reread disk-use wording; remove unreproducible performance figures; align README development commands with CI; document `main(argv)`, the file-like object protocol, per-OS installation, the `spawn` entry-point guard, and the `--schema-diff` output example; reduce README duplication; note `"-"` is CLI-only; clarify the `--where` decimal/`to_string()` wording, the multiprocessing start method, the v0.3.3 temporary-disk note, and `--details` to an invalid target (exit 2).
* **Docs:** Warn that no timeout, authentication, or decompressed-size limit applies to URL sources; download and validate untrusted URLs first.
* **Docs:** The README Documentation table lists every guide.
* **Tests:** Pin the `.zip` rejection for JSONL and `--format json` inputs.
* **Added:** `Development Status :: 4 - Beta` classifier and a `Documentation` project URL (#38).
* **Docs:** Publish the documentation site at <https://rmoralespp.github.io/jsonl-diff/>, built from `docs/` with Zensical (`doc` dependency group, `zensical.toml`) and deployed to GitHub Pages on release; add Home, Installation, CLI reference, and Changelog pages (#38).
* **Docs:** Slim the README to an overview (install, quick start, Python API, scope, license) linking to the documentation site; the full CLI reference and exit codes move to `docs/cli.md`, the sources and compression table to `docs/architecture.md`, and the troubleshooting table is removed (#38).
* **Added:** The distribution ships a `py.typed` marker (PEP 561), so type checkers use the package annotations; `jsonl_diff` is now a package (`jsonl_diff/__init__.py`) instead of a single-file module, since PEP 561 does not cover single-file modules. Imports are unchanged (#40).
* **Changed:** mypy (non-strict, configured in `pyproject.toml`) runs in CI on the primary Python version alongside Ruff; internal annotations were completed so it passes (#40).
* **Changed:** The source moves to the `src/` layout and the former 2,300-line module is split into private submodules (`_models`, `_values`, `_storage`, `_result`, `_cli`, …) documented under *Code layout* in the architecture docs; `jsonl_diff` re-exports the same public API, so imports are unchanged, and a `__main__.py` keeps `python -m jsonl_diff` working (#46).
* **Changed:** Every GitHub Action in the CI and release workflows is pinned to a full commit SHA with a `# vX.Y.Z` comment, which Dependabot keeps up to date (#34).
* **Added:** OpenSSF Scorecard workflow (weekly, on push to `main`, and on branch-protection changes) publishing results to scorecard.dev and code scanning; README and docs gain an OpenSSF Scorecard badge (#45).
* **Docs:** README and docs gain an OpenSSF Best Practices badge (passing) (#45).
* **Added:** Each GitHub release attaches a Sigstore-signed CycloneDX SBOM (`jsonl_diff-<version>.cdx.json`) of the runtime dependencies resolved from `uv.lock` (#45).
* **Docs:** The changelog follows Keep a Changelog: dated release headings, version comparison links, a **Breaking:** category, and a declared Semantic Versioning policy defining the public contract (CLI, machine-readable output, `__all__` API) and how `0.x` releases bump versions (#42).
* **Docs:** GitHub issue forms for bug reports and feature requests (blank issues disabled; security reports redirected to private reporting) and a pull-request template with the contribution checklist (#36).
* **Docs:** The README documentation list links to the changelog and to GitHub issues for questions and bug reports (#43).
* **Changed:** CI also runs the test suite on Windows and macOS (newest supported Python), where multiprocessing uses `spawn`, and runs weekly on a schedule to catch breakage from new dependency or runner releases (#35).
* **Docs:** Add a `SECURITY.md` policy (supported versions, private vulnerability reporting, response process, scope) and a README *Security* section linking to it (#33).
* **Changed:** The release workflow publishes to PyPI with Trusted Publishing (OIDC) instead of an API token, uploading PEP 740 attestations, and signs the wheel and sdist with Sigstore, attaching them and their `.sigstore.json` bundles to the GitHub release; it is split into least-privilege jobs (build, publish, sign, docs) under a read-only top-level token (#32). The installation guide documents how to verify the signatures.
* **Docs:** Add `CONTRIBUTING.md` (bug reports, development setup, pull-request workflow, and contribution requirements: tests with 100% coverage, Ruff, mypy, docs, changelog), linked from the README (#45).

## [0.3.4] - 2026-11-30

* **Changed:** Update msgspec version to `v0.23.0`

## [0.3.3] - 2026-11-26

* **Changed:** With `format="json"` / `--format json` and field diff, workers stage each record's canonical body while indexing, so patches no longer reparse both arrays or read the sources twice (second pass ~4x faster on 1M records). Temporary disk use grows by about the normalized size of both inputs during `__enter__`, before the result is returned, and a JSON source changed after indexing is no longer detected because it is not reread (#31, [Docs] M7).
* **Changed:** Update test dependencies `coverage` to 7.17.1 and `pytest` to 9.2.0.
* **Changed:** `jsonl-diff --help` now describes every option and the exit codes.
* **Docs:** Document stdin and `file://` sources, the `diff()` parameters, and the `meta` fields (`format` is not recorded); align the README CLI synopsis with actual usage, correct the `ConfigurationError`/`ResourceError` descriptions, and remove duplicated or implementation-level detail.
* **Docs:** Normalize CHANGELOG formatting.
* **Removed:** The dead documentation-site URL and unused Zensical/MkDocs/Sphinx setup; project docs remain in `README.md` and `docs/`.

## [0.3.2] - 2026-10-29

* **Added:** `DiffResult.field_summary()` yields per-path `FieldSummary(path, added, removed, replaced)` totals across modified records, ordered by path to match the details report; requires `field_diff=True` (#29).
* **Fixed:** Reject an empty or whitespace-only `--details` path with exit code `3` instead of completing the comparison without writing the details report.
* **Fixed:** Prevent `--details` from overwriting OLD or NEW supplied as a `file://` URI, including hard-link aliases, by checking filesystem identity and rejecting the output with exit code `3`.
* **Fixed:** Preserve fractional and exponent literals in `--where` / `where=` as `Decimal` and support decimal values in JMESPath numeric functions; `to_number()` does not truncate, `to_string()` keeps member order and ASCII escaping.
* **Fixed:** Follow JMESPath truthiness in `--where` / `where=`; numeric zero values are kept instead of discarding records or misclassifying modifications.
* **Fixed:** Flush field-diff body batches at 8 MiB of canonical content or 2048 records; oversized bodies flush immediately.
* **Fixed:** Report decimal conversion failures while reading as `InputError` (exit code `2`) instead of an uncaught traceback; large representable exponents remain supported.
* **Changed:** Remove unreachable type checks in schema profiling and identity extraction; parsed input only yields JSON types, and non-integer numbers are always `Decimal`. Behavior is unchanged.
* **Tests:** Expand coverage from 97% to 100%.
* **Tests:** Make extreme-exponent regressions independent of the Decimal backend's supported range.

## [0.3.1] - 2026-10-28

* **Added:** `--field-diff` (requires `--details`) and `diff(..., field_diff=True)` add an RFC 6902 `patch` to modified changes and per-path `field_summary` records (`Change.patch`, `FieldChange`, `FieldOperation`).
* **Breaking:** Python API keys return JSON integers as `int` instead of `Decimal`; they compare and hash equal, and details output is unchanged.

## [0.2.3] - 2026-10-27

* **Changed:** Refresh `uv.lock` updating dev/docs dependencies. Runtime dependency constraints are unchanged.
* **Fixed:** Close the input reader when indexing fails mid-stream (e.g. a duplicate key error after the first batch). The open handle kept the staged input locked, so on Windows the temporary workspace could not be removed and `could not remove temporary files` was emitted.

## [0.2.2] - 2026-10-26

* **Added:** Support Python 3.15 in classifiers and CI (lint and coverage).
* **Added:** Document single-pass indexing for summary, schema diff, and details, including querying the details report afterward (README, details format, Python API).
* **Changed:** Require `ijson>=3.6.0`, `py-jsonl==1.5.4`, `jmespath>=1.1.0`, and `msgspec>=0.22.0`. Python 3.15 wheels enable the native `yajl2_c` backend instead of the slower pure-Python fallback.
* **Changed:** Optimize `DiffResult.changes()` with SQLite queries, scanning OLD once for unfiltered iteration and using dedicated queries for operation filters (~1.5x and ~3x faster, respectively, on 1M records). Output and ordering remain unchanged.
* **Changed:** Reduce `--schema-diff` indexing overhead by ~37% with exact-class type lookups, `(parent, name)` field keys, and deferred JSON Pointer construction.
* **Changed:** Measure coverage in parallel indexing workers (`concurrency = ["multiprocessing"]`, `patch = ["subprocess"]`).
* **Fixed:** Reject `--details FILE` with exit code `3` if it matches OLD or NEW, preventing input files from being overwritten.
* **Fixed:** Terminate indexing workers on interruption or startup failure before removing the temporary workspace. Report startup failures as `could not start indexing workers` (exit code `2`) instead of `output failed`.
* **Tests:** Expand coverage from 82% to 98%, adding tests for result lifecycle, cleanup warnings, resource errors, stream staging, ignore paths, `--where` errors, schema flush boundaries, and CLI edge cases.

## [0.2.1] - 2026-10-02

* **Changed:** Speed up incremental JSON array parsing: pass top-level JSON array streams directly to `ijson.items()`, keeping token parsing and item construction in the native `yajl2_c` pipeline, while preserving incremental reads and exact numeric semantics.
* **Changed:** Always index OLD and NEW in parallel worker processes. File-like inputs and stdin are staged in the temporary workspace so workers and error recovery can reopen them.
* **Breaking:** Remove the `--max-temp` CLI option and `max_temp` Python API parameter, including workspace accounting and SQLite page limits.
* **Changed:** Speed up array number normalization.
* **Changed:** Speed up identity extraction with precompiled C-level field lookups while preserving missing-field and null-key behavior.
* **Breaking:** Make `msgspec` a required dependency and the single JSONL decoder and JSON encoder for identities, content, and details, removing optional fallback behavior and recursive Python canonicalization.
* **Breaking:** Require Python 3.10+, matching `msgspec 0.21.1`.
* **Breaking:** Identity and content comparison now preserve parsed numeric representation; for example, `1` and `1.0`, or `1.0` and `1.00`, are different.

## [0.1.5] - 2026-09-29

* **Added:** Allow objects and arrays as identity.
* **Changed:** Use locked uv modes in CI and CD.

## [0.1.4] - 2026-09-24

* **Added:** `--missing-key {error,null}` and `missing_key=` control how missing identity fields are handled. `error` (default) preserves the prior `InputError` behavior. `null` treats missing fields like explicit `null`: allowed for composite identities.
* **Added:** Top-level JSON array input with `--format json` and `format="json"`, parsed incrementally with `ijson` through `py-jsonl.open_stream()`. JSONL remains the default format.

## [0.1.3] - 2026-09-24

* **Added:** Optional `msgspec` accelerator (`pip install jsonl-diff[speedups]`, Python 3.10+) for C-based decoding and canonicalization, speeding up large diffs ~2x end-to-end. Falls back to pure Python with identical results, except that the accelerator rejects integer literals longer than CPython's ~4300-digit limit. Superseded in v0.2.1, where `msgspec` became required.
* **Changed:** Speed up record canonicalization ~4x on large datasets with faster string escaping, serialization, and integral-value hashing. Comparison results and identity/`--details` key notation are unchanged.
* **Changed:** Speed up the disk-backed SQLite index phase with batched inserts, optimized change-summary queries, and tuned connection settings (~4x faster reads). Duplicate detection and results are unchanged.
* **Changed:** Duplicate object property names now follow JSON last-wins semantics instead of raising an error, in both `msgspec` and pure-Python parsers.

## [0.1.2] - 2026-09-23

* **Added:** `--schema-diff` and `schema_diff=True` compare disk-backed observed field profiles, reporting added/removed fields and changes in types, nullability, and requiredness. `--schema-ignore` provides independent RFC 6901 exclusions for schema profiling.
* **Added:** Tolerated duplicate identities are counted per source and exposed as deterministic API and `--details` diagnostics with selected/discarded physical lines and canonical-content equality.
* **Changed:** Tolerated duplicates now produce CLI exit code `1`, even when the selected OLD and NEW records otherwise compare equal.
* **Docs:** Clarify that composite identities may contain `null` components, but uniqueness is always enforced on the complete identity tuple.
* **Changed:** Internal JSON value types now distinguish parser-produced `Decimal` numbers from native Python `int`/`float` values accepted only by numeric canonicalization helpers.
* **Changed:** Compile `--where` expressions once and reuse them during indexing.
* **Fixed:** Trim whitespace from `--key` names and reject empty values correctly.
* **Fixed:** Links to documentation files referenced from the README file.
* **Fixed:** Details JSONL writes ordinary counters, line numbers, keys, and field values without forcing scientific notation.

## [0.1.1] - 2026-09-14

* **Added:** `--where` to filter which records participate in the comparison using a JMESPath expression.
* **Changed:** The tmp SQLite index no longer stores the full canonical content BLOB.
* **Changed:** A `null` value is now accepted for a component of a composite (multi-field) `--key`.
* **Changed:** README synthesized into a quick-start-focused overview; detailed reference material moved to `docs/`.

## [0.1.0] - 2026-09-11

* **Added:** Initial commit (MVP).
* **Added:** README badges.

[Unreleased]: https://github.com/rmoralespp/jsonl-diff/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/rmoralespp/jsonl-diff/compare/v0.3.4...v0.4.0
[0.3.4]: https://github.com/rmoralespp/jsonl-diff/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/rmoralespp/jsonl-diff/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/rmoralespp/jsonl-diff/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/rmoralespp/jsonl-diff/compare/v0.2.3...v0.3.1
[0.2.3]: https://github.com/rmoralespp/jsonl-diff/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/rmoralespp/jsonl-diff/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/rmoralespp/jsonl-diff/compare/v0.1.5...v0.2.1
[0.1.5]: https://github.com/rmoralespp/jsonl-diff/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/rmoralespp/jsonl-diff/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/rmoralespp/jsonl-diff/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/rmoralespp/jsonl-diff/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/rmoralespp/jsonl-diff/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/rmoralespp/jsonl-diff/releases/tag/v0.1.0
