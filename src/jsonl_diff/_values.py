"""Identities, JSON Pointers, ignore trees, field patches, and schema profiling."""

import hashlib
from decimal import Decimal
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

import msgspec

from ._encoding import _INPUT_DECODER, _OBJECT_START, _RAW_MEMBERS_DECODER, _canonical
from ._models import ConfigurationError, FieldChange, FieldOperation, IdentityKey, MissingKeyPolicy

_MISSING = object()

_SCHEMA_TYPE_INDEXES = {
    "boolean": 3,
    "integer": 4,
    "number": 5,
    "string": 6,
    "object": 7,
    "array": 8,
}

# Exact-class lookup for the parsed types; the decoder parses every non-integer
# number as Decimal, which falls back to `_decimal_schema_type` to decide
# integer versus number.
_SCHEMA_TYPE_INDEX_BY_CLASS = {
    bool: _SCHEMA_TYPE_INDEXES["boolean"],
    int: _SCHEMA_TYPE_INDEXES["integer"],
    str: _SCHEMA_TYPE_INDEXES["string"],
    dict: _SCHEMA_TYPE_INDEXES["object"],
    list: _SCHEMA_TYPE_INDEXES["array"],
}


def _fingerprint(canonical: bytes) -> Tuple[int, bytes]:
    return len(canonical), hashlib.sha256(canonical).digest()


def _pointer_child(path: str, token: str) -> str:
    # Most member names need no escaping, so skip the replacements for them.
    if "~" in token or "/" in token:
        token = token.replace("~", "~0").replace("/", "~1")
    return path + "/" + token


def _field_keys(old: Dict[str, Any], new: Dict[str, Any]) -> Iterator[str]:
    old_keys = old.keys()
    # Bodies are decoded from canonical bytes, so equal key sets are already sorted.
    return iter(old if old_keys == new.keys() else sorted(old_keys | new.keys()))


def _field_operations(
    old: bytes,
    new: bytes,
    members: Callable[[Any], Dict[str, msgspec.Raw]] = _RAW_MEMBERS_DECODER.decode,
) -> Iterator[Tuple[FieldOperation, str, Optional[msgspec.Raw], Optional[msgspec.Raw]]]:
    """
    Yield the RFC 6902 operations turning canonical object `old` into `new`.

    Each operation is `(op, path, old, value)` with `old`/`value` left as the
    raw canonical member bytes (`None` when absent). Objects recurse; arrays
    and scalars are replaced atomically. Every member of a canonical encoding
    is itself canonical, so members are compared as raw bytes: equality is
    representation-sensitive like record comparison (`1`, `1.0`, `1.00`, and
    `true` all differ). Nested objects are traversed with an explicit stack,
    depth first, so any depth accepted while indexing is also accepted here.
    """
    old_members, new_members = members(old), members(new)
    stack: List[Tuple[str, Dict[str, msgspec.Raw], Dict[str, msgspec.Raw], Iterator[str]]] = [
        ("", old_members, new_members, _field_keys(old_members, new_members)),
    ]
    while stack:
        path, old_object, new_object, keys = stack[-1]
        for key in keys:
            before = old_object.get(key)
            after = new_object.get(key)
            if before == after:
                continue
            if before is None:
                yield FieldOperation.ADD, _pointer_child(path, key), None, after
            elif after is None:
                yield FieldOperation.REMOVE, _pointer_child(path, key), before, None
            elif memoryview(before)[0] == _OBJECT_START and memoryview(after)[0] == _OBJECT_START:
                old_child, new_child = members(before), members(after)
                stack.append((_pointer_child(path, key), old_child, new_child, _field_keys(old_child, new_child)))
                break
            else:
                yield FieldOperation.REPLACE, _pointer_child(path, key), before, after
        else:
            stack.pop()


def _field_patch(old: bytes, new: bytes, decode: Callable[[Any], Any] = _INPUT_DECODER.decode) -> list:
    """Return the `FieldChange` operations turning canonical `old` into `new`; only changed values are decoded."""
    return [
        FieldChange(op, path, None if before is None else decode(before), None if after is None else decode(after))
        for op, path, before, after in _field_operations(old, new)
    ]


