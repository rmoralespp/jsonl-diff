# Benchmarks

This document defines **how** performance is measured for `jsonl-diff`. It contains
no figures: any number quoted here must come from a run of the methodology below,
with its dataset, hardware, command and version recorded alongside it.

## Why this document exists

Past CHANGELOG entries quoted concrete speedups (for example "second pass ~4x faster
on 1M records" in v0.3.3, "~1.5x and ~3x faster" and "~37%" in v0.2.2, "~2x
end-to-end" and "~4x" in v0.1.3, and timings in seconds in the Unreleased entry for
the `--details` change). No benchmark harness, dataset, hardware description or
measurement command exists in the repository, so **none of those historical figures
is reproducible from the repo as it stands**. They are kept in the CHANGELOG as a
historical record of what was claimed at the time, but they must not be quoted as
measured, reproducible results. New performance claims must be produced with the
methodology below and recorded with their full context.

## Methodology

### Dataset (to be defined before the first measured run)

- **Generator:** a deterministic script (seed recorded) that produces the OLD and NEW
  inputs; the script itself must be committed to the repository before its output is
  used for any published figure.
- **Parameters to record:** number of records, fraction changed/added/deleted,
  record shape (fields, value types, nesting depth), identity key(s), average and
  maximum record size, and total input size on disk.
- **Formats:** measure JSONL and `--format json` separately; measure compressed
  inputs (`.gz`) separately from plain inputs, and state which was used.

### Hardware and environment (to be recorded with every run)

- CPU model and core count, RAM, disk type (SSD/HDD, local/tmpfs), OS and version.
- Python version and interpreter (CPython), `jsonl-diff` version (commit or release).
- Dependency versions that affect the measured path (`msgspec`, `py-jsonl`, `ijson`).
- Whether the machine was otherwise idle; number of repetitions and how the
  reported value was derived (median, mean, min — state it).

### Commands (to be recorded verbatim)

- The exact CLI invocation (including `--field-diff`, `--details`, `--schema-diff`
  and any other flags) or the exact Python API call (`diff(...)` arguments).
- Which phase is timed: full end-to-end run, indexing only, or the `--details`
  writing phase. Timings of different phases are not comparable and must be
  labelled as such.
- A baseline run (same dataset, same machine, previous version or previous code)
  measured in the same session, for any "faster by …" claim. A speedup without its
  baseline command and version is not a result.

### Reporting a result

A publishable result states, as a minimum: dataset (generator + parameters),
hardware, Python and `jsonl-diff` versions, exact command, phase timed, number of
repetitions, and the baseline it is compared against. Results that do not carry
this context belong in a scratch note, not in the CHANGELOG or the README.

## Status

- No benchmark harness exists yet. The first measured run must define the dataset
  generator and commit it before any new figure is published.
- Until then, performance changes are described qualitatively in the CHANGELOG
  (for example "faster"), without numbers.
