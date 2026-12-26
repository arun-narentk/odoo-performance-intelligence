"""Turn SQL text into one standard form, so queries differing only in values match.

This is a token reader for PostgreSQL text, not a SQL parser. See
docs/fingerprinting.md for the rules and their limits.
"""

import ast
import re
from dataclasses import dataclass

from opit.model import ValidationError

_TOKEN = re.compile(
    r"""
    (?P<space>\s+)
  | (?P<line_comment>--[^\n]*)
  | (?P<block_comment>/\*)
  | (?P<escape_string>[eE]'[^'\\]*+(?:(?:\\.|'')[^'\\]*+)*+')
  | (?P<string>(?:[bBxXnN]|[uU]&)?'[^']*+(?:''[^']*+)*+')
  | (?P<quoted>(?:[uU]&)?"[^"]*+(?:""[^"]*+)*+")
  | (?P<dollar>(?P<tag>\$(?:[^\W\d]\w*)?\$).*?(?P=tag))
  | (?P<param>%\(\w+\)s|%s|\$\d+)
  | (?P<percent>%%)
  | (?P<number>0[xX][0-9a-fA-F_]+|(?:\d[\d_]*(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<word>[^\W\d][\w$]*)
  | (?P<operator>::|->>|->|\#>>|\#>|<>|!=|<=|>=|\|\||@>|<@|&&|!~\*|!~|~\*|:=)
  | (?P<symbol>[^\s'"$])
    """,
    re.VERBOSE | re.DOTALL,
)

_PLACEHOLDER = "?"
_LIST = "?+"
_JSON_KEY_OPERATORS = {"->", "->>"}
_CLAUSE_END = {"limit", "offset", "for", "union", "intersect", "except", "having", "window", ";"}


class NormalizationError(ValidationError):
    """The text cannot be read as SQL."""


@dataclass(frozen=True, slots=True)
class Normalized:
    sql: str
    # True when the input had values written inside it, so it must not be shown.
    had_literals: bool


def normalize(template: str) -> Normalized:
    tokens, had_literals = _tokens(_decode(template))
    if not tokens:
        raise NormalizationError("template: no SQL found")
    return Normalized(_join(_collapse(tokens)), had_literals)


def _decode(template: str) -> str:
    """Odoo stores ``str(query)``. For byte strings that is ``b'...'``."""
    if template.startswith("Composed("):
        raise NormalizationError("template: a psycopg2 object, not SQL text")
    if not template.startswith(("b'", 'b"')):
        return template
    try:
        value = ast.literal_eval(template)  # reads a literal only, runs no code
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return template  # SQL bit-string syntax followed by more SQL
    if not isinstance(value, bytes):
        return template
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        # reading it as one string would give every such query the same id
        raise NormalizationError("template: bytes that are not UTF-8") from None


def _tokens(sql: str) -> tuple[list[str], bool]:
    tokens: list[str] = []
    had_literals = False
    depth = 0
    ordering_depth: int | None = None  # inside ORDER BY / GROUP BY
    position = 0
    while position < len(sql):
        match = _TOKEN.match(sql, position)
        if match is None:
            raise NormalizationError("template: unclosed quote or dollar string")
        kind, text = match.lastgroup, match[0]
        position = match.end()
        if kind in ("space", "line_comment"):
            continue
        if kind == "block_comment":
            position = _comment_end(sql, position)
            continue

        previous = tokens[-1] if tokens else ""
        if kind in ("string", "escape_string", "dollar"):
            # a JSON key names a field, so it is part of the query's structure
            if previous in _JSON_KEY_OPERATORS:
                tokens.append(text)
            else:
                tokens.append(_PLACEHOLDER)
                had_literals = True
        elif kind == "number":
            # ORDER BY 2 means "second column", not the value two
            if ordering_depth == depth and previous in ("by", ","):
                tokens.append(text)
            else:
                tokens.append(_PLACEHOLDER)
                had_literals = True
        elif kind == "param":
            tokens.append(_PLACEHOLDER)
        elif kind == "percent":
            tokens.append("%")
        elif kind == "quoted":
            tokens.append(_PLACEHOLDER if _is_savepoint_name(tokens) else text)
        elif kind == "word":
            word = text.lower()  # PostgreSQL ignores case of unquoted words
            if word == "by" and previous in ("order", "group"):
                ordering_depth = depth
            elif word in _CLAUSE_END and ordering_depth == depth:
                ordering_depth = None
            is_name = word != "savepoint" and _is_savepoint_name(tokens)
            tokens.append(_PLACEHOLDER if is_name else word)
        else:
            if text == "(":
                depth += 1
            elif text == ")":
                depth -= 1
                if ordering_depth is not None and depth < ordering_depth:
                    ordering_depth = None
            tokens.append(text)
    while tokens and tokens[-1] == ";":
        tokens.pop()
    return tokens, had_literals


def _comment_end(sql: str, position: int) -> int:
    """PostgreSQL block comments can be nested."""
    level = 1
    for match in re.compile(r"/\*|\*/").finditer(sql, position):
        level += 1 if match[0] == "/*" else -1
        if level == 0:
            return match.end()
    raise NormalizationError("template: unclosed comment")


def _is_savepoint_name(tokens: list[str]) -> bool:
    """Savepoint names are generated, so they differ on every call."""
    if not tokens:
        return False
    if tokens[-1] == "savepoint":
        return True
    return tokens[-2:] in (["rollback", "to"], ["release", "to"])


def _collapse(tokens: list[str]) -> list[str]:
    """Make the length of value lists and the number of rows irrelevant."""
    result: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        result.append(token)
        index += 1
        if token == "in" and tokens[index : index + 1] == [_PLACEHOLDER]:
            result += ["(", _LIST, ")"]  # psycopg2 expands "IN %s" to a list
            index += 1
        elif token == "in" or (token == "[" and result[-2:-1] == ["array"]):
            opening = "(" if token == "in" else "["
            if token == "in":
                if tokens[index : index + 1] != [opening]:
                    continue
                result.append(opening)
                index += 1
            end = _value_list_end(tokens, index, ")" if opening == "(" else "]")
            if end is not None:
                result.append(_LIST)
                index = end
        elif token == "values":
            end = _rows_end(tokens, index)
            if end is not None:
                result += ["(", _LIST, ")"]
                index = end
    return result


def _value_list_end(tokens: list[str], start: int, closing: str) -> int | None:
    """Index of ``closing`` when everything before it is a plain value."""
    index = start
    while index < len(tokens) and tokens[index] in (_PLACEHOLDER, "null", "default"):
        index += 1
        if tokens[index : index + 1] == [closing]:
            return index
        if tokens[index : index + 1] != [","]:
            return None
        index += 1
    return None


def _rows_end(tokens: list[str], start: int) -> int | None:
    """End of ``VALUES`` rows made only of values. Odoo passes one ``%s`` per row."""
    index, end = start, None
    while index < len(tokens):
        if tokens[index] == _PLACEHOLDER:
            index += 1
        elif tokens[index] == "(":
            closing = _value_list_end(tokens, index + 1, ")")
            if closing is None:
                return end
            index = closing + 1
        else:
            return end
        end = index
        if tokens[index : index + 1] != [","]:
            return end
        index += 1
    return end


def _join(tokens: list[str]) -> str:
    text = " ".join(tokens)
    return text.replace(" . ", ".").replace("( ", "(").replace(" )", ")").replace(" ,", ",")
