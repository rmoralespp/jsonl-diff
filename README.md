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
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/rmoralespp/jsonl-diff?style=flat-square&label=OpenSSF%20Scorecard)](https://scorecard.dev/viewer/?uri=github.com/rmoralespp/jsonl-diff)
[![OpenSSF Best Practices](https://img.shields.io/cii/level/18278?style=flat-square&label=OpenSSF%20Best%20Practices)](https://www.bestpractices.dev/projects/18278)

[Install](#install) · [Quick start](#quick-start) · [Python API](#python-api) ·
[Documentation](https://rmoralespp.github.io/jsonl-diff/) · [License](#license)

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

Requires **Python 3.10+**.

```bash
pip install jsonl-diff
```

See [Installation](https://rmoralespp.github.io/jsonl-diff/installation/) for more information.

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

Property order and record order do not affect the result. A few more examples:

```bash
# Composite identity, ignoring a volatile field
jsonl-diff old.jsonl new.jsonl --key country,customerId --ignore /updated_at

# Write a machine-readable JSONL report with field-level patches
jsonl-diff old.jsonl new.jsonl --key id --details changes.jsonl --field-diff

# Compressed inputs and top-level JSON arrays
jsonl-diff old.json.gz new.json.xz --key id --format json
```

Exit code `0` means no differences, `1` differences, `2` an input or runtime failure, and `3` invalid usage. 
See the [CLI reference](https://rmoralespp.github.io/jsonl-diff/cli/) for every option, common workflows, and exit codes.

## Python API

```python
from jsonl_diff import ChangeOperation, diff


def main():
    with diff("old.jsonl", "new.jsonl", key=("id",), field_diff=True) as result:
        print(result.summary)
        for change in result.changes(ChangeOperation.MODIFIED):
            print(change.key, [(field.op, field.path) for field in change.patch])


if __name__ == "__main__":
    main()
```

`diff()` returns a context-managed, disk-backed `DiffResult`. Indexing uses
worker processes, so on Windows and macOS (`spawn` start method) code that
starts a comparison must run behind the `if __name__ == "__main__":` guard
([Parallel indexing](https://rmoralespp.github.io/jsonl-diff/parallel-indexing/#application-entry-points)).
The installed `jsonl-diff` command already does this.

Result models (`Summary`, `Change`, `Duplicate`, `SchemaChange`,
`FieldSummary`, …) and the exception hierarchy rooted at `JsonlDiffError` are
covered in the [Python API reference](https://rmoralespp.github.io/jsonl-diff/python-api/).

## Scope

`jsonl-diff` is a dataset reconciliation tool—not a visual or structural JSON
editor. It intentionally does not provide line-position diffs, move or rename
detection, nested identities, fuzzy matching, unordered-array comparison,
declared-schema validation, or GUI/HTML reports.

## Documentation

Full documentation: **<https://rmoralespp.github.io/jsonl-diff/>**

- [Installation](https://rmoralespp.github.io/jsonl-diff/installation/)
- [Command-line interface](https://rmoralespp.github.io/jsonl-diff/cli/)
- [Comparison semantics](https://rmoralespp.github.io/jsonl-diff/comparison-semantics/)
- [Details format](https://rmoralespp.github.io/jsonl-diff/details-format/)
- [Architecture](https://rmoralespp.github.io/jsonl-diff/architecture/)
- [Parallel indexing](https://rmoralespp.github.io/jsonl-diff/parallel-indexing/)
- [Python API](https://rmoralespp.github.io/jsonl-diff/python-api/)
- [Changelog](https://github.com/rmoralespp/jsonl-diff/blob/main/CHANGELOG.md)
- Questions and bug reports: [GitHub issues](https://github.com/rmoralespp/jsonl-diff/issues)

## Development

See [CONTRIBUTING.md](https://github.com/rmoralespp/jsonl-diff/blob/main/CONTRIBUTING.md)
for how to report bugs, propose changes, and the requirements for pull requests.

```bash
uv sync --locked --group test --group lint --group doc
uv run ruff check --quiet --output-format=concise
uv run mypy
uv run pytest tests/ --cov=jsonl_diff
uv run zensical serve   # preview the documentation site
```

## Security

Report vulnerabilities privately through
[GitHub private vulnerability reporting](https://github.com/rmoralespp/jsonl-diff/security/advisories/new),
not in public issues. See the [Security Policy](https://github.com/rmoralespp/jsonl-diff/blob/main/SECURITY.md).

## License

See the [License File](https://github.com/rmoralespp/jsonl-diff/blob/main/LICENSE).