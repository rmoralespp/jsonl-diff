"""JMESPath `--where` filter compilation."""

import re
from decimal import Decimal, InvalidOperation
from json.encoder import encode_basestring_ascii
from typing import Any, Dict

import jmespath
import msgspec
from jmespath import functions

from ._encoding import _INPUT_DECODER, utf8
from ._models import ConfigurationError

_WHERE_ENCODER = msgspec.json.Encoder(decimal_format="number")

_WHERE_ASCII_ESCAPES = re.compile(r"[^\x00-\x7e]+")


class _WhereParser(jmespath.parser.Parser):
    """Parse numeric literals exactly without changing JMESPath's shared cache."""

    _CACHE: Dict[str, Any] = {}

    def _parse(self, expression):
        self._source = expression
        return super()._parse(expression)

    def _token_nud_literal(self, token):
        if isinstance(token["value"], (float, list, dict)):
            # `end` holds a length, which can exclude the closing backtick at EOF.
            start = token["start"]
            literal = self._source[start + 1 : start + token["end"]].removesuffix("`")
            token = dict(token, value=_INPUT_DECODER.decode(literal.replace("\\`", "`")))
        return super()._token_nud_literal(token)


class _WhereFunctions(functions.Functions):
    """Recognize Decimal values as JMESPath numbers without float conversion."""

    def _get_allowed_pytypes(self, types):
        allowed, subtypes = super()._get_allowed_pytypes(types)
        if "float" in allowed:
            allowed.append("Decimal")
        return allowed, [subtype + ("Decimal",) if "float" in subtype else subtype for subtype in subtypes]

    def _convert_to_jmespath_type(self, pyobject):
        return "number" if pyobject == "Decimal" else super()._convert_to_jmespath_type(pyobject)

    @functions.signature({"types": []})
    def _func_type(self, arg):
        return "number" if isinstance(arg, Decimal) else super()._func_type(arg)

    @functions.signature({"types": []})
    def _func_to_number(self, arg):
        if isinstance(arg, Decimal):
            return arg
        if isinstance(arg, str):
            try:
                return int(arg)
            except ValueError:
                try:
                    value = Decimal(arg)
                except InvalidOperation:
                    return None
                return value if value.is_finite() else None
        return super()._func_to_number(arg)

    @functions.signature({"types": []})
    def _func_to_string(self, arg):
        if isinstance(arg, str):
            return arg
        text = _WHERE_ENCODER.encode(arg).decode(utf8)
        if text.isascii() and "\x7f" not in text:
            return text
        return _WHERE_ASCII_ESCAPES.sub(lambda match: encode_basestring_ascii(match[0])[1:-1], text)

    @functions.signature({"types": ["number"]})
    def _func_abs(self, arg):
        return arg.copy_abs() if isinstance(arg, Decimal) else super()._func_abs(arg)

    @functions.signature({"types": ["array-number"]})
    def _func_avg(self, arg):
        return Decimal(sum(arg)) / len(arg) if arg else None


_WHERE_OPTIONS = jmespath.Options(custom_functions=_WhereFunctions())


def _compile_where(expression: str) -> Any:
    try:
        return _WhereParser().parse(expression)
    except (jmespath.exceptions.JMESPathError, msgspec.DecodeError, InvalidOperation) as error:
        raise ConfigurationError("invalid --where expression {!r}: {}".format(expression, error)) from error
