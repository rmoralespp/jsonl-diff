# Contributing to jsonl-diff

Thanks for your interest in improving `jsonl-diff`. Bug reports, feature
requests, documentation fixes, and pull requests are all welcome. Please use
English in issues, pull requests, and code.

## Reporting bugs and requesting features

- Search the [issue tracker](https://github.com/rmoralespp/jsonl-diff/issues)
  first; the issue may already be reported or discussed.
- Open a [new issue](https://github.com/rmoralespp/jsonl-diff/issues/new) with
  the `jsonl-diff` and Python versions, your operating system, the exact
  command or code you ran, a minimal input that reproduces the problem, and the
  expected and actual output.
- For a feature request, describe the use case and check it fits the
  documented [scope](https://github.com/rmoralespp/jsonl-diff#scope).

**Security vulnerabilities must not be reported in public issues.** Follow the
[Security Policy](SECURITY.md) instead.

## Development setup

The project uses [uv](https://docs.astral.sh/uv/) and supports Python 3.10+.

```bash
git clone https://github.com/rmoralespp/jsonl-diff.git
cd jsonl-diff
uv sync --locked --group test --group lint --group doc
```

## Submitting changes

1. Open an issue first for non-trivial changes, so the approach can be agreed
   before you invest time in it.
2. Fork the repository and create a branch from `main`.
3. Make your change, following the requirements below.
4. Open a pull request against `main` describing what changed and why, and
   reference the issue it resolves (for example, `Closes #123`).

`main` is protected: every change, including the maintainer's, lands through a
pull request that passes CI.

### Requirements for acceptable contributions

- **Tests:** new functionality and bug fixes must come with tests in `tests/`
  that fail without the change. The test suite must keep **100% line and
  branch coverage**.
- **Code style:** the code must pass [Ruff](https://docs.astral.sh/ruff/) and
  [mypy](https://mypy-lang.org/) with the configuration in `pyproject.toml`,
  without new warnings or blanket suppressions.
- **Imports:** `pymport` must report no unused or missing imports.
- **Documentation:** update the documentation in `docs/` and the `README.md`
  when behavior, options, or the public API change.
- **Changelog:** add an entry under *Unreleased* in `CHANGELOG.md`, using the
  **Breaking:** category for any change to the public contract defined in its
  [versioning policy](CHANGELOG.md#versioning-policy).
- **Scope:** keep pull requests focused on a single change.

Run the same checks as CI before pushing:

```bash
uv run ruff check --quiet --output-format=concise
uv run pymport .
uv run mypy
uv run pytest tests/ --cov=jsonl_diff
uv run zensical build --clean   # if you changed the documentation
```

## License

By contributing, you agree that your contributions are licensed under the
project's [MIT License](LICENSE).
