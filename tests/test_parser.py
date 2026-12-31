"""Tests for the recursive-descent DAX parser (issue #1 groundwork)."""

from __future__ import annotations

import pytest

from aibi_dax.complexity import weight
from aibi_dax.parser import (
    Binary,
    Call,
    ColumnRef,
    Ident,
    List,
    Literal,
    ParseError,
    QualifiedColumn,
    TableRef,
    Unary,
    Var,
    parse,
)


def test_precedence_multiplication_binds_tighter() -> None:
    tree = parse("1 + 2 * 3")
    assert tree == Binary(op="+", left=Literal("1"),
                          right=Binary(op="*", left=Literal("2"), right=Literal("3")))


def test_left_associative_comparison_chain() -> None:
    tree = parse("a = b = c")
    middle = Binary(op="=", left=Ident("a"), right=Ident("b"))
    assert tree == Binary(op="=", left=middle, right=Ident("c"))


def test_iterator_over_table_measures_calc() -> None:
    """The canonical iterator shape: SUMX('Sales', CALCULATE([Amount]))."""
    tree = parse("SUMX('Sales', CALCULATE([Amount]))")
    assert isinstance(tree, Call)
    assert tree.name == "SUMX"
    assert tree.args == (
        TableRef(name="'Sales'"),
        Call(name="CALCULATE", args=(ColumnRef(name="Amount"),)),
    )


def test_table_arg_alone_is_a_table_ref() -> None:
    assert parse("'Sales'") == TableRef(name="'Sales'")


def test_fully_qualified_column_reference() -> None:
    """'Table'[Column] reduces to one QualifiedColumn node."""
    tree = parse("SUM('Sales'[Amount])")
    assert tree == Call(name="SUM", args=(QualifiedColumn(table="'Sales'", name="Amount"),))
    assert parse("'Sales'[Amount] * 2") == Binary(
        op="*", left=QualifiedColumn(table="'Sales'", name="Amount"), right=Literal("2")
    )


def test_column_bracket_escape() -> None:
    """A literal ] inside a column name is written ]] (DAX escaping)."""
    assert parse("[Profit %]]]") == ColumnRef(name="Profit %]")
    assert parse("SUM('S'[Profit %]]])") == Call(
        name="SUM", args=(QualifiedColumn(table="'S'", name="Profit %]"),)
    )
    # a doubled escape is two literal brackets
    assert parse("[A]]]]]") == ColumnRef(name="A]]")


def test_line_comments_are_stripped() -> None:
    """// and -- comments never reach the token stream."""
    assert parse("[a] + [b] -- trailing note") == parse("[a] + [b]")
    assert parse("SUM(1) // total") == parse("SUM(1)")
    with pytest.raises(ParseError):
        parse("// only a comment")
    with pytest.raises(ParseError):
        parse("")


def test_block_comments_are_stripped() -> None:
    assert parse("/* header */ [a]") == ColumnRef(name="a")
    assert parse("/* multi\nline\n*/ [a] + 1") == parse("[a] + 1")
    assert parse("[a] /* mid */ + /* mid */ 1") == parse("[a] + 1")


def test_comment_lookalikes_inside_strings_survive() -> None:
    """//, -- and /* inside string literals and column names are text."""
    assert parse('"// not a comment"') == Literal('"// not a comment"')
    assert parse("'T // x'[c -- d]") == QualifiedColumn(table="'T // x'", name="c -- d")
    assert weight('"a // b"') > 0


def test_commented_measure_lints_like_uncommented() -> None:
    """A comment mentioning CALCULATE must not trip the AST fallback."""
    from aibi_dax.lint import lint_expression

    assert lint_expression("[a] + 1 -- consider CALCULATE(x)") == []
    assert lint_expression("SUM(1) /* /5 */") == []
    # the commented form of a dirty expression still trips the rule
    assert lint_expression("SUMX('S', CALCULATE([x])) // row context") != []


def test_nullary_call() -> None:
    assert parse("TODAY()") == Call(name="TODAY", args=())


