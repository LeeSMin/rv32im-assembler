"""Source lines, literals, and integer expressions."""

import re
from dataclasses import dataclass


class AssemblyError(ValueError):
    """A diagnostic that can be associated with a source line."""


class UndefinedSymbol(AssemblyError):
    def __init__(self, name):
        super().__init__(f"undefined symbol '{name}'")


IDENTIFIER = r"[A-Za-z_.][A-Za-z0-9_.]*"
LABEL = re.compile(rf"({IDENTIFIER})\s*:\s*")
QUOTED = r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
SOURCE_TOKEN = re.compile(rf"{QUOTED}|[#(),'\x22]")
TOKEN = re.compile(rf"{QUOTED}|0[xX][0-9A-Fa-f]+|0[bB][01]+|[0-9]+|{IDENTIFIER}|<<|>>|[()+\-~&|^*/]")
PRECEDENCE = {"|": 1, "^": 2, "&": 3, "<<": 4, ">>": 4, "+": 5, "-": 5, "*": 6, "/": 6}
ESCAPES = {"0": "\0", "n": "\n", "t": "\t", "r": "\r", "b": "\b",
           "\\": "\\", '"': '"', "'": "'"}


@dataclass(frozen=True)
class SourceLine:
    number: int
    original: str
    labels: tuple[str, ...]
    mnemonic: str
    operands: tuple[str, ...]


def require_count(operands, count):
    if len(operands) != count:
        raise AssemblyError(f"expected {count} operand(s), got {len(operands)}")


def parse_line(number, original):
    comment_start = len(original)
    for match in SOURCE_TOKEN.finditer(original):
        if match[0] == "#":
            comment_start = match.start()
            break
        if match[0] in ("'", '"'):
            raise AssemblyError("unterminated quoted literal")

    remaining = original[:comment_start].strip()
    labels = []
    while match := LABEL.match(remaining):
        labels.append(match[1])
        remaining = remaining[match.end():]
    fields = remaining.split(None, 1)
    mnemonic = fields[0].lower() if fields else ""
    operands = split_operands(fields[1]) if len(fields) == 2 else ()
    return SourceLine(number, original, tuple(labels), mnemonic, operands)


def split_operands(text):
    operands = []
    start = depth = 0
    for match in SOURCE_TOKEN.finditer(text):
        if match[0] == "(":
            depth += 1
        elif match[0] == ")":
            depth -= 1
            if depth < 0:
                raise AssemblyError("unmatched closing parenthesis")
        elif match[0] == "," and depth == 0:
            operands.append(text[start:match.start()].strip())
            start = match.end()
    if depth:
        raise AssemblyError("unclosed parenthesis")
    operands.append(text[start:].strip())
    if not all(operands):
        raise AssemblyError("empty operand")
    return tuple(operands)


def quoted_value(token, quote):
    if token[:1] != quote or not re.fullmatch(QUOTED, token):
        raise AssemblyError(f"expected a {quote}-quoted literal")

    def replace_escape(match):
        escape = match[1]
        if escape not in ESCAPES:
            raise AssemblyError(f"unsupported escape sequence '\\{escape}'")
        return ESCAPES[escape]

    return re.sub(r"\\(.)", replace_escape, token[1:-1])


def tokenize_expression(text):
    tokens = []
    cursor = 0
    for match in TOKEN.finditer(text):
        if text[cursor:match.start()].strip():
            raise AssemblyError(f"invalid expression '{text}'")
        tokens.append(match[0])
        cursor = match.end()
    if not tokens or text[cursor:].strip():
        raise AssemblyError(f"invalid expression '{text}'")
    return tokens


def apply_operator(operator, left, right):
    if operator == "+":
        return left + right
    if operator == "-":
        return left - right
    if operator == "*":
        return left * right
    if operator == "/":
        if right == 0:
            raise AssemblyError("division by zero in expression")
        quotient = abs(left) // abs(right)
        return -quotient if (left < 0) != (right < 0) else quotient
    if operator == "&":
        return left & right
    if operator == "^":
        return left ^ right
    if operator == "|":
        return left | right
    if not 0 <= right <= 63:
        raise AssemblyError("shift count must be in 0..63")
    return left << right if operator == "<<" else left >> right


def evaluate(text, lookup, address_names=frozenset()):
    """Return the value and whether the expression used an address symbol."""
    tokens = iter(tokenize_expression(text))
    current = next(tokens, None)
    has_address = False

    def consume():
        nonlocal current
        token = current
        current = next(tokens, None)
        return token

    def parse(minimum):
        nonlocal has_address
        token = consume()
        if token == "(":
            left = parse(1)
            if consume() != ")":
                raise AssemblyError("expected closing parenthesis in expression")
        elif token in ("+", "-", "~"):
            left = parse(7)
            if token == "-":
                left = -left
            elif token == "~":
                left = ~left
        elif token is None:
            raise AssemblyError("missing expression operand")
        elif token.startswith("'"):
            character = quoted_value(token, "'")
            if len(character) != 1:
                raise AssemblyError("character literal must contain one character")
            left = ord(character)
        elif token[0].isdigit():
            base = 0 if token[:2].lower() in ("0x", "0b") else 10
            try:
                left = int(token, base)
            except ValueError as exc:
                raise AssemblyError(f"invalid integer '{token}'") from exc
        elif re.fullmatch(IDENTIFIER, token):
            left = lookup(token)
            has_address |= token in address_names
        else:
            raise AssemblyError(f"unexpected token '{token}' in expression")

        while (precedence := PRECEDENCE.get(current, 0)) >= minimum:
            operator = consume()
            left = apply_operator(operator, left, parse(precedence + 1))
        return left

    try:
        value = parse(1)
    except RecursionError as exc:
        raise AssemblyError("expression is nested too deeply") from exc
    if current is not None:
        raise AssemblyError(f"unexpected token '{current}' in expression")
    return value, has_address
