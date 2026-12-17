# Disk-backed architecture and temporary files

[← Back to overview](index.md)

How `jsonl-diff` indexes records, bounds memory, uses temporary disk space,
delegates source/compression handling, and how its code is organized.

## SQLite index

Each input is parsed and validated incrementally in a separate worker process.
Every worker writes a private SQLite database under an operating-system
temporary directory. After both workers finish, the parent merges those
databases into the final index used for comparison. See
[Parallel indexing](parallel-indexing.md) for the process lifecycle and error
handling.

The index stores the typed canonical identity, original line, content length,
and SHA-256 digest; the full canonical bytes are not persisted, except for
modified records when field diff is enabled (see
[Field-diff reread](#field-diff-reread)). A uniqueness
constraint detects duplicate identities. When `first` or `last` tolerates a
collision, a second table stores the discarded occurrence's identity, physical
line, canonical length, and digest. SQL joins calculate the summary, and
ordered SQLite cursors drive lazy change and duplicate iteration.

`msgspec` produces both the stored identity bytes and the canonical content
bytes with recursively sorted object keys. Numeric scale and exponent
representation are preserved, so representationally different numeric
identities occupy different index entries.

This architecture bounds memory by the records currently being processed and
database buffers; it does not keep the complete decoded inputs or all changes
in RAM. It does require temporary disk space. The identity, line, length, and
digest index remains until the `DiffResult` is closed, so temporary usage
scales with the number of selected records plus tolerated duplicate
occurrences rather than the combined input size for path and URL sources.
File-like objects and stdin are first copied into the workspace so both workers
and the field-diff reread can reopen them, so those sources temporarily require their full encoded size
in addition to the indexes. Duplicate diagnostics compare stored fingerprints
and do not require retaining or rereading full records. Field diff on
`--format json` input additionally stages normalized records during indexing
(see [Field-diff reread](#field-diff-reread)).

## Observed-schema profile

When `schema_diff=True` / `--schema-diff` is enabled, indexing also builds an
observed-schema profile in the same SQLite workspace. The profile stores one
aggregate row per source and RFC 6901 field path, plus object-occurrence counts
used to distinguish a missing field from an explicit `null`.

Observations are accumulated in memory and flushed to SQLite every 1024
physical lines, so profiling does not write once per field per record. Memory
scales with the distinct paths in the current batch; disk usage scales with
distinct observed paths rather than the number of records. Datasets with
dynamic property names can still create large profiles. Profiling happens
during the original input pass, so it works with stdin, remote, and compressed
sources without rereading.

## Field-diff reread

The index stores fingerprints rather than records, so field diff needs the
modified bodies again after the summary. JSONL sources are reread
sequentially; only modified lines are decoded. Their canonical body (after
`--ignore`) must match the indexed length and digest, otherwise entering the
context fails with `InputError` (`source changed during comparison`). Every
line is still read, compressed sources are decompressed again, and URLs are
downloaded again; staged stdin and file-like inputs use the workspace copy.

With `--format json`, reparsing whole arrays would dominate the run, so each
indexing worker also writes the canonical body of every array item, one per
line, into the workspace (items rejected by `--where` stay as empty lines so
line numbers match the index). The reread then scans those lines without
decoding them, verifies the modified ones against the index, and removes the
staged files before the context is entered. Sources are read only once, so a
JSON source that changes after indexing is not detected; temporary disk use
peaks at roughly the normalized size of both inputs on top of the index.

Verified bodies are stored in a temporary table indexed by side and identity
(roughly the combined canonical size of the OLD and NEW bodies of modified
records, plus the `(side, identity)` index), flushed in batches of at most
2048 bodies or 8 MiB of canonical bytes. A single larger body is flushed on
its own, so this is not a total RAM limit. `changes()` computes each patch
lazily, comparing undecoded members as bytes and decoding only changed values.
The details report shares that traversal but never decodes: changed members,
like identities, are already canonical bytes, so change events are spliced
directly into the output. `field_summary` totals are merged into a table keyed
by path, so dynamic property names spill to disk instead of growing memory.
The totals are built once per result, during the details pass or the first
`DiffResult.field_summary()` call. Without field diff nothing is reread.

## Cleanup

Worker databases are removed after a successful merge or a failed parallel
attempt. The whole private workspace, including staged stream inputs and the
final index, is removed on context-manager exit, explicit `close()`, or a
handled failure during construction. Cleanup failures are emitted as warnings
rather than replacing the primary error.

## Limits

There is no explicit limit on record, identity, or input size; the practical
limits are disk space and the SQLite index. Identities are stored as canonical
bytes, so a very large identity grows the index proportionally. Disk use is
roughly the index plus staged inputs plus field-diff bodies (see above); a
single record must still fit in memory while it is parsed and canonicalized.

## Sources and compression

Source opening and decompression are delegated to
[`py-jsonl`](https://github.com/rmoralespp/jsonl). `--format json` opens the
same decompressed byte stream with `jsonl.open_stream()` and parses top-level
array elements incrementally with `ijson`.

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

The string `"-"` is CLI-only; in the Python API pass `sys.stdin.buffer` (or
any binary file-like object). File-like inputs and stdin are staged in the
private temporary workspace so both indexing workers can reopen them.

!!! warning "Security"
    No timeout, authentication, or decompressed-size limit is applied to URL
    sources. Do not point `jsonl-diff` directly at a URL or compressed file you
    do not trust; download and validate it first.

Zstandard follows `py-jsonl`, which relies on the standard-library zstd support
added in Python 3.14, so `.zst` is unsupported on earlier Python versions.

Compression detection is by file extension, with a magic-number fallback for local paths, and by magic bytes for URLs and binary file-like objects (see the `py-jsonl` documentation); a `.gz` file renamed to `.jsonl` is still detected, and a URL needs no filename extension.

Compression and HTTP transfer do not affect the reported line numbers: they
are decoded physical lines for JSONL and one-based array-element ordinals for
`--format json`.

## Code layout

The distribution uses the `src/` layout. `jsonl_diff/__init__.py` only
re-exports the public API listed in `__all__`; everything else lives in
private submodules, ordered from lowest to highest level:

| Module         | Contents                                                                       |
|----------------|--------------------------------------------------------------------------------|
| `_version`     | `__version__`, read from the installed package metadata.                      |
| `_encoding`    | Shared JSON decoders and the canonical (sorted, exact-number) encoding.        |
| `_models`      | Public errors, enums, `DiffConfig`, and the result dataclasses.                |
| `_values`      | Identities, JSON Pointers, ignore trees, field patches, and schema profiling.  |
| `_where`       | `--where` JMESPath compilation and its custom functions.                       |
| `_storage`     | SQLite queries, batching limits, field counters, and on-disk body staging.     |
| `_sources`     | JSONL and top-level JSON array record readers.                                 |
| `_result`      | `DiffResult`, its indexing workers, configuration validation, and `diff()`.   |
| `_cli`         | Argument parsing, text output, `--details` writing, and `main()`.             |
| `__main__`     | `python -m jsonl_diff`.                                                        |

Imports only flow from higher to lower modules, so there are no import cycles.
Private submodules are not part of the public API and may change in any
release; import from `jsonl_diff` only. `DiffResult` remains the largest unit;
its indexing and change-iteration halves are the natural next split if it
keeps growing.
