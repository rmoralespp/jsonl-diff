# Installation

## Requirements

- **Python 3.10** or higher.
- Runtime dependencies, installed automatically: `ijson`, `py-jsonl`,
  `jmespath`, and `msgspec`.
- Zstandard (`.zst`) inputs require **Python 3.14+**.

## Install

As a command-line tool, with [uv](https://docs.astral.sh/uv/):

```bash
uv tool install jsonl-diff
```

As a project dependency (CLI and Python API):

```bash
uv add jsonl-diff
# or
python -m pip install jsonl-diff
```

On Windows, use the `py` launcher so the install targets the Python you intend:

```cmd
py -m pip install jsonl-diff
```

If `jsonl-diff` is reported as "not recognized" after installing, the Python
`Scripts` directory is not on your `PATH`; re-run the Python installer with
"Add python.exe to PATH" checked, or add the `Scripts` directory to `PATH`
manually.

## Upgrade

```bash
uv tool upgrade jsonl-diff
# or
python -m pip install --upgrade jsonl-diff
```

## Verify

```bash
jsonl-diff --version
```

```python
import jsonl_diff

print(jsonl_diff.__version__)
```

## Windows and macOS: protect your entry point

On Windows and macOS the default multiprocessing start method is `spawn`, so
application code that starts a comparison must live behind the
`if __name__ == "__main__":` guard; otherwise each worker process can rerun
your module-level code. The installed `jsonl-diff` command already uses a safe
guard. See [Parallel indexing](parallel-indexing.md#application-entry-points).

## Project status

`jsonl-diff` is in **beta** (`Development Status :: 4 - Beta`): it is
feature-complete for its documented scope and covered by tests, but the
public API and the details-report format may still change before 1.0.
Breaking changes are always flagged in the [changelog](changes.md).

## License

`jsonl-diff` is released under the
[MIT License](https://github.com/rmoralespp/jsonl-diff/blob/main/LICENSE).
