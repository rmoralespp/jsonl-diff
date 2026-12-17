"""SQLite queries, batching limits, and on-disk staging helpers."""

import contextlib
import sqlite3
from decimal import DecimalException
from typing import Any, Dict, Generator, Iterable, Iterator, List

import ijson

from ._models import ChangeOperation, FieldChange, FieldOperation, ResourceError

_SCHEMA_FLUSH_INTERVAL = 1024

# Records are inserted in batches to amortize per-statement overhead.
_INSERT_BATCH = 2048

_FIELD_BODY_BATCH_BYTES = 8 * 1024 * 1024


_ADDED_QUERY = """
    SELECT n.identity, NULL, n.line
    FROM records AS n
    WHERE n.side = 1 AND NOT EXISTS (
        SELECT 1 FROM records AS o WHERE o.side = 0 AND o.identity = n.identity
    )
"""
_DELETED_QUERY = """
    SELECT o.identity, o.line, NULL
    FROM records AS o
    WHERE o.side = 0 AND NOT EXISTS (
        SELECT 1 FROM records AS n WHERE n.side = 1 AND n.identity = o.identity
    )
"""
_MODIFIED_QUERY = """
    SELECT o.identity, o.line, n.line
    FROM records AS o
    JOIN records AS n
      ON o.side = 0 AND n.side = 1 AND o.identity = n.identity
    WHERE o.length <> n.length OR o.digest <> n.digest
"""
# Unfiltered iteration resolves deleted and modified identities in a single
# pass over OLD instead of scanning it once per operation.
_DELETED_OR_MODIFIED_QUERY = """
    SELECT o.identity, o.line, n.line
    FROM records AS o
    LEFT JOIN records AS n
      ON n.side = 1 AND n.identity = o.identity
    WHERE o.side = 0 AND (n.identity IS NULL OR o.length <> n.length OR o.digest <> n.digest)
"""
# Each query yields (identity, old_line, new_line); ordering by the canonical
# identity BLOB (bytewise) keeps iteration deterministic.
_CHANGE_QUERIES = {
    None: _DELETED_OR_MODIFIED_QUERY + " UNION ALL " + _ADDED_QUERY + " ORDER BY 1",
    ChangeOperation.ADDED: _ADDED_QUERY + " ORDER BY 1",
    ChangeOperation.DELETED: _DELETED_QUERY + " ORDER BY 1",
    ChangeOperation.MODIFIED: _MODIFIED_QUERY + " ORDER BY 1",
}
# Modified identities with both fingerprints, resolved with a single identity
# join; each side's reread then sorts only these rows by physical line.
_FIELD_LINES_QUERY = """
    CREATE TABLE field_lines AS
    SELECT o.identity, o.line AS old_line, o.length AS old_length, o.digest AS old_digest,
           n.line AS new_line, n.length AS new_length, n.digest AS new_digest
    FROM records AS o
    JOIN records AS n
      ON o.side = 0 AND n.side = 1 AND o.identity = n.identity
    WHERE o.length <> n.length OR o.digest <> n.digest
"""
_SIDE_LINES_QUERIES = (
    "SELECT old_line, identity, old_length, old_digest FROM field_lines ORDER BY old_line",
    "SELECT new_line, identity, new_length, new_digest FROM field_lines ORDER BY new_line",
)
# Both sides hold exactly the modified identities, so reading them in identity
# order pairs them with the modified rows of every `_CHANGE_QUERIES` entry.
_FIELD_BODIES_QUERY = "SELECT identity, body FROM field_bodies WHERE side = ? ORDER BY identity"
_FIELD_BODIES_INSERT = "INSERT INTO field_bodies VALUES (?, ?, ?)"
# `field_counts` column per patch operation, in `field_summary` order.
_FIELD_COUNT_COLUMNS = {
    FieldOperation.ADD: 0,
    FieldOperation.REMOVE: 1,
    FieldOperation.REPLACE: 2,
}
_FIELD_COUNTS_UPSERT = """
    INSERT INTO field_counts VALUES (?, ?, ?, ?)
    ON CONFLICT (path) DO UPDATE SET
        added = added + excluded.added,
        removed = removed + excluded.removed,
        replaced = replaced + excluded.replaced
"""
# TEXT keys compare as UTF-8 bytes, which matches Python's code-point order.
_FIELD_COUNTS_QUERY = "SELECT path, added, removed, replaced FROM field_counts ORDER BY path"
_SIDE_NAMES = ("OLD", "NEW")
# Exceptions a reader raises for malformed or unreadable input.
_READ_ERRORS = (OSError, EOFError, ValueError, RuntimeError, DecimalException, ijson.JSONError)


