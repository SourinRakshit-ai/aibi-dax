"""Recursive-descent parser: DAX expression text to a small AST.

Issue #1 groundwork — the tokenizer sees calls as flat token streams; this
module reduces the same tokens to a tree so rules and tools can reason about
argument positions and nesting instead of regex fragments.

Precedence, loosest binding first: `||`, `&&`, comparison and `IN` (left-assoc),
`+ -`, `&`, `* /`, `^` (right-assoc, binds tighter than unary minus — so
`-2 ^ 2` is `-(2 ^ 2)` as in DAX/Python), `unary - +`, primary (calls,
refs, list literals,
parenthesization). The parser is
permissive: it accepts a syntactic superset of real DAX (e.g. `%` symbols) so
lint never crashes on odd-but-parseable text; genuinely unreducible sequences
raise ParseError.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .lexer import Token, tokenize, unterminated


class ParseError(ValueError):
    """The token sequence cannot be reduced to one expression."""


@dataclass(frozen=True)
class Literal:
    """A number (`3`, `0.1`) or string literal (`\"Q\"`)."""

    text: str


@dataclass(frozen=True)
class ColumnRef:
    """`[Column Name]`, brackets stripped."""

    name: str


@dataclass(frozen=True)
class QualifiedColumn:
    """A fully-qualified `'Table'[Column]` reference."""

    table: str  # quote marks preserved
    name: str   # brackets stripped


@dataclass(frozen=True)
class TableRef:
    """A quoted table argument, quote marks preserved (`'Sales'`)."""

    name: str


@dataclass(frozen=True)
class Ident:
    """A bare identifier that is not a call or a column."""

    name: str


@dataclass(frozen=True)
class Call:
    """`NAME(arg1, ..., argN)` with parsed arguments."""

    name: str
    args: tuple[Node, ...]


@dataclass(frozen=True)
class Binary:
    """An infix operator application."""

    op: str
    left: Node
    right: Node


@dataclass(frozen=True)
class List:
    """`{ item1, item2, ... }` — a DAX list literal, items are expressions."""

    items: tuple[Node, ...]


@dataclass(frozen=True)
class Unary:
    """A prefix operator application (`-x`, `+x`, `!`)."""

    op: str
    operand: Node


@dataclass(frozen=True)
class Var:
    """One `VAR name = value` assignment inside a block.

    DAX chains several assignments before a single RETURN; a full block
    nests Var nodes in a left spine (the first assignment's `value` holds
    the next assignment, and the deepest one's `value` holds the RETURN
    expression).
    """

    name: str
    value: Node
    body: Node


@dataclass(frozen=True)
class Omitted:
    """An empty argument slot, as in `IF(c,, 1)` or `RANKX(t, e,, DESC)`."""


Node = (
    Literal
    | ColumnRef
    | QualifiedColumn
    | TableRef
    | Ident
    | Call
    | Binary
    | List
    | Unary
    | Var
    | Omitted
)

# Precedence ladder: index binds looser -> tighter. IN is a word token, but
# DAX places it with the comparison operators, so it shares their level.
_LEVELS: tuple[tuple[str, ...], ...] = (
    ("||",),
    ("&&",),
    ("=", "==", "<>", "<", ">", "<=", ">=", "IN"),
    ("+", "-"),
    ("&",),
    ("*", "/", "%"),
    ("^",),
)
_POWER_LEVEL = len(_LEVELS) - 1  # index of the `^` level


def _column_name(raw: str) -> str:
    """Strip the outer brackets and unescape the `]]` -> `]` escapes."""
    return raw[1:-1].strip().replace("]]", "]")


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self._toks = tokens
        self._i = 0

    def _peek(self) -> Token | None:
        if self._i < len(self._toks):
            return self._toks[self._i]
        return None

    def _next(self) -> Token:
        tok = self._peek()
        if tok is None:
            raise ParseError("unexpected end of expression (at end of input)")
        self._i += 1
        return tok

    def _error(self, why: str) -> ParseError:
        tok = self._peek()
        if tok is None:
            where = "end of expression"
        else:
            where = f"near {tok.value!r} at char {tok.pos}"
        return ParseError(f"{why} ({where}, token {self._i})")

    def parse(self) -> Node:
        node = self._expr()
        if self._peek() is not None:
            raise self._error("dangling tokens after expression")
        return node

    def _expr(self, level: int = 0) -> Node:
        if level == len(_LEVELS):
            return self._unary()
        left = self._expr(level + 1)
        while (tok := self._peek()) is not None and (
            tok.value in _LEVELS[level]
            or (tok.kind == "word" and tok.value.upper() in _LEVELS[level])
        ):
            op = self._next().value.upper()
            # `^` is right-associative: 2 ^ 3 ^ 4 is 2 ^ (3 ^ 4)
            right = self._expr(level) if op == "^" else self._expr(level + 1)
            left = Binary(op=op, left=left, right=right)
        return left

    def _unary(self) -> Node:
        tok = self._peek()
        if tok is not None and tok.kind == "word" and tok.value.upper() == "NOT":
            # `NOT` is a keyword operator, not a table qualifier or function.
            self._next()
            return Unary(op="NOT", operand=self._unary())
        if tok is not None and tok.kind == "symbol" and tok.value in ("-", "+", "!"):
            sign = self._next().value
            if sign == "!":
                # `!` binds tighter than everything except calls — plain unary
                return Unary(op=sign, operand=self._unary())
            # unary minus/plus grabs the whole `^` chain, like DAX/Python:
            # -2 ^ 2 is -(2 ^ 2), not (-2) ^ 2
            return Unary(op=sign, operand=self._expr(_POWER_LEVEL))
        return self._primary()

    def _primary(self) -> Node:
        tok = self._next()
        if tok.kind == "number":
            return Literal(text=tok.value)
        if tok.kind == "string":
            return Literal(text=tok.value)
        if tok.kind == "column":
            return ColumnRef(name=_column_name(tok.value))
        if tok.kind == "table":
            nxt = self._peek()
            if nxt is not None and nxt.kind == "column":
                self._next()
                return QualifiedColumn(table=tok.value, name=_column_name(nxt.value))
            return TableRef(name=tok.value)
        if tok.kind == "word":
            if tok.value.upper() == "VAR":
                return self._var_block()
            nxt = self._peek()
            if nxt is not None and nxt.value == "(":
                return self._call(name=tok.value)
            if nxt is not None and nxt.kind == "column":
                self._next()
                return QualifiedColumn(table=tok.value, name=_column_name(nxt.value))
            return Ident(name=tok.value)
        if tok.kind == "symbol" and tok.value == "(":
            inner = self._expr()
            closing = self._peek()
            if closing is not None and closing.value == ")":
                self._next()
                return inner
            raise self._error("expected ')'")
        if tok.kind == "symbol" and tok.value == "{":
            return self._list()
        # Number, string, column, table, word or paren-expr all reduce above;
        # anything else cannot start an expression.
        raise self._error("expected number, string, column, word or '('")

    def _list(self) -> Node:
        """`{ expr, expr, … }` — comma-separated items, any expression each."""
        # The '{' was already consumed by _primary.
        if self._peek() is not None and self._peek().value == "}":  # type: ignore[union-attr]
            self._next()
            return List(items=())
        items: list[Node] = []
        while True:
            items.append(self._list_item())
            sep = self._peek()
            if sep is None:
                raise self._error("unterminated { … } list")
            if sep.value == ",":
                self._next()
                continue
            if sep.value == "}":
                self._next()
                return List(items=tuple(items))
            raise self._error("expected ',' or '}' inside { … }")

    def _list_item(self) -> Node:
        """One `{ … }` item: an expression, or a `(a, b, …)` row tuple."""
        start = self._i
        opener = self._peek()
        if opener is not None and opener.value == "(":
            self._next()
            first = self._expr()
            sep = self._peek()
            if sep is not None and sep.value == ",":
                row = [first]
                while (sep := self._peek()) is not None and sep.value == ",":
                    self._next()
                    row.append(self._expr())
                closing = self._peek()
                if closing is None or closing.value != ")":
                    raise self._error("expected ')' to close a row tuple")
                self._next()
                return List(items=tuple(row))
            self._i = start  # a plain parenthesised expression
        return self._expr()

    def _var_block(self) -> Var:
        """`VAR name = value [VAR …] RETURN body` — assignments chain left."""
        name_tok = self._next()
        if name_tok.kind != "word" or name_tok.value.upper() == "RETURN":
            raise self._error("expected a variable name after VAR")
        start = self._peek()
        if start is None or start.value != "=":
            raise self._error(f"expected '=' after VAR {name_tok.value}")
        self._next()  # consume '='
        value = self._expr()
        nxt = self._peek()
        if nxt is None:
            raise self._error("expected RETURN after the VAR assignment")
        if nxt.kind == "word" and nxt.value.upper() == "VAR":
            return Var(name=name_tok.value, value=value, body=self._primary())
        if not (nxt.kind == "word" and nxt.value.upper() == "RETURN"):
            raise self._error("expected RETURN (or another VAR) after the assignment")
        self._next()  # consume RETURN
        return Var(name=name_tok.value, value=value, body=self._expr())

    def _call(self, name: str) -> Node:
        self._next()  # consume the '(' we peeked
        args: list[Node] = []
        if self._peek() is not None and self._peek().value == ")":  # type: ignore[union-attr]
            self._next()
            return Call(name=name, args=())
        while True:
            slot = self._peek()
            if slot is not None and slot.value in (",", ")"):
                args.append(Omitted())
            else:
                args.append(self._expr())
            sep = self._peek()
            if sep is None:
                raise self._error(f"unterminated arguments of {name}(…")
            if sep.value == ",":
                self._next()
                continue
            if sep.value == ")":
                self._next()
                return Call(name=name, args=tuple(args))
            raise self._error(f"expected ',' or ')' inside {name}(…")


_MAX_TREE_DEPTH = 300


def _too_deep(root: Node) -> bool:
    """True when the tree is deeper than the recursive rule walkers can follow."""
    stack: list[tuple[Node, int]] = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > _MAX_TREE_DEPTH:
            return True
        match node:
            case Call(args=children) | List(items=children):
                stack.extend((child, depth + 1) for child in children)
            case Binary(left=left, right=right):
                stack.append((left, depth + 1))
                stack.append((right, depth + 1))
            case Unary(operand=operand):
                stack.append((operand, depth + 1))
            case Var(value=value, body=body):
                stack.append((value, depth + 1))
                stack.append((body, depth + 1))
    return False


@lru_cache(maxsize=512)
def parse(expr: str) -> Node:
    """Reduce a DAX expression string to one AST node tree.

    Memoized: every AST rule parses the expression it inspects, so one
    `lint_expression` call reparses up to once per rule without the cache.
    Trees are frozen dataclasses — safe to share across callers.
    """
    problem = unterminated(expr)
    if problem is not None:
        raise ParseError(problem)
    try:
        tree = _Parser(tokenize(expr)).parse()
    except RecursionError:
        raise ParseError("expression is nested too deeply to parse") from None
    if _too_deep(tree):
        raise ParseError("expression is nested too deeply to parse")
    return tree
