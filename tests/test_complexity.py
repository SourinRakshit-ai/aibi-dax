"""Tests for complexity metrics."""

from aibi_dax import complexity

SIMPLE = "[Amount] - [Discount]"
NESTED = "IF(SUMX(ALL('Sales'), IF([Qty] > 1, CALCULATE([Amount]), 0)), 1, 2)"


def test_count_functions_counts_call_sites():
    assert complexity.count_functions(SIMPLE) == 0
    # IF, SUMX, ALL, IF(inner), CALCULATE — five call sites in NESTED.
    assert complexity.count_functions(NESTED) == 5


def test_paren_depth_tracks_nesting():
    assert complexity.paren_depth(SIMPLE) == 0
    # IF( → SUMX( → ALL( → CALCULATE( reaches nesting level 4.
    assert complexity.paren_depth(NESTED) == 4


def test_report_metrics_shape():
    m = complexity.report("SUM('Sales'[Amount])")
    assert m["functions"] == 1
    assert m["depth"] == 1
    assert m["lines"] == 1


def test_weight_penalizes_iterators_recognized():
    plain = "SUM('Sales'[Amount])"
    iter_fun = "SUMX('Sales', [Amount] * [Qty])"
    assert complexity.weight(iter_fun) > complexity.weight(plain)


def test_rank_measures_orders_and_limits():
    model = {
        "tables": [
            {"name": "T", "measures": [
                {"name": "easy", "expression": SIMPLE},
                {"name": "hard", "expression": NESTED},
                {"name": "mid", "expression": "COUNTROWS('Sales')"},
            ]},
        ],
    }
    ranked = complexity.rank_measures(model, top=2)
    assert [name for _, name, _ in ranked] == ["hard", "mid"]
    assert all(w >= 0 for _, _, w in ranked)


def test_iterator_count_is_case_insensitive():
    from aibi_dax.complexity import report, weight

    for expr in ("SUMX('T', [x])", "sumx('T', [x])", "SumX('T', [x])"):
        stats = report(expr)
        assert stats["iterators"] == 1, expr
        assert weight(expr) == 34, expr
    assert report("MAXX('T', [x]) + MAX('T', [x])")["iterators"] == 1


def test_paren_depth_ignores_delimiters_inside_literals():
    from aibi_dax.complexity import paren_depth, report

    assert paren_depth('SUM("((((")') == 1
    assert paren_depth("SUM('T (old)'[x])") == 1
    assert paren_depth("SUM([a (b) c])") == 1
    assert paren_depth('CONCATENATEX(T, "(" & [x] & ")", ",")') == 1
    assert paren_depth("IF(a, SUM(b), MAX((1)))") == 3
    assert report('SUM("((((")')["depth"] == 1


def test_weight_counts_statistical_and_dotted_iterators():
    from aibi_dax.complexity import report
    from aibi_dax.iterators import WEIGHTED_ITERATORS

    for name in sorted(WEIGHTED_ITERATORS):
        assert report(f"{name}('T', [x])")["iterators"] == 1, name
    assert report("stdevx.s('T', [x])")["iterators"] == 1
    assert report("STDEV.S([x])")["iterators"] == 0
    assert report("SUMX('T', MEDIANX('T', [x]))")["iterators"] == 2


def test_trailing_newline_does_not_inflate_lines_or_chars():
    bare = complexity.report("SUM('Sales'[Amount])")
    for tail in ("\n", "\r\n", "\n\n"):
        m = complexity.report("SUM('Sales'[Amount])" + tail)
        assert m["lines"] == bare["lines"] == 1
        assert m["chars"] == bare["chars"]
    assert complexity.report("a\nb\n")["lines"] == 2


def test_iterators_ignore_literals_columns_and_comments():
    from aibi_dax.complexity import report

    assert report('"SUMX(x)"')["iterators"] == 0
    assert report("'SUMX(x)'")["iterators"] == 0
    assert report("[SUMX(x)]")["iterators"] == 0
    assert report("SUM([x]) // SUMX(y)")["iterators"] == 0
    assert report("/* MAXX(a) */ SUM([x])")["iterators"] == 0
    assert report("SUMX('T', [x])")["iterators"] == 1
    assert report('SUMX("T", [x])')["iterators"] == 1


def test_count_functions_skips_keywords_followed_by_a_paren():
    assert complexity.count_functions("VAR x = 1 RETURN (x + 1)") == 0
    assert complexity.count_functions("[a] IN ({1}) && [b] in (1, 2)") == 0
    assert complexity.count_functions("var x = 1 return (SUM(T[a]))") == 1
    assert complexity.count_functions("IF(a, (1))") == 1


def test_rank_measures_includes_top_level_measures():
    model = {
        "tables": [{"name": "T", "measures": [
            {"name": "easy", "expression": SIMPLE},
        ]}],
        "measures": [{"name": "global hard", "expression": NESTED}],
    }
    ranked = complexity.rank_measures(model, top=10)
    assert [name for _, name, _ in ranked] == ["global hard", "easy"]
    assert ranked[0][0] == "?"
