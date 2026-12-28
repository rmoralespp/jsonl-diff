"""The disk-backed comparison engine, its indexing workers, and `diff()`."""

import contextlib
import os
import sqlite3
import tempfile
import warnings
from decimal import DecimalException
from operator import itemgetter
from typing import Any, Callable, Dict, Generator, Iterable, Iterator, List, Optional, Sequence, Tuple, Union

# Batching limits are read as `_storage.<NAME>` so they have a single binding.
from . import _storage
from ._encoding import _INPUT_DECODER, _canonical, utf8
from ._models import (
    Change,
    ChangeOperation,
    ConfigurationError,
    DiffConfig,
    Duplicate,
    DuplicateKeyError,
    DuplicatePolicy,
    FieldChange,
    FieldSummary,
    IdentityKey,
    InputError,
    JsonlDiffError,
    MissingKeyPolicy,
    ResourceError,
    SchemaChange,
    SchemaChangeOperation,
    SchemaFieldProfile,
    SchemaSummary,
    SourceLocation,
    Summary,
)
from ._sources import _records
from ._storage import (
    _CHANGE_QUERIES,
    _FIELD_BODIES_INSERT,
    _FIELD_BODIES_QUERY,
    _FIELD_COUNTS_QUERY,
    _FIELD_LINES_QUERY,
    _READ_ERRORS,
    _SIDE_LINES_QUERIES,
    _SIDE_NAMES,
    _BodyStager,
    _close_quietly,
    _discard_field_count,
    _FieldCounter,
    _passthrough,
    _sqlite_resource,
    _staged_bodies,
)
from ._values import (
    _field_patch,
    _field_patch_json,
    _fingerprint,
    _identity,
    _ignore_tree,
    _pointer_child,
    _profile_schema,
    _remove_ignored,
)
from ._where import _WHERE_OPTIONS, _compile_where


def _multiprocessing_context() -> Any:
    import multiprocessing

    # Defer to the interpreter's default start method instead of forcing one.
    # That is `spawn` on Windows and macOS, and CPython 3.14 is migrating POSIX
    # off `fork`; following the default keeps behaviour aligned with the
    # platform and clear of the fork-in-a-thread deprecation. Every default
    # start method pickles the config and, except for `fork`, re-imports the
    # interpreter per worker -- startup cost that is noise next to indexing on
    # any real input.
    return multiprocessing.get_context()


def _index_worker(
    db_path: str,
    source: str,
    side: int,
    config: "DiffConfig",
    bodies_path: Optional[str] = None,
) -> None:
    """
    Index one side into a private database, or exit non-zero on failure.

    Nothing is reported back: the parent detects failure from the exit status
    and re-raises by re-indexing sequentially, which reproduces the original
    exception exactly rather than shipping a copy of it across processes.
    """
    result = None
    try:
        result = DiffResult(source, source, config)
        result._index_into(db_path, source, side, bodies_path)
    except BaseException:
        if result is not None:
            result.close()
        # Exit without unwinding so the traceback never reaches stderr; the
        # parent raises the real error itself.
        os._exit(1)
    result.close()


def _start_worker(
    context: Any,
    db_path: str,
    source: str,
    side: int,
    config: "DiffConfig",
    bodies_path: Optional[str] = None,
) -> Any:
    process = context.Process(
        target=_index_worker,
        args=(db_path, source, side, config, bodies_path),
        daemon=True,
    )
    try:
        process.start()
    except OSError as error:
        raise ResourceError("could not start indexing workers") from error
    return process


def _join_workers(workers: Sequence[Any]) -> bool:
    """Wait for every worker and report whether any of them failed."""
    failed = False
    for process in workers:
        process.join()
        failed = failed or process.exitcode != 0
    return failed


def _stop_workers(workers: Sequence[Any], timeout: float = 5.0) -> None:
    for process in workers:
        if process.is_alive():
            process.terminate()
    for process in workers:
        process.join(timeout)
        if process.is_alive():
            process.kill()
            process.join()