@contextlib.contextmanager
def _sqlite_resource(message: str) -> Iterator[None]:
    try:
        yield
    except sqlite3.DatabaseError as error:
        raise ResourceError(message) from error


def _passthrough(line: Any) -> Any:
    return line


def _discard_field_count(op: FieldOperation, path: str) -> None:
    pass


class _FieldCounter:
    """
    Per-path `field_summary` totals with bounded memory.

    Totals are pre-aggregated for at most `_INSERT_BATCH` distinct paths and
    then merged into SQLite, so stable schemas never touch the database while
    dynamic member names (objects keyed by ID) spill to disk instead of RAM.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._pending: Dict[str, List[int]] = {}
        with _sqlite_resource("could not write the temporary index"):
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS field_counts (
                    path TEXT PRIMARY KEY,
                    added INTEGER NOT NULL,
                    removed INTEGER NOT NULL,
                    replaced INTEGER NOT NULL
                ) WITHOUT ROWID
                """,
            )
            # DELETE, unlike DROP, is allowed while other cursors are reading.
            connection.execute("DELETE FROM field_counts")

    def add(self, patch: Iterable[FieldChange]) -> None:
        for field_change in patch:
            self.count(field_change.op, field_change.path)

    def count(self, op: FieldOperation, path: str) -> None:
        pending = self._pending
        counts = pending.get(path)
        if counts is None:
            if len(pending) >= _INSERT_BATCH:
                self.flush()
            counts = pending[path] = [0, 0, 0]
        counts[_FIELD_COUNT_COLUMNS[op]] += 1

    def flush(self) -> None:
        if self._pending:
            with _sqlite_resource("could not write the temporary index"):
                self._connection.executemany(
                    _FIELD_COUNTS_UPSERT,
                    [(path, *counts) for path, counts in self._pending.items()],
                )
            self._pending.clear()


class _BodyStager:
    """
    Stage the canonical body of every top-level array item during indexing.

    One line per item keeps physical line numbers aligned with the index;
    items skipped by `where` stay as empty lines. Canonical JSON never holds a
    raw newline, so the field-diff reread splits lines without decoding them.
    """

    __slots__ = ("_stream", "_pending", "_pending_bytes")

    def __init__(self, stream: Any):
        self._stream = stream
        self._pending: List[bytes] = []
        self._pending_bytes = 0

    def add(self, canonical: bytes) -> None:
        self._pending.append(canonical)
        self._pending_bytes += len(canonical)
        if len(self._pending) >= _INSERT_BATCH or self._pending_bytes >= _FIELD_BODY_BATCH_BYTES:
            self.flush()

    def flush(self) -> None:
        """Write pending bodies through to the file, so closing it cannot fail on buffered data."""
        if self._pending:
            self._pending.append(b"")
            chunk = b"\n".join(self._pending)
            self._pending.clear()
            self._pending_bytes = 0
        else:
            chunk = b""
        try:
            self._stream.write(chunk)
            self._stream.flush()
        except OSError as error:
            raise ResourceError("could not write the temporary input") from error


def _close_quietly(stream: Any) -> None:
    # A successful pass has already flushed, so closing only fails on a path
    # that is already raising; that error must not replace the original one.
    with contextlib.suppress(OSError):
        stream.close()


def _staged_bodies(path: str) -> Generator[bytes, None, None]:
    try:
        with open(path, "rb") as stream:
            for line in stream:
                yield line[:-1]
    except OSError as error:
        raise ResourceError("could not read the temporary input") from error
