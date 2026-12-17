"""Record readers for JSONL and top-level JSON array sources."""

from typing import Any, Callable, Generator, Iterator

import ijson
import jsonl

from ._encoding import _INPUT_DECODER


class _TopLevelArrayReader:
    """Validate the root value without interrupting ijson's native items pipeline."""

    __slots__ = ("_stream", "_validated")

    def __init__(self, stream: Any):
        self._stream = stream
        self._validated = False

    def read(self, size: int = -1) -> Any:
        data = self._stream.read(size)
        if not self._validated and data:
            # ijson probes streams with read(0), and leading JSON whitespace may
            # span chunks, so wait until the first non-whitespace token arrives.
            whitespace = " \t\r\n" if isinstance(data, str) else b" \t\r\n"
            valid_non_array = '{"-0123456789tfn' if isinstance(data, str) else b'{"-0123456789tfn'
            token = data.lstrip(whitespace)
            if token:
                # Reject valid non-array roots with the existing error; unknown
                # starters pass through so ijson preserves its detailed syntax errors.
                if token[0] in valid_non_array:
                    raise ValueError("expected a top-level JSON array")
                self._validated = True
        # Validation only inspects data; the native parser receives the original chunk.
        return data


def _array_records(source: Any) -> Iterator[Any]:
    with jsonl.open_stream(source) as stream:
        # Passing the stream directly keeps parsing and item construction in yajl2_c;
        # feeding parse() events into items() would rebuild every record in Python.
        yield from ijson.items(_TopLevelArrayReader(stream), "item", use_float=False)


def _records(
    source: Any,
    on_error: Any,
    input_format: str,
    decode: Callable[[str], Any] = _INPUT_DECODER.decode,
) -> Generator[Any, None, None]:
    """Iterate source records; `decode` applies to JSONL lines only, arrays arrive decoded."""
    if input_format == "json":
        yield from _array_records(source)
    else:
        # Non-integer numbers become Decimal while integers stay native `int`, preserving their parsed representation.
        # Duplicate keys use last-wins.
        yield from jsonl.load(source, cls=decode, _on_error=on_error)