def test_unary_minus_precedence() -> None:
    assert parse("-3 + 5") == Binary(op="+", left=Unary(op="-", operand=Literal("3")),
                                     right=Literal("5"))


def test_string_literal_is_literal() -> None:
    assert parse('"Q"') == Literal(text='"Q"')


def test_parenthesized_expression_overrides() -> None:
    assert parse("(1 + 2) * 3") == Binary(
        op="*", left=Binary(op="+", left=Literal("1"), right=Literal("2")),
        right=Literal("3"),
    )


def test_parse_error_on_dangling_tokens() -> None:
    with pytest.raises(ParseError):
        parse("1 +")


def test_parse_error_on_unclosed_call() -> None:
    with pytest.raises(ParseError):
        parse("SUM(")


def test_amp_binds_tighter_than_plus() -> None:
    tree = parse("1 + [A] & \"x\"")
    assert isinstance(tree, Binary) and tree.op == "+"
    amp = tree.right
    assert isinstance(amp, Binary) and amp.op == "&"


def test_var_block_parses() -> None:
    tree = parse("VAR k = [x] + 1 RETURN k")
    assert tree == Var(
        name="k",
        value=Binary(op="+", left=ColumnRef("x"), right=Literal("1")),
        body=Ident("k"),
    )


def test_chained_var_blocks_nest() -> None:
    tree = parse("VAR a = 1 VAR b = 2 RETURN a + b")
    assert tree == Var(
        name="a",
        value=Literal("1"),
        body=Var(
            name="b",
            value=Literal("2"),
            body=Binary(op="+", left=Ident("a"), right=Ident("b")),
        ),
    )


def test_var_without_return_is_an_error() -> None:
    with pytest.raises(ParseError):
        parse("VAR k = 1")
    with pytest.raises(ParseError):
        parse("VAR k [x]")


def test_parse_error_carries_source_offset() -> None:
    """The error points at the character offset, not just a token index."""
    with pytest.raises(ParseError) as exc:
        parse("[a] [b]")
    assert "near '[b]' at char 4" in str(exc.value)
    with pytest.raises(ParseError) as exc2:
        parse("SUM('S' [x]")
    assert "end of expression, token 4" in str(exc2.value)


def test_two_char_operators_lex_as_single_symbols() -> None:
    """>= <= <> && || were previously split into single-char tokens, so the
    precedence ladder could never match them (`1 >= -1` failed to parse)."""
    assert parse("1 >= -1") == Binary(
        op=">=", left=Literal("1"), right=Unary(op="-", operand=Literal("1"))
    )
    assert parse("[a] <= [b]").op == "<="  # type: ignore[union-attr]
    assert parse("[a] <> [b]").op == "<>"  # type: ignore[union-attr]
    assert parse("[a] && [b]").op == "&&"  # type: ignore[union-attr]
    assert parse("TRUE() || FALSE()").op == "||"  # type: ignore[union-attr]


def test_iterator_inside_var_is_seen_by_rules() -> None:
    """The lint walkers must descend Var blocks (regression for rule 12)."""
    from aibi_dax.antipattern import nested_iterators

    assert nested_iterators("VAR s = SUMX('S', AVERAGEX('S', [x])) RETURN s") is not None
    assert nested_iterators("VAR s = SUMX('S', [x]) RETURN s") is None


def test_in_list_literal_parses() -> None:
    """[k] IN {…} is a comparison-level binary with a List right side."""
    assert parse("[k] IN {1, 2}") == Binary(
        op="IN",
        left=ColumnRef(name="k"),
        right=List(items=(Literal("1"), Literal("2"))),
    )
    assert parse("'STATUS'[Name] IN {\"Won\", \"Lost\"}") == Binary(
        op="IN",
        left=QualifiedColumn(table="'STATUS'", name="Name"),
        right=List(items=(Literal('"Won"'), Literal('"Lost"'))),
    )
    # keyword case does not matter, the node normalizes to upper-case IN
    assert parse("[k] in {1}") == parse("[k] IN {1}")


