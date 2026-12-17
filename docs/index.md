# jsonl-diff

**Compare large JSONL, NDJSON, and top-level JSON arrays by record
identity—not by line position—without loading either complete dataset into
memory. Strict, deterministic, and disk-backed.**

[![PyPI](https://img.shields.io/pypi/v/jsonl-diff?style=flat-square&color=0A7BBB)](https://pypi.org/project/jsonl-diff/)
[![Python](https://img.shields.io/pypi/pyversions/jsonl-diff?style=flat-square)](https://pypi.org/project/jsonl-diff/)
[![CI](https://img.shields.io/github/actions/workflow/status/rmoralespp/jsonl-diff/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/rmoralespp/jsonl-diff/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/codecov/c/github/rmoralespp/jsonl-diff?style=flat-square)](https://codecov.io/gh/rmoralespp/jsonl-diff)
[![License](https://img.shields.io/github/license/rmoralespp/jsonl-diff?style=flat-square)](https://github.com/rmoralespp/jsonl-diff/blob/main/LICENSE)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/rmoralespp/jsonl-diff?style=flat-square&label=OpenSSF%20Scorecard)](https://scorecard.dev/viewer/?uri=github.com/rmoralespp/jsonl-diff)
[![OpenSSF Best Practices](https://img.shields.io/cii/level/18278?style=flat-square&label=OpenSSF%20Best%20Practices)](https://www.bestpractices.dev/projects/18278)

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

## Quick start

```bash
pip install jsonl-diff
```

!!! note
    Requires **Python 3.10+**. See [Installation](installation.md) for uv,
    Windows, and upgrade instructions.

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

Property order and record order do not affect the result. The same comparison
from Python:

```python
from jsonl_diff import diff


def main():
    with diff("old.jsonl", "new.jsonl", key=("id",)) as result:
        print(result.summary)


if __name__ == "__main__":
    main()
```

The complete [CLI reference](cli.md) covers every option, common workflows, and
exit codes.

## Guides

| Guide                                             | Covers                                                |
|---------------------------------------------------|-------------------------------------------------------|
| [Installation](installation.md)                   | Requirements, install, upgrade, and license           |
| [Command-line interface](cli.md)                  | Options, common workflows, and exit codes             |
| [Comparison semantics](comparison-semantics.md)   | Identity, duplicates, filtering, and comparison rules |
| [Details format](details-format.md)               | JSONL report contract                                 |
| [Architecture](architecture.md)                   | SQLite index, temporary storage, cleanup, and sources |
| [Parallel indexing](parallel-indexing.md)         | Workers, recovery, and application entry points       |
| [Python API](python-api.md)                       | Signature, models, iterators, and errors              |

## License

Released under the
[MIT License](https://github.com/rmoralespp/jsonl-diff/blob/main/LICENSE).
