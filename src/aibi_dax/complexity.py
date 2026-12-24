"""Complexity metrics for DAX expressions.

Weights and thresholds are heuristics tuned so that a typical measure keeps a
low score while iterator-heavy switch-stairs stand out clearly (see tests).
"""

from __future__ import annotations

from .iterators import WEIGHTED_ITERATORS
from .lexer import strip_comments, tokenize
from .model_io import Measure, Model

ITERATORS = WEIGHTED_ITERATORS


_NOT_CALLS = frozenset({"RETURN", "IN"})  # keywords that may precede a parenthesis


def count_functions(expr: str) -> int:
    """Number of function-call sites, identified by WORD( adjacency."""
    if "(" not in expr:
        return 0
    toks = tokenize(expr)
    return sum(
        1 for i, t in enumerate(toks)
        if t.kind == "word"
        and i + 1 < len(toks)
        and toks[i + 1].value == "("
        and t.value.upper() not in _NOT_CALLS
    )


def paren_depth(expr: str) -> int:
    """Maximal nesting depth of parentheses, matching brackets ignored.

    Counts parenthesis tokens only, so delimiters inside string
    literals, quoted table names and bracketed columns never add depth.
    """
    depth = 0
    worst = 0
    for tok in tokenize(expr):
        if tok.kind != "symbol":
            continue
        if tok.value == "(":
            depth += 1
            worst = max(worst, depth)
        elif tok.value == ")":
            depth = max(0, depth - 1)
    return worst


def count_iterators(expr: str) -> int:
    """Number of row-iterator call sites, token-based.

    String literals, quoted table names, bracketed columns and comments
    are separate tokens, so iterator names inside them are not calls.
    """
    toks = tokenize(expr)
    return sum(
        1 for i, t in enumerate(toks)
        if t.kind == "word"
        and t.value.upper() in ITERATORS
        and i + 1 < len(toks)
        and toks[i + 1].value == "("
    )


def report(expr: str) -> dict[str, int]:
    """All elementary metrics for one expression.

    Comment text does not count toward tokens, depth, or iterators —
    the code inside a comment is not code. `chars`/`lines` measure the
    text as written, comments included, without trailing newlines.
    """
    code = strip_comments(expr)
    written = expr.rstrip("\r\n")  # a file's final newline is not content
    return {
        "tokens": len(tokenize(expr)),
        "lines": 1 + written.count("\n"),
        "chars": len(written),
        "functions": count_functions(expr),
        "depth": paren_depth(code),
        "iterators": count_iterators(expr),
    }


def weight(expr: str) -> int:
    """Single weighted complexity score for one expression."""
    m = report(expr)
    return (
        m["tokens"]
        + 3 * m["functions"]
        + 5 * m["depth"]
        + 20 * m["iterators"]
    )


def rank_measures(
    model: Model, top: int = 10, min_weight: int | None = None
) -> list[tuple[str, str, int]]:
    """The `top` most complex measures as (table, name, weight), heaviest first.

    `min_weight` drops anything below the threshold *before* the `top`
    slice, so `--top` always means the heaviest N of the qualifying set.
    """
    scored: list[tuple[str, str, int]] = []
    for table in model.get("tables", []):
        for measure in table.get("measures", []):
            expr = str(measure.get("expression", ""))
            scored.append((str(table.get("name", "?")), str(measure.get("name", "?")), weight(expr)))
    if min_weight is not None:
        scored = [item for item in scored if item[2] >= min_weight]
    scored.sort(key=lambda item: (item[2], item[1]), reverse=True)
    return scored[: max(0, top)]


_ = Measure  # re-export for type consumers