def test_list_items_hold_full_expressions() -> None:
    tree = parse("[a] IN {[b] + 1, SUM({1, 2})}")
    assert isinstance(tree, Binary) and isinstance(tree.right, List)
    inner, nested = tree.right.items
    assert inner == Binary(op="+", left=ColumnRef(name="b"), right=Literal("1"))
    assert nested == Call(name="SUM", args=(List(items=(Literal("1"), Literal("2"))),))
    assert parse("FILTER(T, [k] IN {1,2})") == Call(
        name="FILTER",
        args=(Ident(name="T"), Binary(
            op="IN", left=ColumnRef(name="k"),
            right=List(items=(Literal("1"), Literal("2"))),
        )),
    )


def test_empty_list_is_allowed_but_empty_items_are_not() -> None:
    assert parse("{}") == List(items=())
    for bad in ("[a] IN {1,}", "[a] IN {,}", "[a] IN {1, ,2}", "[a] IN {1"):
        with pytest.raises(ParseError):
            parse(bad)


def test_rules_see_calls_inside_lists() -> None:
    """AST walkers descend List items (rule 12 nested_iterators regression)."""
    from aibi_dax.lint import lint_expression

    assert lint_expression("[x] IN {SUMX('S', AVERAGEX('S', [y]))}") != []
    assert lint_expression("[x] IN {1, 2}") == []


def test_unquoted_table_column_reference() -> None:
    """Sales[Amount] is a QualifiedColumn with the bare table name kept."""
    assert parse("Sales[Amount]") == QualifiedColumn(table="Sales", name="Amount")
    assert parse("Sales [Amount]") == QualifiedColumn(table="Sales", name="Amount")
    assert parse("SUM(Sales[Amount])") == Call(
        name="SUM", args=(QualifiedColumn(table="Sales", name="Amount"),)
    )
    assert parse("Sales[Amount] + 1") == Binary(
        op="+",
        left=QualifiedColumn(table="Sales", name="Amount"),
        right=Literal("1"),
    )
    assert parse("Sales[Amount] IN {1,2}") == Binary(
        op="IN",
        left=QualifiedColumn(table="Sales", name="Amount"),
        right=List(items=(Literal("1"), Literal("2"))),
    )


def test_unquoted_qualified_keeps_bracket_escapes() -> None:
    assert parse("Sales[Profit %]]]") == QualifiedColumn(table="Sales", name="Profit %]")


def test_word_forms_stay_distinct() -> None:
    """A word alone is Ident, before '(' is a Call, before '[' a qualifier."""
    assert parse("Name") == Ident(name="Name")
    assert parse("SUM([x])") == Call(name="SUM", args=(ColumnRef(name="x"),))
    assert parse("'Sales'[Amount]") == QualifiedColumn(table="'Sales'", name="Amount")
    assert parse("'Sales'") == TableRef(name="'Sales'")


def test_unterminated_delimiters_are_named() -> None:
    """A missing closer names the delimiter and where it opened."""
    for expr, needle in [
        ('"abc', "unterminated string starting at char 0"),
        ("'Tbl", "unterminated quoted table name starting at char 0"),
        ("[col", "unterminated bracketed column starting at char 0"),
        ('SUM("abc)', "unterminated string starting at char 4"),
    ]:
        with pytest.raises(ParseError) as exc:
            parse(expr)
        assert needle in str(exc.value)


def test_doubled_delimiters_are_escapes_not_closers() -> None:
    """DAX escapes a delimiter by doubling it; the literal stays whole."""
    assert parse('"a""b"') == Literal('"a""b"')
    assert parse("'T''x'") == TableRef(name="'T''x'")
    assert parse("[A]]]]]") == ColumnRef(name="A]]")
    with pytest.raises(ParseError):
        parse("[A]]]]")  # two escaped brackets and no closer


