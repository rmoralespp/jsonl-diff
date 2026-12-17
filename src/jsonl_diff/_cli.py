"""The `jsonl-diff` command-line interface."""

import argparse
import os
import sys
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Sequence, Tuple, Union

import jsonl

from ._encoding import _canonical
from ._models import (
    ConfigurationError,
    Duplicate,
    DuplicatePolicy,
    InputError,
    MissingKeyPolicy,
    ResourceError,
    SchemaChange,
    SchemaFieldProfile,
    SchemaSummary,
)
from ._result import DiffResult, diff
from ._storage import _passthrough
from ._version import __version__


def _duplicate_dict(duplicate: Duplicate) -> Dict[str, Any]:
    return {
        "type": "duplicate",
        "source": duplicate.source,
        "key": list(duplicate.key),
        "selected_line": duplicate.selected_line,
        "discarded_line": duplicate.discarded_line,
        "content_equal": duplicate.content_equal,
    }


def _schema_profile_dict(profile: SchemaFieldProfile) -> Dict[str, Any]:
    return {
        "parent_objects": profile.parent_objects,
        "present": profile.present,
        "missing": profile.missing,
        "nulls": profile.nulls,
        "types": profile.type_counts,
    }


def _schema_change_dict(change: SchemaChange) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "type": "schema_change",
        "op": change.operation.value,
        "path": change.path,
    }
    if change.old is not None:
        result["old"] = _schema_profile_dict(change.old)
    if change.new is not None:
        result["new"] = _schema_profile_dict(change.new)
    return result


def _schema_summary_dict(summary: SchemaSummary) -> Dict[str, int]:
    return {
        "fields_added": summary.fields_added,
        "fields_removed": summary.fields_removed,
        "types_changed": summary.types_changed,
        "nullability_changed": summary.nullability_changed,
        "requiredness_changed": summary.requiredness_changed,
    }


def _write_text(result: DiffResult):
    summary = result.summary
    print("Records:")
    print("  equal:     {:,}".format(summary.equal))
    print("  added:     {:,}".format(summary.added))
    print("  deleted:   {:,}".format(summary.deleted))
    print("  modified:  {:,}".format(summary.modified))
    print("  OLD duplicates:  {:,}".format(summary.old_duplicates))
    print("  NEW duplicates:  {:,}".format(summary.new_duplicates))
    if summary.schema is not None:
        print()
        print("Observed schema:")
        print("  fields added:          {:,}".format(summary.schema.fields_added))
        print("  fields removed:        {:,}".format(summary.schema.fields_removed))
        print("  type changes:          {:,}".format(summary.schema.types_changed))
        print("  nullability changes:   {:,}".format(summary.schema.nullability_changed))
        print("  requiredness changes:  {:,}".format(summary.schema.requiredness_changed))


def _write_details(result: DiffResult, path: Union[str, os.PathLike]):

    def events():
        metadata = {
            "type": "meta",
            "key": list(result.config.key),
            "ignore": list(result.config.ignore),
            "where": result.config.where,
            "duplicates": result.config.duplicates.value,
            "missing_key": result.config.missing_key.value,
            "format": result.config.format,
        }
        if result.config.schema_diff:
            metadata["schema_diff"] = True
            metadata["schema_ignore"] = list(result.config.schema_ignore)
        if result.config.field_diff:
            metadata["field_diff"] = True
        yield _canonical(metadata)

        if result.config.schema_diff:
            for schema_change in result.schema_changes():
                yield _canonical(_schema_change_dict(schema_change))

        for duplicate in result.duplicates():
            yield _canonical(_duplicate_dict(duplicate))

        # Change events are the bulk of the report: identities and changed values
        # are already canonical bytes, and fields are counted in the same pass.
        yield from result._change_lines()

        if result.config.field_diff:
            for field in result.field_summary():
                yield _canonical({
                    "type": "field_summary",
                    "path": field.path,
                    "added": field.added,
                    "removed": field.removed,
                    "replaced": field.replaced,
                })

        summary = {
            "type": "summary",
            "equal": result.equal,
            "added": result.added,
            "deleted": result.deleted,
            "modified": result.modified,
            "old_duplicates": result.old_duplicates,
            "new_duplicates": result.new_duplicates,
        }
        if result.schema_summary is not None:
            summary["schema"] = _schema_summary_dict(result.schema_summary)
        yield _canonical(summary)

    # Binary mode writes `\n` line endings on every platform; the extension still selects compression.
    jsonl.dump(events(), path, text_mode=False, cls=_passthrough)


