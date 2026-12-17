"""Shared JSON decoders and the canonical (sorted, exact-number) encoding."""

from decimal import Decimal
from typing import Any, Dict

import msgspec

utf8 = "utf-8"

_CANONICAL_ENCODER = msgspec.json.Encoder(decimal_format="number", order="sorted")

_INPUT_DECODER = msgspec.json.Decoder(float_hook=Decimal)

# Field patches split canonical objects into members kept as undecoded bytes.
_RAW_MEMBERS_DECODER = msgspec.json.Decoder(Dict[str, msgspec.Raw])

_OBJECT_START = ord("{")


def _canonical(value: Any) -> bytes:
    return _CANONICAL_ENCODER.encode(value)


def _canonical_text(value: Any) -> str:
    return _canonical(value).decode(utf8)