def test_quotes_inside_comments_do_not_count() -> None:
    assert parse('[a] /* " */ + 1') == Binary(
        op="+", left=ColumnRef(name="a"), right=Literal("1")
    )
    assert parse("[a] /* it's fine */ + 1") == Binary(
        op="+", left=ColumnRef(name="a"), right=Literal("1")
    )
    assert parse("\"// not a comment\" // tail") == Literal('"// not a comment"')


def test_not_prefix_keyword_is_a_unary_operator() -> None:
    """DAX spells negation both `!x` and `NOT x`; both reduce to Unary."""
    assert parse("NOT [a]") == Unary(op="NOT", operand=ColumnRef(name="a"))
    assert parse("NOT ISBLANK([x])") == Unary(
        op="NOT", operand=Call(name="ISBLANK", args=(ColumnRef(name="x"),))
    )
    assert parse("NOT ([a] = 1)") == Unary(
        op="NOT", operand=Binary(op="=", left=ColumnRef(name="a"), right=Literal("1"))
    )
    assert parse("NOT([a] = 1)") == parse("NOT ([a] = 1)")
    assert parse("not [a]") == parse("NOT [a]")  # keywords are case-insensitive


def test_not_binds_at_the_unary_level() -> None:
    assert parse("[a] && NOT [b]") == Binary(
        op="&&",
        left=ColumnRef(name="a"),
        right=Unary(op="NOT", operand=ColumnRef(name="b")),
    )
    assert parse("NOT [a] && [b]") == Binary(
        op="&&",
        left=Unary(op="NOT", operand=ColumnRef(name="a")),
        right=ColumnRef(name="b"),
    )
    assert parse("NOT NOT [a]") == Unary(
        op="NOT", operand=Unary(op="NOT", operand=ColumnRef(name="a"))
    )
    assert parse("NOT Sales[Amount]") == Unary(
        op="NOT", operand=QualifiedColumn(table="Sales", name="Amount")
    )


def test_not_edge_cases_stay_sane() -> None:
    assert parse("[NOT]") == ColumnRef(name="NOT")  # bracketed column, not the keyword
    assert parse("!ISBLANK([x])") == Unary(
        op="!", operand=Call(name="ISBLANK", args=(ColumnRef(name="x"),))
    )
    with pytest.raises(ParseError):
        parse("NOT")


def test_caret_parses_as_a_binary_operator() -> None:
    from aibi_dax.parser import Binary, parse

    tree = parse("[x] ^ 1")
    assert isinstance(tree, Binary)
    assert tree.op == "^"
    assert tree.left.name == "x"
    assert tree.right.text == "1"


def test_caret_is_right_associative() -> None:
    from aibi_dax.parser import Binary, parse

    tree = parse("2 ^ 3 ^ 4")
    assert tree.left.text == "2"
    assert isinstance(tree.right, Binary)
    assert tree.right.left.text == "3"
    assert tree.right.right.text == "4"


def test_caret_binds_tighter_than_multiplication() -> None:
    from aibi_dax.parser import Binary, parse

    tree = parse("[x] * [y] ^ 2")
    assert tree.op == "*"
    assert isinstance(tree.right, Binary)
    assert tree.right.op == "^"


def test_unary_minus_grabs_the_whole_power_chain() -> None:
    from aibi_dax.parser import Binary, Unary, parse

    tree = parse("-2 ^ 2")
    assert isinstance(tree, Unary)
    assert tree.op == "-"
    assert isinstance(tree.operand, Binary)
    assert tree.operand.op == "^"
    assert tree.operand.left.text == "2"
    assert tree.operand.right.text == "2"


def test_unary_minus_does_not_swallow_outer_operators() -> None:
    from aibi_dax.parser import Unary, parse

    tree = parse("-[x] * [y]")
    assert tree.op == "*"
    assert isinstance(tree.left, Unary)
    assert tree.left.op == "-"


