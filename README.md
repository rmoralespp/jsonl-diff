<div align="center">

# jsonl-diff

Compare large JSONL, NDJSON, and top-level JSON arrays by record identity—not
by line position—without loading either complete dataset into memory. Strict,
deterministic, and disk-backed.

[![PyPI](https://img.shields.io/pypi/v/jsonl-diff?style=flat-square&color=0A7BBB)](https://pypi.org/project/jsonl-diff/)
[![Python](https://img.shields.io/pypi/pyversions/jsonl-diff?style=flat-square)](https://pypi.org/project/jsonl-diff/)
[![CI](https://img.shields.io/github/actions/workflow/status/rmoralespp/jsonl-diff/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/rmoralespp/jsonl-diff/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/codecov/c/github/rmoralespp/jsonl-diff?style=flat-square)](https://codecov.io/gh/rmoralespp/jsonl-diff)
[![License](https://img.shields.io/github/license/rmoralespp/jsonl-diff?style=flat-square)](https://github.com/rmoralespp/jsonl-diff/blob/main/LICENSE)

[Install](#install) · [Quick start](#quick-start) · [CLI](#cli) ·
[Python API](#python-api) · [Semantics](#comparison-semantics) ·
[Documentation](#documentation)

</div>

---

`jsonl-diff` reconciles two datasets using one or more top-level identity
fields. It reports what is equal, added, deleted, modified, or duplicated while
preserving the original OLD and NEW locations.

## Core capabilities

- Single or composite top-level identities.
- Incremental JSONL/NDJSON and top-level JSON-array parsing.
- Disk-backed, parallel indexing for large datasets.
- Exact RFC 6901 ignore pointers.
- JMESPath record filtering.
- Configurable duplicate handling: `error`, `first`, or `last`.
- Representation-sensitive numeric comparison.
- Observed-schema drift for fields, types, nullability, and requiredness.
- Deterministic JSONL details output.
- Optional field-level RFC 6902 patches for modified records.
- Local, HTTP/HTTPS, file-like, and compressed sources.
- CLI and Python API backed by the same comparison engine.

## Install

```bash
pip install jsonl-diff
```

Requires **Python 3.10+**.

### Linux and macOS

```bash
python3 -m pip install jsonl-diff
# or, if you use uv:
uv tool install jsonl-diff
```

### Windows

```cmd
py -m pip install jsonl-diff
```

Use the `py` launcher (or `python -m pip`) rather than a bare `pip`, so the
install targets the Python you intend. If `jsonl-diff` is reported as "not
recognized" after installing, the Python `Scripts` directory is not on your
`PATH`; re-run the Python installer with "Add python.exe to PATH" checked, or
add the `Scripts` directory to `PATH` manually.

> **Note:** these are installation instructions per operating system, not a
> statement of CI coverage: the project's CI runs on `ubuntu-latest` only (see
> `.github/workflows/ci.yml`).

### Windows and macOS: protect your entry point

On Windows and macOS the default multiprocessing start method is `spawn`, so
application code that starts a comparison must live behind the
`if __name__ == "__main__":` guard; otherwise each worker process can rerun
your module-level code. The installed `jsonl-diff` command already uses a safe
guard. See [Parallel indexing](docs/parallel-indexing.md#application-entry-points).

## Quick start

Given `old.jsonl`:

```jsonl
{"id":1,"name":"Ada"}
{"id":2,"name":"Grace"}
```

and `new.jsonl`:

```jsonl
{"id":2,"name":"Grace Hopper"}
{"name":"Ada","id":1}
{"id":3,"name":"Linus"}
```

compare by `id`:

```bash
jsonl-diff old.jsonl new.jsonl --key id
```

```text
Records:
  equal:     1
  added:     1
  deleted:   0
  modified:  1
  OLD duplicates:  0
  NEW duplicates:  0
```

Property order and record order do not affect the result.

## CLI

```text
jsonl-diff [-h] --key KEY [--ignore IGNORE] [--where WHERE]
           [--duplicates {error,first,last}] [--missing-key {error,null}]
           [--details FILE] [--field-diff] [--schema-diff]
           [--schema-ignore POINTER] [--quiet] [--format {jsonl,json}]
           old new
```

| Option                    | Purpose                                                               |
|---------------------------|-----------------------------------------------------------------------|
| `old`, `new`              | Local path, `file://` or HTTP/HTTPS URL, or `-` for stdin (not both)  |
| `--key KEY`               | Top-level identity field; repeat or comma-separate for composite keys |
| `--ignore POINTER`        | RFC 6901 field pointer excluded from content comparison               |
| `--where EXPRESSION`      | JMESPath filter evaluated against each record                         |
| `--duplicates POLICY`     | Reject duplicates or retain the `first`/`last` occurrence             |
| `--missing-key POLICY`    | Reject absent identity fields or treat them as `null`                 |
| `--details FILE`          | Write the JSONL change report; must not be the OLD/NEW file           |
| `--field-diff`            | Add RFC 6902 field patches to modified records; requires `--details`  |
| `--schema-diff`           | Compare observed fields, types, nullability, and requiredness         |
| `--schema-ignore POINTER` | Exclude a pointer from observed-schema profiling                      |
| `--format FORMAT`         | Read `jsonl` (default) or one top-level JSON array with `json`        |
| `--quiet`                 | Suppress the human-readable summary                                   |

### Common workflows

**Composite identity**

```bash
jsonl-diff old.jsonl new.jsonl --key country,customerId,type
```

**Ignore volatile fields**

```bash
jsonl-diff old.jsonl new.jsonl \
  --key id \
  --ignore /updated_at \
  --ignore /metadata/request_id
```

**Filter participating records**

```bash
jsonl-diff old.jsonl new.jsonl \
  --key id \
  --where 'deleted_at == `null`'
```

**Allow a missing composite-key component**

```bash
jsonl-diff old.jsonl new.jsonl \
  --key country,customerId \
  --missing-key null
```

**Detect observed-schema drift**

```bash
jsonl-diff old.jsonl new.jsonl \
  --key id \
  --schema-diff \
  --schema-ignore /metadata
```

With `--schema-diff`, the summary gains an `Observed schema:` section. Given
`old.jsonl`:

```jsonl
{"id":1,"name":"Ada","age":36,"nickname":"ada"}
{"id":2,"name":"Grace","age":null,"nickname":"grace"}
```

and `new.jsonl`:

```jsonl
{"id":1,"name":"Ada","age":"36","email":"ada@example.org"}
{"id":2,"name":"Grace","age":85}
{"id":3,"name":"Linus","email":"linus@example.org"}
```

```bash
jsonl-diff old.jsonl new.jsonl --key id --schema-diff
```

```text
Records:
  equal:     0
  added:     1
  deleted:   0
  modified:  2
  OLD duplicates:  0
  NEW duplicates:  0

Observed schema:
  fields added:          1
  fields removed:        1
  type changes:          1
  nullability changes:   1
  requiredness changes:  1
```

Here `/email` is added and `/nickname` is removed; `/age` changes type
(`integer` in OLD vs `integer`/`string` in NEW), nullability (a `null` was
observed in OLD only), and requiredness (present in every OLD record but not
in every NEW record). See
[Comparison semantics](docs/comparison-semantics.md#observed-schema-diff) for
how each dimension is inferred.

**Write a machine-readable change log**

```bash
jsonl-diff old.jsonl new.jsonl \
  --key id \
  --details changes.jsonl \
  --quiet
```

Using the files from the quick start, `changes.jsonl` contains:

```jsonl
{"duplicates":"error","format":"jsonl","ignore":[],"key":["id"],"missing_key":"error","type":"meta","where":null}
{"key":[2],"new_line":1,"old_line":2,"op":"modified","type":"change"}
{"key":[3],"new_line":3,"op":"added","type":"change"}
{"added":1,"deleted":0,"equal":1,"modified":1,"new_duplicates":0,"old_duplicates":0,"type":"summary"}
```

The stream starts with comparison metadata, emits only changed identities in
deterministic order, and finishes with the complete summary. See the
[details format](docs/details-format.md) for duplicate and schema events.

**See which fields changed**

```bash
jsonl-diff old.jsonl new.jsonl \
  --key id \
  --details changes.jsonl \
  --field-diff
```

Modified records gain an RFC 6902 patch (with the OLD value), followed by
per-field totals:

```jsonl
{"key":[2],"new_line":1,"old_line":2,"op":"modified","patch":[{"old":"Grace","op":"replace","path":"/name","value":"Grace Hopper"}],"type":"change"}
{"added":0,"path":"/name","removed":0,"replaced":1,"type":"field_summary"}
```

See [Field-level patches](docs/details-format.md#field-level-patches).

**Get every report from a single indexing pass**

Each invocation indexes both inputs again, so request the reports together and
query the details file afterwards:

```bash
jsonl-diff old.jsonl new.jsonl \
  --key id \
  --schema-diff \
  --details report.jsonl \
  --field-diff

# Later queries read report.jsonl instead of re-indexing the inputs.
jq -c 'select(.type == "change" and .op == "modified")' report.jsonl
```

See [Details format → Querying a report](docs/details-format.md#querying-a-report).

**Read compressed inputs**

```bash
jsonl-diff old.jsonl.xz new.jsonl.gz --key id
```

**Read top-level JSON arrays**

```bash
jsonl-diff old.json new.json --key id --format json
```

### Exit codes

> Exit codes are documented only here (the canonical location).

| Code | Meaning                                                          |
|-----:|------------------------------------------------------------------|
|  `0` | No record, duplicate, or requested schema differences            |
|  `1` | Record differences, tolerated duplicates, or schema changes      |
|  `2` | Input, resource, output, or runtime failure                      |
|  `3` | Invalid configuration or CLI usage (e.g. `--details` is OLD/NEW) |

## Troubleshooting

| Error | Meaning | Action |
|---|---|---|
| `duplicate key … on lines …` | Same identity twice in one source with `--duplicates error` (default) | Fix the input, or keep one occurrence with `--duplicates first` / `last` |
| `source changed during comparison` | A JSONL source changed during the `--field-diff` reread (only JSONL sources with `--field-diff` are re-verified) | Do not modify inputs while comparing; snapshot live feeds first |
| `invalid input (<ExceptionType>)` | Malformed JSON, non-object record, blank line, `NaN`/infinities, or failed fetch | Inspect the reported line or URL and fix the record or fetch |
| `could not …` (e.g. `could not start indexing workers`, `could not build the temporary index`) | `ResourceError`, exit code `2` | Check memory, free disk space, and `TMPDIR` permissions; re-run |
| `could not close temporary database` / `could not remove temporary files` warnings | Cleanup warning, not an error; the result is still valid | Remove leftover `tmp*` files manually if any remain |

Tolerated duplicates still exit with code `1`. A worker failure never produces a partial result: the parent re-indexes sequentially and reproduces the same error (OLD before NEW).

## Python API

```python
from jsonl_diff import ChangeOperation, diff


def main():
    with diff(
            "old.jsonl.gz",
            "new.jsonl.gz",
            key=("country", "customerId"),
            ignore=("/updated_at",),
            where='country == `"ES"`',
            schema_diff=True,
            field_diff=True,
    ) as result:
        print(result.summary)

        for change in result.changes(ChangeOperation.MODIFIED):
            print(change.key, change.old_line, change.new_line)
            for field in change.patch:
                print(" ", field.op, field.path, field.old, field.value)

        for item in result.field_summary():
            print(item.path, item.added, item.removed, item.replaced)

        for change in result.schema_changes():
            print(change.operation, change.path)


if __name__ == "__main__":
    main()
```

`diff()` returns a context-managed, disk-backed `DiffResult`. Entering the
context indexes and validates both sources as read during indexing; only JSONL
sources with `--field-diff` are re-verified afterwards (see Architecture →
Field-diff reread).

Changes, duplicates, schema changes, and field summaries are then iterated
lazily instead of being materialized in memory.

Applications must protect the entry point because indexing uses worker
processes ([Parallel indexing](docs/parallel-indexing.md#application-entry-points)).

The result models (`Summary`, `Change`, `Duplicate`, `SchemaChange`,
`FieldSummary`, …) and the exception hierarchy rooted at `JsonlDiffError`
(`ConfigurationError`, `InputError`, `DuplicateKeyError`, `ResourceError`)
are covered in full in the [Python API reference](docs/python-api.md).

## Comparison semantics

The comparison is intentionally strict: each JSONL line must contain exactly
one valid top-level object, identity is defined by top-level fields, object
member order is ignored while array order is significant, and JSON types and
numeric representations stay distinct (`"1"` is not `1`, `1` is not `1.0`).
Duplicate identities fail unless `first` or `last` is explicitly selected, and
changes are emitted in deterministic canonical-identity order.

`--where` decides which records participate. `--key` defines their identity.
`--ignore` excludes fields from content comparison. `--schema-ignore`
independently excludes fields from observed-schema profiling.

Read [Comparison semantics](docs/comparison-semantics.md) for the full rules:
strict records, duplicate handling, ignore-pointer edge cases, filter order,
schema inference, and numeric behavior.

## Sources and compression

| Source                      |     CLI      |  Python API  |
|-----------------------------|:------------:|:------------:|
| Local path (`str`/`Path`)   |     Yes      |     Yes      |
| `file://` or HTTP/HTTPS URL |     Yes      |     Yes      |
| Standard input (`-`)        |     Yes      |      No      |
| File-like object            |      No      |     Yes      |
| gzip (`.gz`)                |     Yes      |     Yes      |
| bzip2 (`.bz2`)              |     Yes      |     Yes      |
| xz (`.xz`)                  |     Yes      |     Yes      |
| Zstandard (`.zst`)          | Python 3.14+ | Python 3.14+ |
| ZIP archive                 |      No      |      No      |

Source opening and decompression are delegated to `py-jsonl`. File-like inputs
and stdin are staged in the private temporary workspace so both indexing
workers can reopen them. See
[Architecture → Sources and compression](docs/architecture.md#sources-and-compression)
for the full account.

> **Security:** no timeout, authentication, or decompressed-size limit is
> applied to URL sources. Do not point `jsonl-diff` directly at a URL or
> compressed file you do not trust; download and validate it first.

> **Note:** the string `"-"` is CLI-only; in the Python API pass
> `sys.stdin.buffer` (or any binary file-like object).

> **Note:** ZIP (and TAR) archives are not opened: `jsonl-diff` reads through
> `py-jsonl`'s `load()` / `open_stream()`, which handle compression (`.gz`,
> `.bz2`, `.xz`, `.zst` on Python 3.14+) but not archives — archives require
> `load_archive()`, which `jsonl-diff` does not use. Passing a `.zip` file
> fails during indexing with `InputError` ("invalid input (...)"). Extract the
> `.jsonl`/`.json` member first.

## Scope

`jsonl-diff` is a dataset reconciliation tool—not a visual or structural JSON
editor. It intentionally does not provide:

- line-position diffs or array element-level patches;
- move or rename detection;
- nested identities or automatic key detection;
- fuzzy matching or numeric tolerances;
- unordered-array comparison;
- declared-schema validation or input repair;
- ZIP, database, or cloud-provider inputs;
- GUI or HTML reports.

## Documentation

| Guide | Covers |
|---|---|
| [Comparison](docs/comparison-semantics.md) | Identity, duplicates, filtering, and comparison rules |
| [Architecture](docs/architecture.md) | SQLite index, temporary storage, cleanup, and sources |
| [Parallel indexing](docs/parallel-indexing.md) | Workers, recovery, and application entry points |
| [Details format](docs/details-format.md) | JSONL report contract |
| [Python API](docs/python-api.md) | Signature, models, iterators, and errors |

## Development

```bash
uv sync --locked --group test --group lint
# Lint
uv run ruff check --quiet --output-format=concise
# Tests (with coverage, as in CI)
uv run pytest tests/ --cov=jsonl_diff --cov-report=xml:coverage.xml
```

These are the commands CI runs (`.github/workflows/ci.yml`); lint and
coverage run only on the newest supported Python in CI, while the other
matrix jobs run plain `uv run pytest tests/`.

## License

Licensed under the terms in [LICENSE](https://github.com/rmoralespp/jsonl-diff/blob/main/LICENSE).
