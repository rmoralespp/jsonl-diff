"""Bounded properties of the JSONL comparison API."""

import io
import json
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from jsonl_diff import ChangeOperation, DuplicateKeyError, InputError, Summary, _result, diff


@pytest.fixture(scope="module", autouse=True)
def sequential_indexing():
    # Use the library's sequential fallback instead of spawning two processes per example.
    with patch.object(_result, "_start_worker") as start:
        start.return_value.exitcode = 1
        yield


values = st.recursive(
    st.one_of(
        st.none(),
        st.booleans(),
        st.integers(),
        st.floats(allow_nan=False, allow_infinity=False),
        st.text(max_size=20),
        st.sampled_from([10**100, -1e-300, 1e300]),
    ),
    lambda children: st.lists(children, max_size=3) | st.dictionaries(st.text(max_size=8), children, max_size=3),
    max_leaves=8,
)
records = st.fixed_dictionaries({"id": st.integers() | st.text(max_size=12), "value": values})
bounded = settings(max_examples=25, deadline=None)


def datasets(min_size=0):
    return st.lists(records, min_size=min_size, max_size=6, unique_by=lambda record: record["id"])


def jsonl(rows, tail=""):
    lines = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    return io.StringIO(lines + tail)


@bounded
@given(datasets())
def test_dataset_matches_itself(rows):
    with diff(jsonl(rows), jsonl(rows), key="id") as result:
        assert result.summary == Summary(equal=len(rows), added=0, deleted=0, modified=0)
        assert list(result.changes()) == []


@bounded
@given(datasets(min_size=2), st.data())
def test_record_order_does_not_change_the_modified_identity(rows, data):
    # A real edit makes matching the right identity observable even after a shuffle.
    edited = {**rows[0], "edited": True}
    shuffled = data.draw(st.permutations([edited, *rows[1:]]))
    with diff(jsonl(rows), jsonl(shuffled), key="id") as result:
        assert result.summary == Summary(equal=len(rows) - 1, added=0, deleted=0, modified=1)
        (change,) = result.changes()
        assert change.operation == ChangeOperation.MODIFIED
        assert change.key == (edited["id"],)
        assert change.new_line == shuffled.index(edited) + 1


@bounded
@given(datasets(min_size=1), st.data())
def test_record_order_alone_changes_nothing(rows, data):
    shuffled = data.draw(st.permutations(rows))
    with diff(jsonl(rows), jsonl(shuffled), key="id") as result:
        assert result.summary == Summary(equal=len(rows), added=0, deleted=0, modified=0)
        assert list(result.changes()) == []


@pytest.mark.parametrize("defect", ["truncated", "missing", "null", "duplicate"])
@settings(max_examples=6, deadline=None)
@given(rows=datasets(min_size=1))
def test_invalid_record_reports_its_location(defect, rows):
    first = json.dumps(rows[0])
    last = {
        "truncated": first[:-1],
        "missing": json.dumps({"value": rows[0]["value"]}),
        "null": '{"id":null}',
        "duplicate": first,
    }[defect]
    with pytest.raises(InputError) as caught, diff(jsonl(rows), jsonl(rows, tail=last), key="id"):
        pass

    assert caught.value.source == "NEW"
    if defect == "duplicate":
        assert isinstance(caught.value, DuplicateKeyError)
        assert caught.value.key == (rows[0]["id"],)
        assert caught.value.lines == (1, len(rows) + 1)
    else:
        assert caught.value.line == len(rows) + 1
