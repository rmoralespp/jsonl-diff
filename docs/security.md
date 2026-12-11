# Security / Untrusted inputs

[← Back to README](../README.md)

What `jsonl-diff` downloads, decompresses, and trusts when a source is a URL
or a compressed file, and how to handle inputs you do not control.

## What is downloaded and decompressed

- A source given as an HTTP/HTTPS URL is fetched over the network, and a
  compressed source (`.gz`, `.bz2`, `.xz`, `.zst`) is decompressed. Both steps
  are delegated to `py-jsonl` (`jsonl.load` / `jsonl.open_stream`); `jsonl_diff`
  itself performs no download and no decompression.
- A remote source may be fetched more than once: with `--field-diff` on JSONL
  inputs, modified records are re-read from the source after indexing to
  verify it did not change (see
  [Architecture → Field-diff reread](architecture.md#field-diff-reread)).
  File-like objects and stdin are staged once in the private temporary
  workspace instead, so they are not re-downloaded.
- Only the two inputs you name (OLD and NEW) are read. No other network
  access happens during a comparison.

## What is *not* provided

`jsonl_diff` defines no timeout, no authentication, no redirect policy, and
no limit on decompressed size. The only `urllib` use in the module is
`urlsplit`/`urlopen` in the `--details` alias check, which only handles
`file://` URIs; it is not part of input fetching. In particular:

- **No timeout.** A slow or stalled server can keep a comparison waiting
  indefinitely. There is no option to set one.
- **No authentication.** There is no way to pass credentials, tokens, or
  custom headers for a URL source. A URL that requires authentication cannot
  be read directly.
- **No decompressed-size limit.** A small compressed file can expand to a
  very large stream (decompression bomb). The expanded content is staged in
  the temporary workspace and indexed on disk (see [Limits](limits.md)), so a
  hostile input can exhaust disk space.

These are properties of the code as written in `jsonl_diff.py`; the timeout,
redirect, and decompression behavior of the underlying `py-jsonl` fetch is
not documented here because it is delegated to that library.

## Recommendation for untrusted sources

Do not point `jsonl-diff` directly at a URL or compressed file you do not
trust. Instead:

1. Download the file yourself (with a client that lets you set a timeout and
   a size limit).
2. Inspect it before comparing: check its size, decompress it to a local
   file, and confirm the decompressed size is reasonable.
3. Compare the local files.

```bash
curl --max-time 60 --max-filesize 500M -o old.jsonl.gz https://example.invalid/old.jsonl.gz
gzip -dc old.jsonl.gz | wc -c   # check the decompressed size before trusting it
jsonl-diff old.jsonl.gz new.jsonl.gz --key id
```

## Errors from remote sources

Failures while opening or reading a source are mapped by the indexer to
`InputError` (message `invalid input (<ExceptionType>)`, with the source name
and the line when known) and the CLI exits with code `2`. The exact exception
type depends on `py-jsonl`/`urllib` (for example `URLError`/`HTTPError` for
HTTP failures); `jsonl_diff` does not distinguish a 404 from a timeout or a
connection error. See [Troubleshooting](troubleshooting.md) for the full
error catalog.