def _field_patch_json(old: bytes, new: bytes, count: Callable[[FieldOperation, str], None]) -> bytes:
    """
    Return the details-report JSON array of `_field_patch(old, new)` without decoding values.

    Changed members are already canonical, so they are spliced verbatim into
    operations whose members follow the canonical (sorted) key order.
    """
    parts = []
    # `msgspec.Raw` supports the buffer protocol that `%b` accepts, but its stubs do not say so.
    for op, path, before, after in _field_operations(old, new):
        count(op, path)
        if op is FieldOperation.ADD:
            parts.append(b'{"op":"add","path":%b,"value":%b}' % (_canonical(path), after))  # type: ignore[str-format]
        elif op is FieldOperation.REMOVE:
            parts.append(b'{"old":%b,"op":"remove","path":%b}' % (before, _canonical(path)))  # type: ignore[str-format]
        else:
            parts.append(
                b'{"old":%b,"op":"replace","path":%b,"value":%b}'
                % (before, _canonical(path), after),  # type: ignore[str-format]
            )
    return b"[" + b",".join(parts) + b"]"


def _decimal_schema_type(value: Decimal) -> str:
    return "integer" if value == value.to_integral_value() else "number"


def _profile_schema(
    record: Dict[str, Any],
    ignore_tree: Dict[str, Any],
    fields: Dict[Tuple[str, str], Any],
    objects: Dict[str, int],
):
    """
    Accumulate observed field counts for one record.

    Fields are keyed by ``(parent_path, name)`` so JSON Pointers are built once
    per distinct field at flush time instead of once per occurrence.
    """
    object_index = _SCHEMA_TYPE_INDEXES["object"]
    stack = [("", record, ignore_tree)]
    while stack:
        path, value, tree = stack.pop()
        objects[path] = objects.get(path, 0) + 1
        for name, item in value.items():
            child_tree = tree.get(name) if tree else None
            if child_tree is not None:
                if _MISSING in child_tree:
                    continue
                if isinstance(item, list):
                    raise ValueError("schema ignore paths may not traverse arrays")
            counts = fields.get((path, name))
            if counts is None:
                counts = [path, 0, 0, 0, 0, 0, 0, 0, 0]
                fields[(path, name)] = counts
            counts[1] += 1
            if item is None:
                counts[2] += 1
                continue
            index = _SCHEMA_TYPE_INDEX_BY_CLASS.get(type(item))
            if index is None:
                index = _SCHEMA_TYPE_INDEXES[_decimal_schema_type(item)]
            counts[index] += 1
            if index == object_index:
                stack.append((_pointer_child(path, name), item, child_tree or {}))


def _parse_pointer(pointer: str) -> Tuple[str, ...]:
    if not pointer.startswith("/") or pointer == "/":
        if pointer == "/":
            return ("",)
        raise ConfigurationError("ignore paths must be non-empty RFC 6901 JSON Pointers")

    tokens = []
    for token in pointer[1:].split("/"):
        index = 0
        decoded = []
        while index < len(token):
            if token[index] != "~":
                decoded.append(token[index])
                index += 1
            elif index + 1 >= len(token) or token[index + 1] not in "01":
                raise ConfigurationError("invalid JSON Pointer escape in {!r}".format(pointer))
            else:
                decoded.append("/" if token[index + 1] == "1" else "~")
                index += 2
        tokens.append("".join(decoded))
    return tuple(tokens)


def _ignore_tree(paths: Sequence[str], keys: Sequence[str]) -> Dict[str, Any]:
    tree: Dict[Any, Any] = dict()
    for pointer in paths:
        tokens = _parse_pointer(pointer)
        if len(tokens) == 1 and tokens[0] in keys:
            raise ConfigurationError("identity field {!r} cannot be ignored".format(tokens[0]))
        node = tree
        for token in tokens:
            node = node.setdefault(token, {})
        node[_MISSING] = True
    return tree


def _remove_ignored(value: Any, tree: Dict[str, Any]) -> Any:
    if not tree:
        return value
    if isinstance(value, list):
        raise ValueError("ignore paths may not traverse arrays")
    if not isinstance(value, dict):
        return value
    result = {}
    for name, item in value.items():
        child = tree.get(name)
        if child is None:
            result[name] = item
        elif _MISSING not in child:
            result[name] = _remove_ignored(item, child)
    return result


def _identity(
    record: Dict[str, Any],
    keys: Sequence[str],
    missing_key: MissingKeyPolicy = MissingKeyPolicy.ERROR,
) -> IdentityKey:
    composite = len(keys) > 1
    values = []
    for name in keys:
        if name not in record:
            if missing_key != MissingKeyPolicy.NULL:
                raise ValueError("missing identity field {!r}".format(name))
            value = None
        else:
            value = record[name]

        if value is None:
            # Composite identities may contain null components; uniqueness is
            # still enforced on the complete identity tuple. A single-field
            # identity may not be null, since that would collapse every null
            # record into one indistinguishable identity.
            if not composite:
                raise ValueError("identity field {!r} must not be null for a single-field identity".format(name))

        values.append(value)
    return tuple(values)