class DiffResult:
    """A context-managed, disk-backed comparison result."""

    def __init__(self, old: Any, new: Any, config: DiffConfig):
        self._old = old
        self._new = new
        self.config = config
        self._ignore_tree = _ignore_tree(config.ignore, config.key)
        self._schema_ignore_tree = _ignore_tree(config.schema_ignore, ())
        self._identity_getter = itemgetter(*config.key)
        self._identity_is_composite = len(config.key) > 1
        self._where = config.where_expression  # Compiled during configuration validation and reused for every record.
        # The workspace and connection exist only while the context is entered
        # (`None` before `__enter__` and after `close()`); every method that
        # uses them runs inside that window, so they are typed as present.
        self._workspace: tempfile.TemporaryDirectory[str] = None  # type: ignore[assignment]
        self._connection: sqlite3.Connection = None  # type: ignore[assignment]
        self._summary_value: Optional[Summary] = None
        self._field_counts_ready = False
        self._field_counter: Optional[_FieldCounter] = None
        self._sources: List[str] = []
        self._body_paths: Optional[List[str]] = None
        self._started = False

    def _open_workspace(self) -> None:
        self._workspace = tempfile.TemporaryDirectory(prefix="jsonl-diff-")

    def _open_connection(self, path: str) -> None:
        self._connection = sqlite3.connect(path)
        self._configure_database()
        self._create_schema()

    def _configure_database(self):
        self._connection.execute("PRAGMA journal_mode = OFF")
        self._connection.execute("PRAGMA synchronous = OFF")
        self._connection.execute("PRAGMA temp_store = FILE")
        self._connection.execute("PRAGMA cache_size = -65536")

    def _create_schema(self):
        self._connection.execute(
            """
            CREATE TABLE records (
                side INTEGER NOT NULL,
                identity BLOB NOT NULL,
                line INTEGER NOT NULL,
                length INTEGER NOT NULL,
                digest BLOB NOT NULL,
                PRIMARY KEY (side, identity)
            ) WITHOUT ROWID
            """,
        )
        if self.config.schema_diff:
            self._connection.execute(
                """
                CREATE TABLE schema_fields (
                    side INTEGER NOT NULL,
                    path TEXT NOT NULL,
                    parent_path TEXT NOT NULL,
                    present INTEGER NOT NULL,
                    nulls INTEGER NOT NULL,
                    booleans INTEGER NOT NULL,
                    integers INTEGER NOT NULL,
                    numbers INTEGER NOT NULL,
                    strings INTEGER NOT NULL,
                    objects INTEGER NOT NULL,
                    arrays INTEGER NOT NULL,
                    PRIMARY KEY (side, path)
                ) WITHOUT ROWID
                """,
            )
            self._connection.execute(
                """
                CREATE TABLE schema_objects (
                    side INTEGER NOT NULL,
                    path TEXT NOT NULL,
                    occurrences INTEGER NOT NULL,
                    PRIMARY KEY (side, path)
                ) WITHOUT ROWID
                """,
            )
        self._connection.execute(
            """
            CREATE TABLE duplicate_records (
                side INTEGER NOT NULL,
                identity BLOB NOT NULL,
                line INTEGER NOT NULL,
                length INTEGER NOT NULL,
                digest BLOB NOT NULL,
                PRIMARY KEY (side, identity, line)
            ) WITHOUT ROWID
            """,
        )

    def _require_summary(self) -> Summary:
        if self._summary_value is None:
            raise RuntimeError("diff() must be used as a context manager")
        return self._summary_value

    @property
    def summary(self) -> Summary:
        """Return comparison totals after the context has been entered."""
        return self._require_summary()

    @property
    def equal(self) -> int:
        return self._require_summary().equal

    @property
    def added(self) -> int:
        return self._require_summary().added

    @property
    def deleted(self) -> int:
        return self._require_summary().deleted

    @property
    def modified(self) -> int:
        return self._require_summary().modified

    @property
    def old_duplicates(self) -> int:
        return self._require_summary().old_duplicates

    @property
    def new_duplicates(self) -> int:
        return self._require_summary().new_duplicates

    @property
    def different(self) -> bool:
        return self._require_summary().different

    @property
    def has_duplicates(self) -> bool:
        return self._require_summary().has_duplicates

    @property
    def schema_summary(self) -> Optional[SchemaSummary]:
        return self._require_summary().schema

    @property
    def has_schema_changes(self) -> bool:
        return self._require_summary().has_schema_changes

    @property
    def has_issues(self) -> bool:
        return self._require_summary().has_issues

    def changes(self, operation: Optional[ChangeOperation] = None) -> Iterator[Change]:
        """Iterate changed identities in deterministic order."""
        for identity, old_line, new_line, bodies in self._change_rows(operation):
            if old_line is None:
                change_operation = ChangeOperation.ADDED
            elif new_line is None:
                change_operation = ChangeOperation.DELETED
            else:
                change_operation = ChangeOperation.MODIFIED
            patch = None if bodies is None else tuple(_field_patch(*bodies))
            yield self._change(change_operation, identity, old_line, new_line, patch)

    def _change_rows(
        self, operation: Optional[ChangeOperation] = None,
    ) -> Iterator[Tuple[bytes, Optional[int], Optional[int], Optional[Tuple[bytes, bytes]]]]:
        """Iterate `(identity, old_line, new_line, bodies)`; `bodies` is the canonical OLD/NEW pair for field diff."""
        if self._connection is None:
            raise RuntimeError("the diff result is closed")
        requested = None if operation is None else ChangeOperation(operation)
        # SQLite resolves identity matching over the primary key, so only
        # changed rows reach Python.
        rows = self._connection.execute(_CHANGE_QUERIES[requested])
        bodies = None
        if self.config.field_diff and requested in (None, ChangeOperation.MODIFIED):
            bodies = zip(
                self._connection.execute(_FIELD_BODIES_QUERY, (0,)),
                self._connection.execute(_FIELD_BODIES_QUERY, (1,)),
            )
        for identity, old_line, new_line in rows:
            pair = None
            if bodies is not None and old_line is not None and new_line is not None:
                pair = self._bodies(identity, next(bodies, None))
            yield identity, old_line, new_line, pair

    @staticmethod
    def _bodies(identity: bytes, bodies: Any) -> Tuple[bytes, bytes]:
        if bodies is None or bodies[0][0] != identity or bodies[1][0] != identity:
            raise RuntimeError("field bodies are out of step with modified identities")
        return bodies[0][1], bodies[1][1]

    def _change_lines(self) -> Iterator[bytes]:
        """
        Iterate the details-report `change` events as canonical JSON bytes.

        Identities and changed values are already canonical, so they are
        spliced verbatim instead of decoded and re-encoded. Like
        `_changes_with_field_counts()`, the pass also builds `field_counts` once.
        """
        if self._connection is None:
            raise RuntimeError("the diff result is closed")
        counter = None
        count = _discard_field_count
        if self.config.field_diff and not self._field_counts_ready:
            counter = self._field_counter = _FieldCounter(self._connection)
            count = counter.count
        for identity, old_line, new_line, bodies in self._change_rows():
            if old_line is None:
                # An added row always has a NEW line.
                yield b'{"key":%b,"new_line":%d,"op":"added","type":"change"}' % (identity, new_line)  # type: ignore[str-format]
            elif new_line is None:
                yield b'{"key":%b,"old_line":%d,"op":"deleted","type":"change"}' % (identity, old_line)
            elif bodies is None:
                yield b'{"key":%b,"new_line":%d,"old_line":%d,"op":"modified","type":"change"}' % (
                    identity, new_line, old_line,
                )
            else:
                if counter is not None and counter is not self._field_counter:
                    count = _discard_field_count
                yield b'{"key":%b,"new_line":%d,"old_line":%d,"op":"modified","patch":%b,"type":"change"}' % (
                    identity, new_line, old_line, _field_patch_json(*bodies, count),
                )
        if counter is not None and counter is self._field_counter:
            counter.flush()
            self._field_counts_ready = True

    def field_summary(self) -> Iterator[FieldSummary]:
        """Iterate per-path field operation totals across modified records, ordered by path."""
        if self._connection is None:
            raise RuntimeError("the diff result is closed")
        elif not self.config.field_diff:
            raise RuntimeError("field diff was not enabled")

        if not self._field_counts_ready:
            for _ in self._changes_with_field_counts(ChangeOperation.MODIFIED):
                pass
        with _sqlite_resource("could not read the temporary index"):
            for path, added, removed, replaced in self._connection.execute(_FIELD_COUNTS_QUERY):
                yield FieldSummary(path, added, removed, replaced)

    def _changes_with_field_counts(self, operation: Optional[ChangeOperation] = None) -> Iterator[Change]:
        """Iterate `changes()` while building `field_counts` once, if field diff needs it."""
        counter = None
        if self._connection is None:
            raise RuntimeError("the diff result is closed")
        elif self.config.field_diff and not self._field_counts_ready:
            # Creating a counter resets the table, so it invalidates any
            # suspended builder; only the active counter may write or finish.
            counter = self._field_counter = _FieldCounter(self._connection)
        for change in self.changes(operation):
            if counter is not None and change.patch is not None:
                if counter is self._field_counter:
                    counter.add(change.patch)
                else:
                    counter = None
            yield change
        if counter is not None and counter is self._field_counter:
            counter.flush()
            self._field_counts_ready = True

    def schema_changes(
        self,
        operation: Optional[SchemaChangeOperation] = None,
    ) -> Iterator[SchemaChange]:
        """Iterate observed schema changes in deterministic order."""

        if self._connection is None:
            raise RuntimeError("the diff result is closed")
        elif not self.config.schema_diff:
            raise RuntimeError("schema diff was not enabled")

        requested = None if operation is None else SchemaChangeOperation(operation)
        old_profiles = iter(self._schema_profiles(0))
        new_profiles = iter(self._schema_profiles(1))
        old_profile = next(old_profiles, None)
        new_profile = next(new_profiles, None)

        while old_profile is not None or new_profile is not None:
            comparison = (
                1
                if old_profile is None
                else -1
                if new_profile is None
                else (old_profile.path > new_profile.path) - (old_profile.path < new_profile.path)
            )
            changes: Tuple[SchemaChange, ...]
            if comparison < 0:
                assert old_profile is not None
                changes = (
                    SchemaChange(
                        SchemaChangeOperation.FIELD_REMOVED,
                        old_profile.path,
                        old_profile,
                        None,
                    ),
                )
                old_profile = next(old_profiles, None)
            elif comparison > 0:
                assert new_profile is not None
                changes = (
                    SchemaChange(
                        SchemaChangeOperation.FIELD_ADDED,
                        new_profile.path,
                        None,
                        new_profile,
                    ),
                )
                new_profile = next(new_profiles, None)
            else:
                assert old_profile is not None
                assert new_profile is not None
                changes = tuple(self._changed_schema_dimensions(old_profile, new_profile))
                old_profile = next(old_profiles, None)
                new_profile = next(new_profiles, None)

            for change in changes:
                if requested is None or change.operation == requested:
                    yield change

    def _schema_profiles(self, side: int) -> Iterator[SchemaFieldProfile]:
        rows = self._connection.execute(
            """
            SELECT
                f.path,
                p.occurrences,
                f.present,
                f.nulls,
                f.booleans,
                f.integers,
                f.numbers,
                f.strings,
                f.objects,
                f.arrays
            FROM schema_fields AS f
            JOIN schema_objects AS p
              ON p.side = f.side AND p.path = f.parent_path
            WHERE f.side = ?
            ORDER BY f.path
            """,
            (side,),
        )
        for row in rows:
            yield SchemaFieldProfile(row[0], *(int(value) for value in row[1:]))

    @staticmethod
    def _changed_schema_dimensions(old: SchemaFieldProfile, new: SchemaFieldProfile) -> Iterator[SchemaChange]:
        if old.types != new.types:
            yield SchemaChange(SchemaChangeOperation.TYPES_CHANGED, old.path, old, new)
        if old.nullable != new.nullable:
            yield SchemaChange(SchemaChangeOperation.NULLABILITY_CHANGED, old.path, old, new)
        if old.required != new.required:
            yield SchemaChange(SchemaChangeOperation.REQUIREDNESS_CHANGED, old.path, old, new)

    def duplicates(self) -> Iterator[Duplicate]:
        """Iterate discarded duplicate occurrences in deterministic order."""
        if self._connection is None:
            raise RuntimeError("the diff result is closed")
        rows = self._connection.execute(
            """
            SELECT
                d.side,
                d.identity,
                r.line,
                d.line,
                d.length = r.length AND d.digest = r.digest
            FROM duplicate_records AS d
            JOIN records AS r USING (side, identity)
            ORDER BY d.side, d.identity, d.line
            """,
        )
        for side, identity, selected_line, discarded_line, content_equal in rows:
            source = _SIDE_NAMES[side]
            key = tuple(_INPUT_DECODER.decode(identity))
            yield Duplicate(
                key,
                SourceLocation(source, selected_line),
                SourceLocation(source, discarded_line),
                bool(content_equal),
            )

    @staticmethod
    def _change(
        operation: ChangeOperation,
        identity: bytes,
        old_line: Optional[int],
        new_line: Optional[int],
        patch: Optional[Tuple[FieldChange, ...]] = None,
    ) -> Change:
        key = tuple(_INPUT_DECODER.decode(identity))
        return Change(
            operation,
            key,
            None if old_line is None else SourceLocation("OLD", old_line),
            None if new_line is None else SourceLocation("NEW", new_line),
            patch,
        )

    def close(self):
        """Release database and temporary files."""
        if self._connection is not None:
            try:
                self._connection.close()
            except sqlite3.Error as error:
                warnings.warn(
                    "could not close temporary database: {}".format(error),
                    stacklevel=2,
                )
            self._connection = None
        if self._workspace is not None:
            try:
                self._workspace.cleanup()
            except OSError as error:
                warnings.warn(
                    "could not remove temporary files: {}".format(error),
                    stacklevel=2,
                )
            self._workspace = None

    def __enter__(self) -> "DiffResult":
        if self._started:
            raise RuntimeError("the diff result cannot be entered more than once")
        self._started = True
        try:
            self._index_parallel()
            self._summary_value = self._calculate_summary()
            if self.config.field_diff:
                self._store_field_bodies()
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any):
        self.close()

    def _flush_tolerated_batch(
        self,
        cursor: sqlite3.Cursor,
        pending: List[Tuple[int, bytes, int, int, bytes]],
    ):
        """
        Resolve one batch of tolerated-duplicate rows into the index.

        A single existence query per batch reports which of its identities
        are already indexed; the batch is then split in Python and each
        part is written with one `executemany`, instead of the former
        statement per record. The split reproduces the per-record policy
        exactly: under FIRST the earliest occurrence of an identity stays
        in `records` and every later one is discarded; under LAST the
        latest occurrence wins and every earlier one -- including the row
        it displaces from `records`, copied with its own stored values --
        is discarded. Discarded rows keep their own line, length and
        digest in `duplicate_records`. `pending` is in physical-line order.
        """
        try:
            self._resolve_tolerated_batch(cursor, pending)
        except sqlite3.DatabaseError as error:
            raise ResourceError("could not write the temporary index") from error
        pending.clear()

    def _resolve_tolerated_batch(
        self,
        cursor: sqlite3.Cursor,
        pending: List[Tuple[int, bytes, int, int, bytes]],
    ):
        side = pending[0][0]
        marks = ", ".join("?" for _ in pending)
        existing = {
            identity: (line, length, digest)
            for identity, line, length, digest in cursor.execute(
                "SELECT identity, line, length, digest FROM records "
                "WHERE side = ? AND identity IN ({})".format(marks),
                (side, *(row[1] for row in pending)),
            )
        }
        if self.config.duplicates == DuplicatePolicy.FIRST:
            seen = set(existing)
            winners: List[Tuple[int, bytes, int, int, bytes]] = []
            discarded: List[Tuple[int, bytes, int, int, bytes]] = []
            for row in pending:
                if row[1] in seen:
                    discarded.append(row)
                else:
                    seen.add(row[1])
                    winners.append(row)
            if winners:
                cursor.executemany("INSERT INTO records VALUES (?, ?, ?, ?, ?)", winners)
        else:
            latest: Dict[bytes, Tuple[int, bytes, int, int, bytes]] = {}
            for row in pending:
                latest[row[1]] = row
            winners = list(latest.values())
            discarded = [row for row in pending if row[2] != latest[row[1]][2]]
            discarded.extend(
                (side, identity, *existing[identity])
                for identity in latest
                if identity in existing
            )
            cursor.executemany(
                "INSERT OR REPLACE INTO records VALUES (?, ?, ?, ?, ?)",
                winners,
            )
        if discarded:
            cursor.executemany(
                "INSERT INTO duplicate_records VALUES (?, ?, ?, ?, ?)",
                discarded,
            )

    def _extract_identity(self, record: Dict[str, Any]) -> IdentityKey:
        """Extract a typed identity with a C-level lookup and exact fallbacks."""
        try:
            value = self._identity_getter(record)
        except KeyError:
            return _identity(record, self.config.key, self.config.missing_key)
        # Parsed records contain only supported JSON types. Composite keys allow
        # null components, so a successful lookup is already fully validated.
        if self._identity_is_composite:
            return value
        if value is None:
            return _identity(record, self.config.key, self.config.missing_key)
        return (value,)

    def _insert_records(
        self,
        records: Iterable[Any],
        side: int,
        source: str,
        stager: Optional[_BodyStager] = None,
    ):
        cursor = self._connection.cursor()
        schema_fields: Dict[Tuple[str, str], Any] = {}
        schema_objects: Dict[str, int] = {}
        pending: List[Tuple[int, bytes, int, int, bytes]] = []
        # Hoisted out of the per-record loop: the configuration and the
        # compiled helpers cannot change while indexing, so resolving them
        # once avoids repeated attribute lookups on every record.
        config = self.config
        duplicates = config.duplicates
        schema_diff = config.schema_diff
        where = self._where
        ignore_tree = self._ignore_tree
        schema_ignore_tree = self._schema_ignore_tree
        insert_batch = _storage._INSERT_BATCH
        schema_flush_interval = _storage._SCHEMA_FLUSH_INTERVAL
        tolerated = duplicates != DuplicatePolicy.ERROR

        def flush_pending() -> None:
            if tolerated:
                self._flush_tolerated_batch(cursor, pending)
            else:
                self._flush_record_batch(cursor, pending, source)

        for line, record in enumerate(records, start=1):
            if not isinstance(record, dict):
                raise InputError("each record must be a JSON object", source, line)
            if where is not None:
                try:
                    matched = where.search(record, options=_WHERE_OPTIONS)
                    if not isinstance(matched, bool):
                        # Unlike Python, JMESPath treats numeric zero as truthy.
                        matched = matched is not None and matched not in ("", [], {})
                except (TypeError, ValueError, DecimalException) as error:
                    raise InputError(str(error), source, line) from error
                if not matched:
                    if stager is not None:
                        stager.add(b"")
                    if schema_diff and line % schema_flush_interval == 0:
                        if pending:
                            flush_pending()
                        self._flush_schema_profile(
                            cursor,
                            side,
                            schema_fields,
                            schema_objects,
                        )
                    continue
            try:
                key = self._extract_identity(record)
                normalized = _remove_ignored(record, ignore_tree)
                canonical = _canonical(normalized)
                identity = _canonical(list(key))
                length, digest = _fingerprint(canonical)
            except (TypeError, ValueError) as error:
                raise InputError(str(error), source, line) from error
            if stager is not None:
                stager.add(canonical)
            if schema_diff:
                try:
                    _profile_schema(
                        record,
                        schema_ignore_tree,
                        schema_fields,
                        schema_objects,
                    )
                except (TypeError, ValueError) as error:
                    raise InputError(str(error), source, line) from error
            pending.append((side, identity, line, length, digest))
            if len(pending) >= insert_batch:
                flush_pending()
            if schema_diff and line % schema_flush_interval == 0:
                if pending:
                    flush_pending()
                self._flush_schema_profile(cursor, side, schema_fields, schema_objects)
        if pending:
            flush_pending()
        if stager is not None:
            stager.flush()
        if schema_diff:
            self._flush_schema_profile(cursor, side, schema_fields, schema_objects)

    @staticmethod
    def _flush_record_batch(
        cursor: sqlite3.Cursor,
        pending: list,
        source: str,
    ):
        try:
            cursor.executemany("INSERT INTO records VALUES (?, ?, ?, ?, ?)", pending)
        except sqlite3.IntegrityError:
            # A duplicate identity exists within this batch or against a
            # previously inserted row. Undo this batch's partial inserts (each
            # row has a unique physical line, so this can never remove an earlier
            # row) and replay row by row to report the exact colliding identity
            # and its first physical line, matching the per-record behavior.
            cursor.executemany(
                "DELETE FROM records WHERE side = ? AND identity = ? AND line = ?",
                [(row[0], row[1], row[2]) for row in pending],
            )
            for row in pending:
                try:
                    cursor.execute("INSERT INTO records VALUES (?, ?, ?, ?, ?)", row)
                except sqlite3.IntegrityError as error:
                    first = cursor.execute(
                        "SELECT line FROM records WHERE side = ? AND identity = ?",
                        (row[0], row[1]),
                    ).fetchone()[0]
                    key = tuple(_INPUT_DECODER.decode(row[1]))
                    raise DuplicateKeyError(key, source, (first, row[2])) from error
            pending.clear()
        except sqlite3.DatabaseError as error:
            raise ResourceError("could not write the temporary index") from error
        else:
            pending.clear()

    @staticmethod
    def _flush_schema_profile(
        cursor: sqlite3.Cursor,
        side: int,
        fields: Dict[Tuple[str, str], Any],
        objects: Dict[str, int],
    ):
        if objects:
            cursor.executemany(
                """
                INSERT INTO schema_objects VALUES (?, ?, ?)
                ON CONFLICT(side, path) DO UPDATE SET
                    occurrences = schema_objects.occurrences + excluded.occurrences
                """,
                ((side, path, count) for path, count in objects.items()),
            )
            objects.clear()
        if fields:
            cursor.executemany(
                """
                INSERT INTO schema_fields VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(side, path) DO UPDATE SET
                    present = schema_fields.present + excluded.present,
                    nulls = schema_fields.nulls + excluded.nulls,
                    booleans = schema_fields.booleans + excluded.booleans,
                    integers = schema_fields.integers + excluded.integers,
                    numbers = schema_fields.numbers + excluded.numbers,
                    strings = schema_fields.strings + excluded.strings,
                    objects = schema_fields.objects + excluded.objects,
                    arrays = schema_fields.arrays + excluded.arrays
                """,
                (
                    (side, _pointer_child(parent, name), parent, *counts[1:])
                    for (parent, name), counts in fields.items()
                ),
            )
            fields.clear()

    def _index_into(self, db_path: str, source: Any, side: int, bodies_path: Optional[str] = None) -> None:
        """Index one side into the private database at `db_path` (worker entry point)."""
        self._open_connection(db_path)
        self._index(source, side, bodies_path)
        self._connection.commit()

    def _index(self, source: Any, side: int, bodies_path: Optional[str] = None):
        name = _SIDE_NAMES[side]
        with contextlib.ExitStack() as stack:
            stager = None
            if bodies_path is not None:
                # Opening truncates, so the sequential recovery pass rewrites
                # any partial file left by a failed worker.
                try:
                    stream = open(bodies_path, "wb")  # noqa: SIM115 -- closed by the exit stack
                except OSError as error:
                    raise ResourceError("could not write the temporary input") from error
                stack.callback(_close_quietly, stream)
                stager = _BodyStager(stream)
            self._read_source(
                lambda on_error: _records(source, on_error, self.config.format),
                lambda records: self._insert_records(records, side, name, stager),
                name,
                "could not build the temporary index",
            )

    def _read_source(
        self,
        read: Callable[[Callable[[int, Exception], None]], Generator[Any, None, None]],
        consume: Callable[[Iterator[Any]], None],
        name: str,
        sqlite_message: str,
    ) -> None:
        """Consume a source in one transaction, mapping failures to public errors."""
        error_line: List[Optional[int]] = [None]

        def on_error(line: int, error: Exception):
            error_line[0] = line

        try:
            # Close the reader even when a batch fails mid-stream: a suspended
            # generator keeps the input open, and Windows cannot then remove it.
            with self._connection, contextlib.closing(read(on_error)) as items:
                consume(items)
        except JsonlDiffError:
            raise
        except _READ_ERRORS as error:
            message = "invalid input ({})".format(type(error).__name__)
            raise InputError(message, name, error_line[0]) from error
        except sqlite3.DatabaseError as error:
            raise ResourceError(sqlite_message) from error

    def _index_parallel(self) -> None:
        context = _multiprocessing_context()
        try:
            self._open_workspace()
        except OSError as error:
            raise ResourceError("could not create the temporary index") from error
        paths = [
            os.path.join(self._workspace.name, "side{}.sqlite3".format(side))
            for side in (0, 1)
        ]
        sources = [
            self._parallel_source(source, side)
            for side, source in enumerate((self._old, self._new))
        ]
        # Staged paths stay reopenable after indexing for the field-diff reread.
        self._sources = sources
        if self.config.field_diff and self.config.format == "json":
            # Reparsing a whole array to recover a few bodies dominates field
            # diff, so canonical bodies are staged while indexing instead.
            self._body_paths = [
                os.path.join(self._workspace.name, "bodies{}.jsonl".format(side))
                for side in (0, 1)
            ]
        body_paths = self._body_paths or (None, None)
        # `fork` inherits the compiled `--where` expression and every other
        # start method pickles it; either way the worker gets the config as it
        # stands here.
        workers = []
        try:
            for side, source in enumerate(sources):
                workers.append(_start_worker(context, paths[side], source, side, self.config, body_paths[side]))
            failed = _join_workers(workers)
        except BaseException:
            # Stop workers before the caller removes the workspace they write to.
            _stop_workers(workers)
            raise

        try:
            self._open_connection(os.path.join(self._workspace.name, "index.sqlite3"))
            if not failed:
                self._merge_worker_databases(paths)
        except (OSError, sqlite3.Error) as error:
            raise ResourceError("could not build the temporary index") from error
        finally:
            for path in paths:
                # Halve the peak workspace: the merged index is about the same
                # size as the two worker databases together, and the rest of
                # the run would otherwise hold both. Purely a disk-space
                # measure -- the workers have exited and the databases are
                # already detached, so nothing still holds these files open,
                # and `close()` would remove them regardless.
                with contextlib.suppress(OSError):
                    os.remove(path)

        if failed:
            # A worker exited non-zero, so its database holds only the records
            # read before it stopped; merging that would yield a well-formed
            # but silently truncated diff. Index sequentially instead: the same
            # input raises the same error here, with the exact message, line
            # and OLD-before-NEW ordering the sequential path always produced.
            # A failure that does not reproduce was transient, and this pass
            # simply succeeds.
            self._index(sources[0], 0, body_paths[0])
            self._index(sources[1], 1, body_paths[1])

    def _parallel_source(self, source: Any, side: int) -> str:
        if isinstance(source, (str, os.PathLike)):
            return os.fspath(source)

        path = os.path.join(self._workspace.name, "input{}".format(side))
        name = _SIDE_NAMES[side]
        try:
            with open(path, "wb") as destination:
                self._copy_parallel_source(source, destination, name)
        except OSError as error:
            raise ResourceError("could not write the temporary input") from error
        return path

    def _copy_parallel_source(self, source: Any, destination: Any, name: str) -> None:
        """
        Stage a stream so spawned workers and error recovery can reopen it.

        Stdin and arbitrary file-like objects are not reliably pickleable,
        reopenable, or seekable. Copying them in bounded chunks gives workers
        a path and preserves a complete source for the sequential recovery pass
        without loading the input into memory.
        """
        while True:
            try:
                chunk = source.read(1024 * 1024)
            except (OSError, EOFError, ValueError, RuntimeError) as error:
                raise InputError(
                    "invalid input ({})".format(type(error).__name__),
                    name,
                ) from error
            if not chunk:
                break
            if isinstance(chunk, str):
                chunk = chunk.encode(utf8)
            try:
                destination.write(chunk)
            except OSError as error:
                raise ResourceError("could not write the temporary input") from error

    def _merge_worker_databases(self, paths: Sequence[str]) -> None:
        tables = ["records", "duplicate_records"]
        if self.config.schema_diff:
            tables += ["schema_fields", "schema_objects"]
        for index, path in enumerate(paths):
            alias = "worker{}".format(index)
            # ATTACH and DETACH cannot run inside an open transaction, so each
            # worker database is merged in its own committed transaction.
            self._connection.execute(
                "ATTACH DATABASE ? AS {}".format(alias),
                (path,),
            )
            try:
                with self._connection:
                    for table in tables:
                        # Rows arrive already keyed by side and sorted by the
                        # worker's own primary key, so this is a C-level
                        # append into the merged B-tree.
                        self._connection.execute(
                            "INSERT INTO {0} SELECT * FROM {1}.{0}".format(table, alias),
                        )
            finally:
                self._connection.execute("DETACH DATABASE {}".format(alias))

    def _calculate_summary(self) -> Summary:
        # Derive the four record totals from a single identity join (matched
        # pairs, plus how many of them are content-equal) and two per-side range
        # counts, instead of running the join twice and two anti-joins. Every
        # access uses the (side, identity) primary key, and the arithmetic below
        # recovers added/deleted/modified without extra scans.
        row = self._connection.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM records WHERE side = 0),
                (SELECT COUNT(*) FROM records WHERE side = 1),
                matches.matched,
                matches.equal,
                (SELECT COUNT(*) FROM duplicate_records WHERE side = 0),
                (SELECT COUNT(*) FROM duplicate_records WHERE side = 1)
            FROM (
                SELECT
                    COUNT(*) AS matched,
                    COALESCE(
                        SUM(o.length = n.length AND o.digest = n.digest), 0
                    ) AS equal
                FROM records AS o
                JOIN records AS n
                  ON o.side = 0 AND n.side = 1 AND o.identity = n.identity
            ) AS matches
            """,
        ).fetchone()
        total_old, total_new, matched, equal, old_dups, new_dups = (int(value or 0) for value in row)
        added = total_new - matched
        deleted = total_old - matched
        modified = matched - equal
        schema = self._calculate_schema_summary() if self.config.schema_diff else None
        return Summary(
            equal,
            added,
            deleted,
            modified,
            old_dups,
            new_dups,
            schema=schema,
        )

    def _calculate_schema_summary(self) -> SchemaSummary:
        counts = dict.fromkeys(SchemaChangeOperation, 0)
        for change in self.schema_changes():
            counts[change.operation] += 1
        return SchemaSummary(
            fields_added=counts[SchemaChangeOperation.FIELD_ADDED],
            fields_removed=counts[SchemaChangeOperation.FIELD_REMOVED],
            types_changed=counts[SchemaChangeOperation.TYPES_CHANGED],
            nullability_changed=counts[SchemaChangeOperation.NULLABILITY_CHANGED],
            requiredness_changed=counts[SchemaChangeOperation.REQUIREDNESS_CHANGED],
        )

    def _store_field_bodies(self) -> None:
        """
        Keep the canonical OLD and NEW bodies of every modified identity.

        The index holds only fingerprints, so field patches need the contents
        again. JSONL sources are reread sequentially and only the modified
        lines are decoded; top-level arrays read the canonical bodies staged
        while indexing, so they are neither reparsed nor read twice. Every body
        must reproduce its indexed fingerprint: a source that changed between
        passes fails here, before any output.
        """
        try:
            self._store_modified_bodies()
        finally:
            for path in self._body_paths or ():
                # The staged bodies are as large as the normalized inputs and
                # are no longer needed once the modified ones are stored.
                with contextlib.suppress(OSError):
                    os.remove(path)

    def _store_modified_bodies(self) -> None:
        message = "could not write the temporary index"
        with _sqlite_resource(message):
            # A rowid table appends bodies in physical-line order; one index
            # built afterward serves the identity-ordered reads. Large bodies
            # inserted out of key order into a WITHOUT ROWID table cost
            # ~1.6x more in total, growing with the share of modified records.
            self._connection.execute(
                """
                CREATE TABLE field_bodies (
                    side INTEGER NOT NULL,
                    identity BLOB NOT NULL,
                    body BLOB NOT NULL
                )
                """,
            )
        if not self._require_summary().modified:
            return
        with _sqlite_resource(message):
            self._connection.execute(_FIELD_LINES_QUERY)
        for side, source in enumerate(self._sources):
            self._store_side_bodies(source, side)
        with _sqlite_resource(message), self._connection:
            self._connection.execute("DROP TABLE field_lines")
            self._connection.execute("CREATE UNIQUE INDEX field_bodies_identity ON field_bodies (side, identity)")

    def _store_side_bodies(self, source: str, side: int) -> None:
        name = _SIDE_NAMES[side]
        staged = None if self._body_paths is None else self._body_paths[side]

        def read(on_error: Callable[[int, Exception], None]) -> Generator[Any, None, None]:
            if staged is not None:
                # Staged lines are already canonical bodies.
                return _staged_bodies(staged)
            # Undecoded JSONL lines keep the reread cheap: only modified lines
            # are parsed.
            return _records(source, on_error, "jsonl", decode=_passthrough)

        parse = None if staged is not None else _INPUT_DECODER.decode
        self._read_source(
            read,
            lambda items: self._insert_field_bodies(items, side, name, parse),
            name,
            "could not write the temporary index",
        )

    def _insert_field_bodies(
        self,
        items: Iterable[Any],
        side: int,
        name: str,
        parse: Optional[Callable[[str], Any]],
    ) -> None:
        """Store the bodies of modified lines; `parse=None` means items are canonical bodies."""
        wanted = self._connection.execute(_SIDE_LINES_QUERIES[side])
        cursor = self._connection.cursor()
        pending = []
        pending_bytes = 0
        # Hoisted like in `_insert_records`: fixed for the whole reread.
        ignore_tree = self._ignore_tree
        insert_batch = _storage._INSERT_BATCH
        field_body_batch_bytes = _storage._FIELD_BODY_BATCH_BYTES
        target = next(wanted)
        for line, item in enumerate(items, start=1):
            if line != target[0]:
                continue
            try:
                if parse is None:
                    canonical = item
                else:
                    canonical = _canonical(_remove_ignored(parse(item), ignore_tree))
            except (TypeError, ValueError):
                canonical = None
            if canonical is None or _fingerprint(canonical) != (target[2], target[3]):
                raise InputError("source changed during comparison", name, line)
            pending.append((side, target[1], canonical))
            pending_bytes += len(canonical)
            if len(pending) >= insert_batch or pending_bytes >= field_body_batch_bytes:
                cursor.executemany(_FIELD_BODIES_INSERT, pending)
                pending.clear()
                pending_bytes = 0
            target = next(wanted, None)
            if target is None:
                break
        if target is not None:
            raise InputError("source changed during comparison", name)
        cursor.executemany(_FIELD_BODIES_INSERT, pending)


def _configuration(
    key: Union[str, Sequence[str]],
    ignore: Sequence[str],
    where: Optional[str],
    duplicates: Union[str, DuplicatePolicy],
    schema_diff: bool,
    schema_ignore: Sequence[str],
    input_format: str,
    missing_key: Union[str, MissingKeyPolicy] = MissingKeyPolicy.ERROR,
    field_diff: bool = False,
) -> DiffConfig:
    keys = (key,) if isinstance(key, str) else tuple(key)
    if not keys or any(not isinstance(name, str) or not name for name in keys):
        raise ConfigurationError("at least one non-empty identity field is required")
    if len(set(keys)) != len(keys):
        raise ConfigurationError("identity fields must not be repeated")
    keys = tuple(sorted(keys))
    ignores = tuple(dict.fromkeys(ignore))
    _ignore_tree(ignores, keys)
    schema_ignores = tuple(dict.fromkeys(schema_ignore))
    _ignore_tree(schema_ignores, ())
    if schema_ignores and not schema_diff:
        raise ConfigurationError("schema_ignore requires schema_diff=True")
    where_expression = None if where is None else _compile_where(where)

    try:
        duplicate_policy = DuplicatePolicy(duplicates)
    except ValueError as error:
        raise ConfigurationError("invalid duplicate policy {!r}".format(duplicates)) from error

    try:
        missing_key_policy = MissingKeyPolicy(missing_key)
    except ValueError as error:
        raise ConfigurationError("invalid missing-key policy {!r}".format(missing_key)) from error

    if input_format not in ("jsonl", "json"):
        raise ConfigurationError("invalid format {!r}".format(input_format))

    return DiffConfig(
        key=keys,
        ignore=ignores,
        where=where,
        duplicates=duplicate_policy,
        missing_key=missing_key_policy,
        where_expression=where_expression,
        schema_diff=schema_diff,
        schema_ignore=schema_ignores,
        format=input_format,
        field_diff=bool(field_diff),
    )


def diff(
    old: Any,
    new: Any,
    *,
    key: Union[str, Sequence[str]],
    ignore: Sequence[str] = (),
    where: Optional[str] = None,
    duplicates: Union[str, DuplicatePolicy] = DuplicatePolicy.ERROR,
    missing_key: Union[str, MissingKeyPolicy] = MissingKeyPolicy.ERROR,
    schema_diff: bool = False,
    schema_ignore: Sequence[str] = (),
    format: str = "jsonl",  # noqa: A002
    field_diff: bool = False,
) -> DiffResult:
    """Create a context-managed, disk-backed comparison."""
    config = _configuration(
        key,
        ignore,
        where,
        duplicates,
        schema_diff,
        schema_ignore,
        format,
        missing_key,
        field_diff,
    )
    return DiffResult(old, new, config)
