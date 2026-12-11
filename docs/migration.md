# Migration guide

[← Back to README](../README.md)

Breaking changes by version and the code change each one requires. Only
changes marked breaking (or that change prior behavior) in `CHANGELOG.md`
are listed; see the CHANGELOG for the full history.

## v0.1.4 — `--missing-key` added

Before v0.1.4, a record missing an identity field always raised `InputError`.
v0.1.4 adds `--missing-key {error,null}` (Python API: `missing_key=`).

- **Default behavior is unchanged:** `error` preserves the prior
  `InputError`, so no migration is needed if you keep the default.
- **To use the new behavior**, opt in explicitly:

```bash
jsonl-diff old.jsonl new.jsonl --key country,customerId --missing-key null
```

```python
with diff("old.jsonl", "new.jsonl", key=("country", "customerId"),
          missing_key="null") as result:
    ...
```

With `null`, a missing identity field is treated like an explicit `null`:
allowed for composite identities. (A single-field identity that is `null`
is still rejected.)

## v0.2.1 — `msgspec` required, `--max-temp` removed, numeric representation preserved

Three breaking changes landed together in v0.2.1.

### `msgspec` is now a required dependency

Before v0.2.1, `msgspec` was optional (v0.1.3 offered it as the
`jsonl-diff[speedups]` extra with a pure-Python fallback). It is now required
and is the single JSONL decoder and JSON encoder.

**Change needed:** drop the extra from your install and rely on the base
dependency:

```bash
# Before
pip install "jsonl-diff[speedups]"
# After
pip install jsonl-diff
```

### `--max-temp` / `max_temp` removed

The `--max-temp` CLI option and the `max_temp` Python API parameter were
removed, including workspace accounting and SQLite page limits. There is no
replacement: temporary disk use is no longer capped by the tool (see
[Limits](limits.md)).

**Change needed:** remove the option/parameter from your invocations:

```bash
# Before (whatever value you passed)
jsonl-diff old.jsonl new.jsonl --key id --max-temp <value>
# After
jsonl-diff old.jsonl new.jsonl --key id
```

```python
# Before (whatever value you passed)
diff("old.jsonl", "new.jsonl", key="id", max_temp=<value>)
# After
diff("old.jsonl", "new.jsonl", key="id")
```

### Python 3.10+ required

v0.2.1 requires Python 3.10+, matching `msgspec 0.21.1`. Older interpreters
are no longer supported.

### Numeric representation is now significant

Identity and content comparison preserve parsed numeric representation: `1`
and `1.0`, or `1.0` and `1.00`, are now different records. Before v0.2.1 this
was not guaranteed.

**Change needed:** if your data mixes numeric spellings for the same value
(for example `1` in OLD and `1.0` in NEW), normalize the inputs before
comparing, or expect them to be reported as modified.

## v0.3.1 — Python API keys return `int` instead of `Decimal`

Before v0.3.1, JSON integer identity components were returned as `Decimal`
in the Python API (`Change.key`, `Duplicate.key`, …). Since v0.3.1 they are
returned as native `int`. They compare and hash equal to the old values
(`Decimal(1) == 1`), and the `--details` report output is unchanged.

**Change needed:** only if your code depends on the type itself:

```python
# Before
from decimal import Decimal
assert isinstance(change.key[0], Decimal)

# After
assert isinstance(change.key[0], int)
```

Code that only compares keys, uses them as dictionary keys, or formats them
(for example `str(key)` or `json.dumps`) needs no change.