def test_bang_and_not_grab_the_whole_power_chain() -> None:
    from aibi_dax.parser import Binary, ColumnRef, Literal, Unary, parse

    tree = parse("!2 ^ 2")
    assert isinstance(tree, Unary)
    assert tree.op == "!"
    assert isinstance(tree.operand, Binary)
    assert tree.operand.op == "^"
    assert tree.operand.left == Literal("2")
    assert tree.operand.right == Literal("2")

    tree = parse("NOT [a] ^ 2")
    assert isinstance(tree, Unary)
    assert tree.op == "NOT"
    assert isinstance(tree.operand, Binary)
    assert tree.operand.op == "^"
    assert tree.operand.left == ColumnRef("a")
    assert tree.operand.right == Literal("2")


def test_deeply_nested_expressions_raise_parse_error_not_recursion_error():
    import pytest

    from aibi_dax.parser import ParseError, parse

    with pytest.raises(ParseError, match="nested too deeply"):
        parse("(" * 400 + "1" + ")" * 400)
    with pytest.raises(ParseError, match="nested too deeply"):
        parse("IF(1," * 400 + "1" + ",1)" * 400)
    assert parse("(" * 20 + "1" + ")" * 20) is not None


def test_long_operator_chain_is_a_parse_error_not_a_rule_crash():
    import pytest

    from aibi_dax.lint import lint_expression
    from aibi_dax.parser import ParseError, parse

    chain = "+".join(["[a]"] * 1000)
    with pytest.raises(ParseError, match="nested too deeply"):
        parse(chain)
    assert lint_expression(chain) == []
    assert parse("+".join(["[a]"] * 100)) is not None
    assert lint_expression("+".join(["[a]"] * 250)) == []


def test_strict_equality_operator_parses_as_its_own_operator():
    from aibi_dax.parser import Binary, ColumnRef, parse

    assert parse("[a] == [b]") == Binary(op="==", left=ColumnRef("a"), right=ColumnRef("b"))
    assert parse("[a] = [b]").op == "="
    # `==` is strict equality, so `[x] == BLANK()` is not the unreliable `=` form
    from aibi_dax import antipattern

    assert antipattern.blank_comparison("[x] == BLANK()") is None


def test_omitted_call_arguments_parse_as_omitted_nodes():
    from aibi_dax.parser import Call, Literal, Omitted, parse

    tree = parse("IF([a],,1)")
    assert isinstance(tree, Call) and len(tree.args) == 3
    assert tree.args[1] == Omitted() and tree.args[2] == Literal("1")
    rank = parse("RANKX(ALL(T),[m],,DESC)")
    assert isinstance(rank, Call) and len(rank.args) == 4
    assert rank.args[2] == Omitted()
    trailing = parse("F(1,)")
    assert isinstance(trailing, Call) and trailing.args[1] == Omitted()
    assert parse("F()").args == ()


def test_row_tuple_table_constructors_parse_as_nested_lists():
    from aibi_dax.parser import List, Literal, parse

    tree = parse('{("A",1),("B",2)}')
    assert tree == List(items=(
        List(items=(Literal('"A"'), Literal("1"))),
        List(items=(Literal('"B"'), Literal("2"))),
    ))
    assert parse("{(1)}") == List(items=(Literal("1"),))  # a lone paren is not a tuple
    assert parse("{(1) + 2, (3, 4)}").items[1] == List(items=(Literal("3"), Literal("4")))
    assert parse("COUNTROWS({(1, 2)})") is not None


def test_leading_dot_and_exponent_number_literals():
    from aibi_dax.parser import Binary, Literal, parse

    assert parse(".5") == Literal(".5")
    assert parse("1e3") == Literal("1e3")
    assert parse("1.5E-3") == Literal("1.5E-3")
    assert parse("2E+2") == Literal("2E+2")
    assert parse("1.5") == Literal("1.5")
    assert parse("[a] * .5") == Binary("*", parse("[a]"), Literal(".5"))


def test_var_and_return_keywords_are_case_insensitive():
    from aibi_dax.parser import Var, parse

    for text in ("var x = 1 return x", "Var x = 1 Return x", "VAR x = 1 var y = 2 return x + y"):
        assert isinstance(parse(text), Var), text