def _same_file(first: str, second: str) -> bool:
    # A missing path cannot alias an input: a missing input fails before any write.
    try:
        if urllib.parse.urlsplit(second).scheme == "file":
            first_stat = os.stat(first)
            # Resolve file URIs with the same opener as the input reader.
            with urllib.request.urlopen(second) as source:
                return os.path.samestat(first_stat, os.fstat(source.fileno()))
        return os.path.samefile(first, second)
    except (OSError, ValueError):
        return False


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(3, "{}: error: {}\n".format(self.prog, message))


def _parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="jsonl-diff",
        description="Compare two JSONL/NDJSON datasets or top-level JSON arrays by record identity.",
        epilog="Exit codes: 0 no differences, 1 differences found, 2 input/resource/output failure, 3 invalid usage.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s {}".format(__version__),
        help="show the program version and exit",
    )
    parser.add_argument("old", help="OLD source: local path, file:// or HTTP/HTTPS URL, or '-' for stdin")
    parser.add_argument("new", help="NEW source: local path, file:// or HTTP/HTTPS URL, or '-' for stdin")
    parser.add_argument(
        "--key",
        action="append",
        required=True,
        help="top-level identity field; repeat or comma-separate for a composite identity",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        help="RFC 6901 pointer excluded from content comparison (repeatable)",
    )
    parser.add_argument("--where", help="JMESPath expression selecting the records that participate")
    parser.add_argument(
        "--duplicates",
        choices=tuple(policy.value for policy in DuplicatePolicy),
        default=DuplicatePolicy.ERROR.value,
        help="reject duplicate identities or keep the first/last occurrence (default: %(default)s)",
    )
    parser.add_argument(
        "--missing-key",
        choices=tuple(policy.value for policy in MissingKeyPolicy),
        default=MissingKeyPolicy.ERROR.value,
        help="reject absent identity fields or treat them as null (default: %(default)s)",
    )
    parser.add_argument("--details", metavar="FILE", help="write the JSONL change report to FILE")
    parser.add_argument(
        "--field-diff",
        action="store_true",
        help="add RFC 6902 patches to modified records in the details report (requires --details)",
    )
    parser.add_argument(
        "--schema-diff",
        action="store_true",
        help="compare observed fields, types, nullability, and requiredness",
    )
    parser.add_argument(
        "--schema-ignore",
        action="append",
        default=[],
        metavar="POINTER",
        help="RFC 6901 pointer excluded from schema profiling (repeatable; requires --schema-diff)",
    )
    parser.add_argument("--quiet", action="store_true", help="suppress the human-readable summary")
    parser.add_argument(
        "--format",
        choices=("jsonl", "json"),
        default="jsonl",
        help="read JSON Lines or one top-level JSON array (default: %(default)s)",
    )
    return parser


def _run_comparison(arguments: argparse.Namespace, old: Any, new: Any, keys: Tuple[str, ...]) -> int:
    with diff(
        old,
        new,
        key=keys,
        ignore=arguments.ignore,
        where=arguments.where,
        duplicates=arguments.duplicates,
        missing_key=arguments.missing_key,
        schema_diff=arguments.schema_diff,
        schema_ignore=arguments.schema_ignore,
        format=arguments.format,
        field_diff=arguments.field_diff,
    ) as result:
        if arguments.details:
            _write_details(result, arguments.details)
        if not arguments.quiet:
            _write_text(result)
            sys.stdout.flush()
        return int(result.has_issues)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the jsonl-diff command-line interface."""
    parser = _parser()
    arguments = parser.parse_args(argv)

    if arguments.old == "-" and arguments.new == "-":
        parser.error("OLD and NEW cannot both read from stdin")
    if arguments.schema_ignore and not arguments.schema_diff:
        parser.error("--schema-ignore requires --schema-diff")
    if arguments.details is not None and not arguments.details.strip():
        parser.error("--details requires a non-empty file path")
    if arguments.field_diff and arguments.details is None:
        parser.error("--field-diff requires --details")
    if arguments.details is not None:
        for label, source in (("OLD", arguments.old), ("NEW", arguments.new)):
            if source != "-" and _same_file(arguments.details, source):
                parser.error("--details must not be the same file as {}".format(label))

    old = sys.stdin.buffer if arguments.old == "-" else arguments.old
    new = sys.stdin.buffer if arguments.new == "-" else arguments.new
    keys = tuple(name.strip() for item in arguments.key for name in item.split(","))

    try:
        return _run_comparison(arguments, old, new, keys)
    except ConfigurationError as error:
        parser.error(str(error))
    except (InputError, ResourceError) as error:
        print("ERROR: {}".format(error), file=sys.stderr)
        return 2
    except OSError as error:
        print("ERROR: output failed ({})".format(type(error).__name__), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("ERROR: interrupted", file=sys.stderr)
        return 2
