# Command-line interface

[← Back to overview](index.md)

Installing the package provides the `jsonl-diff` command.

## Usage

```text
jsonl-diff [-h] [--version] --key KEY [--ignore IGNORE] [--where WHERE]
           [--duplicates {error,first,last}] [--missing-key {error,null}]
           [--details FILE] [--field-diff] [--schema-diff]
           [--schema-ignore POINTER] [--quiet] [--format {jsonl,json}]
           old new
```

| Option                    | Purpose                                                               |
|---------------------------|-----------------------------------------------------------------------|
| `old`, `new`              | Local path, `file://` or HTTP/HTTPS URL, or `-` for stdin (not both)  |
| `--version`               | Show the program version (`jsonl-diff <version>`) and exit            |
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

## Common workflows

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
[Comparison semantics](comparison-semantics.md#observed-schema-diff) for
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
[details format](details-format.md) for duplicate and schema events.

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

See [Field-level patches](details-format.md#field-level-patches).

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

See [Details format → Querying a report](details-format.md#querying-a-report).

**Read compressed inputs**

```bash
jsonl-diff old.jsonl.xz new.jsonl.gz --key id
```

**Read top-level JSON arrays**

```bash
jsonl-diff old.json new.json --key id --format json
```

## Exit codes

| Code | Meaning                                                          |
|-----:|------------------------------------------------------------------|
|  `0` | No record, duplicate, or requested schema differences            |
|  `1` | Record differences, tolerated duplicates, or schema changes      |
|  `2` | Input, resource, output, or runtime failure                      |
|  `3` | Invalid configuration or CLI usage (e.g. `--details` is OLD/NEW) |
