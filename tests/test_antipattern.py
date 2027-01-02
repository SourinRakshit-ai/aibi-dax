"""Tests for the six anti-pattern rules."""

from aibi_dax import antipattern


def test_calculate_inside_iterator_flagged():
    bad = "SUMX('Sales', CALCULATE([Amount]))"
    assert antipattern.calculate_inside_iterator(bad) is not None


def test_calculate_outside_iterator_clean():
    good = "SUM('Sales'[Amount]) + CALCULATE([Amount])"
    assert antipattern.calculate_inside_iterator(good) is None


def test_calculate_after_iterator_paren_closes_is_fine():
    nested = "IF(SUMX('Sales', 0) > 1, CALCULATE([Amount]), 0)"
    assert antipattern.calculate_inside_iterator(nested) is None


def test_calculate_inside_iterator_ast_rules():
    """CALCULATE named in a string literal or below a non-iterator is data."""
    assert antipattern.calculate_inside_iterator("CONCATENATEX(S, \"use CALCULATE(x)\")") is None
    assert antipattern.calculate_inside_iterator("VAR c = CALCULATE([x]) RETURN c") is None
    assert antipattern.calculate_inside_iterator("VAR s = SUMX('S', CALCULATE([x])) RETURN s") is not None
    # unparseable text keeps the conservative token scan
    assert antipattern.calculate_inside_iterator("SUMX('S', CALCULATE(") is not None


def test_too_many_ifs_skips_switch():
    stair = "IF(a, 1, IF(b, 2, IF(c, 3, 4)))"
    flat = "IF(a, 1, 2)"
    assert antipattern.too_many_ifs(stair) is not None
    assert antipattern.too_many_ifs(flat) is None


def test_raw_division_and_divide_escape():
    assert antipattern.raw_division("[A] / [B]") is not None
    assert antipattern.raw_division('DIVIDE([A], [B], "n/a")') is None
    assert antipattern.raw_division("path/no-slash") is not None


def test_raw_division_ast_rules():
    """Constant denominators and literal slashes are not runtime traps."""
    assert antipattern.raw_division("[Amount] / 2") is None
    assert antipattern.raw_division("[Amount] / 0.5") is None
    assert antipattern.raw_division('"a/b"') is None
    assert antipattern.raw_division("1 / [Den]") is not None
    assert antipattern.raw_division("VAR t = [A] / [B] RETURN t") is not None
    # unparseable text keeps the conservative text scan
    assert antipattern.raw_division("a / /") is not None


def test_blank_comparison_prefers_isblank():
    assert antipattern.blank_comparison("[x] = BLANK()") is not None
    assert antipattern.blank_comparison("ISBLANK([x])") is None


def test_bare_all_table_vs_filters_argument():
    assert antipattern.bare_all_table("CALCULATE([x], ALL('Sales'))") is not None
    assert antipattern.bare_all_table("CALCULATE([x], ALL('Sales', ALLSELECTED('S')))") is None


def test_bare_all_table_ignores_all_used_as_a_table_function():
    flag = antipattern.bare_all_table
    assert flag("SUMX(FILTER(ALL('Sales'), [x] > 1), [x])") is None
    assert flag("COUNTROWS(ALL('Sales'))") is None
    assert flag("SUMX(ALL('Sales'), [x])") is None
    assert flag("CALCULATE([x], FILTER(ALL('Sales'), [y] > 1))") is None
    assert flag("CALCULATE([x], ALL('Sales'))") is not None
    assert flag("CALCULATE([x], [y] > 1, ALL([a]))") is not None
    assert flag("CALCULATETABLE('Sales', ALL('Sales'))") is not None
    assert flag("CALCULATE([x], All('T'))") is not None
    assert flag("FILTER(All('T'), [y] > 1)") is None


def test_concat_ampersand_redundancy():
    bad = 'CONCATENATEX(Sales, "Q" & [Month], "-")'
    good = 'CONCATENATEX(Sales, [Month], "-")'
    assert antipattern.concat_ampersand(bad) is not None
    assert antipattern.concat_ampersand(good) is None


def test_concat_ampersand_ast_rules():
    """A '&' inside a string literal is data, not an operator."""
    assert antipattern.concat_ampersand('CONCATENATEX(Sales, "a&b", [x])') is None
    assert antipattern.concat_ampersand('CONCATENATEX(Sales, VAR k = "x" & [y] RETURN k)') is not None
    # unparseable text keeps the conservative text scan
    assert antipattern.concat_ampersand("CONCATENATEX(&") is not None


def test_all_first_argument_flags_the_all_aggregate():
    assert antipattern.all_first_argument("SUMX(ALL('Sales'), [Amount])") is not None
    assert antipattern.all_first_argument("AVERAGEX(FILTER(ALL('T'), [q] > 0), [x])") is not None
    assert antipattern.all_first_argument("CALCULATE([Amount], 'Sales'[Qty] > 0)") is None
def test_all_rules_cover_clean_expression():
    clean = "SUM('Sales'[Amount])"
    for rule in antipattern.ALL_RULES:
        assert rule(clean) is None


def test_lowercase_function_flags_mistyped_names():
    assert antipattern.lowercase_function("sum('Sales'[Amount])") is not None
    assert antipattern.lowercase_function('CONCATENATEX(S, "split(x)")') is None  # inside string
    assert antipattern.lowercase_function("SUM('S'[col (weird)])") is None  # inside brackets
    assert antipattern.lowercase_function("SUM('Sales'[Amount])") is None


def test_values_with_hasonevalue_needs_both_calls():
    pair = "IF(HASONEVALUE('S'[k]), VALUES('S'[k]), \"multi\")"
    solo = "IF(HASONEVALUE('S'[k]), 1, \"multi\")"
    assert antipattern.values_with_hasonevalue(pair) is not None
    assert antipattern.values_with_hasonevalue(solo) is None


def test_iferror_overuse_advises_explicit_contracts():
    assert antipattern.iferror_overuse('IFERROR([A] / [B], "n/a")') is not None
    assert antipattern.iferror_overuse('DIVIDE([A], [B], "n/a")') is None


def test_earlier_var_flags_the_deprecated_call():
    assert antipattern.earlier_var("CALCULATE([x], FILTER(T, EARLIER([k]) = [k]))") is not None
    assert antipattern.earlier_var("VAR k = [x] RETURN k") is None


def test_nested_iterators_flags_depth_two():
    assert antipattern.nested_iterators("SUMX('S', AVERAGEX('S', [x]))") is not None
    assert antipattern.nested_iterators("SUMX('S', [x])") is None


def test_nested_iterators_silent_on_parse_failure():
    # Unreducible text must never crash the rule engine.
    assert antipattern.nested_iterators("1 +") is None


def test_switch_without_default_flags_silent_blank():
    assert antipattern.switch_missing_default('SWITCH(TRUE(), [k]="a", 1, [k]="b", 2)') is not None
    assert antipattern.switch_missing_default('SWITCH(TRUE(), [k]="a", 1, [k]="b", 2, 0)') is None
    assert antipattern.switch_missing_default("SWITCH([k], 1, \"one\", \"other\")") is None
    assert antipattern.switch_missing_default("no switch here") is None


def test_single_column_iterator_collapses_to_plain_aggregate():
    msg = antipattern.single_column_iterator("SUMX('Sales', 'Sales'[Amount])")
    assert msg is not None and "SUM('Sales'[Amount])" in msg
    # mismatched table/column pairs are real iterations
    assert antipattern.single_column_iterator("SUMX('Sales', 'Items'[Amount])") is None
    # expressions, not bare column refs, are genuine per-row work
    assert antipattern.single_column_iterator("SUMX('Sales', [Amount] * 2)") is None
    assert antipattern.single_column_iterator("AVERAGEX('Sales', 'Sales'[Qty])") is not None
    assert antipattern.single_column_iterator("SUM('Sales'[Amount])") is None
    assert antipattern.single_column_iterator("SUMX(") is None


def test_abs_negative_comparison_flags_impossible_bounds():
    flag = antipattern.abs_negative_comparison
    # always-false shapes
    assert flag("ABS([x]) < 0") is not None
    assert flag("ABS([x]) < -1") is not None
    assert flag("ABS([x]) <= -1") is not None
    assert flag("0 > ABS([x])") is not None
    assert flag("-1 > ABS([x])") is not None
    assert flag("-1 >= ABS([x])") is not None
    # legitimate comparisons stay silent
    assert flag("ABS([x]) >= 0") is None
    assert flag("ABS([x]) < 5") is None
    assert flag("ABS([x]) <= 0") is None  # only-possible-at-zero: not flagged
    assert flag("0 <= ABS([x])") is None
    # ABS wrapping a call is a real expression, still comparable
    assert flag("ABS(SUM([x])) < 0") is not None
    assert flag("ABS(SUM([x]) + [y]) < -2") is not None
    # non-numeric / non-comparison shapes stay silent
    assert flag("ABS([x])") is None
    assert flag("[x] < 0") is None
    assert flag("ABS(") is None
    assert flag("IF(ABS([x]) < 0, 1, 2)") is not None  # found anywhere in tree


def test_walker_breadth_call_unary_var():
    """Every tree walker descends Call args, Unary operands and Var blocks."""
    # _raw_div_hit: Call arg, Unary operand, Var body
    assert antipattern.raw_division("IF(x, -[a] / [b])") is not None
    assert antipattern.raw_division("VAR t = [a] / [b] RETURN t") is not None
    assert antipattern.raw_division("VAR t = DIVIDE([a], [b]) RETURN t") is None
    assert antipattern.raw_division('MAX("a/b", [x])') is None
    # _eq_blank: Call arg, Unary operand, Var body
    assert antipattern.blank_comparison("IF(x, [y] = BLANK())") is not None
    assert antipattern.blank_comparison("-[y] = BLANK()") is not None
    assert antipattern.blank_comparison("VAR t = [y] = BLANK() RETURN t") is not None
    # _has_binary: Call arg, Unary operand, Var body
    assert antipattern.concat_ampersand('CONCATENATEX(S, IF(x, -("a" & [y])))') is not None
    assert antipattern.concat_ampersand('CONCATENATEX(S, VAR k = "x" & [y] RETURN k)') is not None
    # _iterator_depth: Unary and Var paths
    assert antipattern.nested_iterators("VAR s = SUMX('S', AVERAGEX('S', [x])) RETURN s") is not None
    assert antipattern.nested_iterators("VAR s = SUMX('S', [x]) RETURN s") is None


def test_unparseable_fallbacks_stay_conservative():
    """Regex fallbacks fire on the unparseable text the old rules scanned."""
    assert antipattern.raw_division("1 /") is not None
    assert antipattern.raw_division('DIVIDE("x / y")') is None
    assert antipattern.blank_comparison("= BLANK(") is not None
    assert antipattern.blank_comparison("no equality here =") is None
    assert antipattern.concat_ampersand("CONCATENATEX(S, 'a' & [b]") is not None
    assert antipattern.concat_ampersand("no iterator & here") is None


def test_if_true_false_branches_flag_identity_and_inversion():
    flag = antipattern.if_true_false_branches
    assert flag("IF([q] > 0, TRUE(), FALSE())") is not None
    assert "just cond" in (flag("IF([q] > 0, TRUE(), FALSE())") or "")
    assert flag("IF([q] > 0, FALSE(), TRUE())") is not None
    assert "NOT cond" in (flag("IF([q] > 0, FALSE(), TRUE())") or "")
    # nested inside another call: still the same expression
    assert flag("SUM(IF([q], TRUE(), FALSE()))") is not None


def test_if_true_false_branches_stay_silent_otherwise():
    flag = antipattern.if_true_false_branches
    assert flag("IF([q], TRUE(), FALSE)") is None  # bare identifier, not a call
    assert flag("IF([q], TRUE())") is None  # two-arg IF
    assert flag("IF([q], 1, 0)") is None
    assert flag("IF([q], TRUE(), TRUE())") is None
    assert flag("TRUE()") is None
    assert flag("IF(") is None


def test_filter_inside_aggregate_flags_materializing_shapes():
    flag = antipattern.filter_inside_aggregate
    assert flag("COUNTROWS(FILTER('Sales', 'Sales'[A] > 0))") is not None
    assert flag("SUMX(FILTER('Sales', [A] > 0), [A])") is not None
    assert flag("AVERAGEX(FILTER('Sales', [A] > 0), [B])") is not None
    assert flag("sumx(filter(S, [A] > 0), [A])") is not None  # case-insensitive


def test_filter_inside_aggregate_leaves_legitimate_uses():
    flag = antipattern.filter_inside_aggregate
    assert flag("CALCULATE(COUNTROWS('Sales'), [A] > 0)") is None
    assert flag("COUNTROWS('Sales')") is None
    assert flag("SUMX('Sales', FILTER(T, [x]))") is None  # FILTER not first arg
    assert flag("SUM(FILTER(S, [A] > 0))") is None
    assert flag("FILTER(S, [A] > 0)") is None
    assert flag("COUNTROWS(FILTER(") is None


def test_nested_calculate_flags_direct_nesting():
    flag = antipattern.nested_calculate
    assert flag("CALCULATE(CALCULATE(SUM([Amount]), [Qty] > 0))") is not None
    assert flag("CALCULATE ( CALCULATE ([x]))") is not None  # unparseable → token scan
    assert flag("calculate(calculate(sum([x])))") is not None  # case-insensitive
    triple = "CALCULATE(CALCULATE(CALCULATE(SUM([x]))))"
    assert flag(triple) is not None


def test_nested_calculate_reports_a_merge_not_a_crime():
    msg = antipattern.nested_calculate("CALCULATE(CALCULATE(SUM([x])))")
    assert msg is not None
    assert "merge" in msg and "redundant" in msg


def test_nested_calculate_leaves_legitimate_uses():
    flag = antipattern.nested_calculate
    assert flag("CALCULATE(SUM([Amount]), [Qty] > 0)") is None  # not nested
    assert flag("SUMX('Sales', CALCULATE([Amount]))") is None  # rule 1's shape
    assert flag("CALCULATE(IF([a], [b], [c]), [d] > 0)") is None  # ordinary conditional
    assert flag("CALCULATE(SUM([x]))") is None
    assert flag("[x]") is None
    assert flag("CALCULATE(CALCULATE(") is not None  # literal fallback still catches it


def test_countrows_values_flags_single_column_distinct_counts():
    flag = antipattern.countrows_values
    assert flag("COUNTROWS(VALUES('Sales'[Region]))") is not None
    assert flag("COUNTROWS(DISTINCT('Sales'[Region]))") is not None
    assert flag("countrows(values([Region]))") is not None  # case-insensitive
    assert flag("DIVIDE(COUNTROWS(VALUES('T'[Col])), [Total])") is not None  # nested


def test_countrows_values_message_names_distinctcount():
    msg = antipattern.countrows_values("COUNTROWS(VALUES('T'[Col]))")
    assert msg is not None
    assert "DISTINCTCOUNT" in msg


def test_countrows_values_leaves_other_shapes_alone():
    flag = antipattern.countrows_values
    assert flag("COUNTROWS('Sales')") is None  # plain table
    assert flag("COUNTROWS(VALUES('Sales'))") is None  # whole table, not a column
    assert flag("COUNTROWS(FILTER('Sales', [A] > 0))") is None  # rule 17's shape
    assert flag("SUM([Amount])") is None
    assert flag("COUNTROWS(VALUES(") is None  # unparseable → no wrong advice


def test_if_isblank_coalesce_flags_repeated_expression():
    flag = antipattern.if_isblank_coalesce
    assert flag("IF(ISBLANK([Amount]), 0, [Amount])") is not None
    assert flag("IF(ISBLANK('Sales'[Qty]), 1, 'Sales'[Qty])") is not None
    assert flag("if(isblank([a]), 0, [a])") is not None  # case-insensitive
    nested = "SUMX('Sales', IF(ISBLANK([P]), [Q], [P]))"
    assert flag(nested) is not None  # nested inside a larger expression


def test_if_isblank_coalesce_message_names_coalesce():
    msg = antipattern.if_isblank_coalesce("IF(ISBLANK([Amount]), 0, [Amount])")
    assert msg is not None
    assert "COALESCE(x, y)" in msg


def test_if_isblank_coalesce_leaves_genuine_branches_alone():
    flag = antipattern.if_isblank_coalesce
    assert flag("IF(ISBLANK([A]), 0, [B])") is None  # different else value
    assert flag("IF([Amount] > 0, [Amount], 0)") is None  # not an ISBLANK test
    assert flag("IF(ISBLANK([Amount]), 0)") is None  # two-argument IF
    assert flag("ISBLANK([Amount])") is None  # no IF at all
    assert flag("COALESCE([Amount], 0)") is None
    assert flag("IF(ISBLANK(") is None  # unparseable → silent


def test_summarize_extra_column_flags_computed_argument():
    flag = antipattern.summarize_extra_column
    assert flag("SUMMARIZE('Sales', [Region], [Qty] + 1)") is not None
    assert flag("SUMMARIZE('Sales', [Region], COUNTROWS('U'))") is not None
    assert flag("SUMMARIZE('Sales', [Region], 42)") is not None
    assert flag("summarize('Sales', [R], [Q] * 2)") is not None  # case-insensitive
    nested = "SUMX(SUMMARIZE('Sales', [R], [Q] + 1), [R])"
    assert flag(nested) is not None  # nested inside a larger expression


def test_summarize_extra_column_message_names_addcolumns():
    msg = antipattern.summarize_extra_column("SUMMARIZE('T', [A], [B] + 1)")
    assert msg is not None
    assert "ADDCOLUMNS" in msg


def test_summarize_extra_column_leaves_grouping_alone():
    flag = antipattern.summarize_extra_column
    assert flag("SUMMARIZE('Sales', [Region], 'Sales'[Product])") is None
    assert flag("SUMMARIZE('Sales', [Region])") is None  # plain grouping
    assert flag("ADDCOLUMNS(SUMMARIZE('Sales', [R]), [Q] + 1)") is None  # correct pattern
    assert flag("SUM('Sales'[Qty])") is None  # not a SUMMARIZE
    assert flag("SUMMARIZE(") is None  # unparseable → silent


def test_summarize_extra_column_allows_name_expression_pairs_and_rollup():
    flag = antipattern.summarize_extra_column
    assert flag("SUMMARIZE(T, T[a], \"Tot\", SUM(T[b]))") is None
    assert flag("SUMMARIZE(T, T[a], \"Tot\", SUM(T[b]), \"N\", COUNTROWS(T))") is None
    assert flag("SUMMARIZE(T, ROLLUP(T[a], T[b]), \"Tot\", SUM(T[c]))") is None
    assert flag("SUMMARIZE(T, ROLLUP(T[a]), \"Sub\", ISSUBTOTAL(T[a]))") is None
    assert flag("SUMMARIZE(T, ROLLUPGROUP(T[a], T[b]), T[c])") is None
    assert flag("SUMMARIZE(T, ROLLUPADDISSUBTOTAL(T[a], \"Sub\"))") is None
    # an unpaired computed argument is still flagged
    assert flag("SUMMARIZE(T, T[a], \"Tot\", SUM(T[b]), [x] + 1)") is not None


def test_summarize_extra_column_flags_unpaired_name_literal():
    flag = antipattern.summarize_extra_column
    assert flag("SUMMARIZE('T', [A], \"name\")") is not None
    assert flag("SUMMARIZE('T', \"name\")") is not None


def test_if_iserror_iferror_flags_hand_rolled_form():
    flag = antipattern.if_iserror_iferror
    assert flag("IF(ISERROR([A]), 0, [A])") is not None
    assert flag("IF(ISERROR('Sales'[Qty]), BLANK(), 'Sales'[Qty])") is not None
    assert flag("if(iserror([a]), 0, [a])") is not None  # case-insensitive
    nested = "SUMX('Sales', IF(ISERROR([P]), [Q], [P]))"
    assert flag(nested) is not None  # nested inside a larger expression


def test_if_iserror_iferror_message_names_iferror():
    msg = antipattern.if_iserror_iferror("IF(ISERROR([A]), 0, [A])")
    assert msg is not None
    assert "IFERROR(x, y)" in msg


def test_if_iserror_iferror_leaves_genuine_conditionals_alone():
    flag = antipattern.if_iserror_iferror
    assert flag("IF(ISERROR([A]), 0, [B])") is None  # different else value
    assert flag("IF([A] > 0, [A], 0)") is None  # not an ISERROR test
    assert flag("IF(ISERROR([A]), 0)") is None  # two-argument IF
    assert flag("ISERROR([A])") is None  # no IF at all
    assert flag("IFERROR([A], 0)") is None
    assert flag("IF(ISERROR(") is None  # unparseable → silent


def test_and_in_calculate_flags_and_filters():
    flag = antipattern.and_in_calculate
    assert flag("CALCULATE([m], AND([A] > 0, [B] < 10))") is not None
    assert flag("CALCULATE([m], a && b)") is not None
    assert flag("CALCULATETABLE('T', AND(a, b))") is not None
    nested = "SUMX('T', CALCULATE([m], AND(a, b)))"
    assert flag(nested) is not None  # nested inside a larger expression


def test_and_in_calculate_message_says_split_arguments():
    msg = antipattern.and_in_calculate("CALCULATE(m, AND(a, b))")
    assert msg is not None
    assert "own filter argument" in msg


def test_and_in_calculate_leaves_or_and_split_filters_alone():
    flag = antipattern.and_in_calculate
    assert flag("CALCULATE([m], OR(a, b))") is None  # OR must not be split
    assert flag("CALCULATE([m], a || b)") is None
    assert flag("CALCULATE([m], [A] > 0, [B] < 10)") is None  # already split
    assert flag("CALCULATE([m], [A] > 0)") is None
    assert flag("AND(a, b)") is None  # not inside CALCULATE
    assert flag("IF(AND(a, b), 1, 2)") is None
    assert flag("CALCULATE(") is None  # unparseable → silent


def test_unused_variable_flags_dead_binding():
    flag = antipattern.unused_variable
    assert flag("VAR a = 1 RETURN 2") is not None
    assert flag("VAR a = 1 VAR b = 2 RETURN b") is not None  # first is dead
    assert flag("VAR a = 1 VAR b = 2 RETURN 3") is not None  # both dead, first reports


def test_unused_variable_message_names_the_variable():
    msg = antipattern.unused_variable("VAR Total = 1 RETURN 2")
    assert msg is not None
    assert "Total" in msg


def test_unused_variable_accepts_live_bindings():
    flag = antipattern.unused_variable
    assert flag("VAR a = 1 RETURN a + 1") is None  # read in RETURN
    assert flag("VAR a = 1 VAR b = a + 1 RETURN b") is None  # read by later VAR
    assert flag("VAR Total = 1 RETURN total * 2") is None  # case-insensitive
    assert flag("VAR a = VAR b = 1 RETURN b RETURN a") is None  # nested VAR value
    assert flag("VAR a = 1 RETURN -a") is None  # read under a unary operator
    assert flag("VAR a = 1 RETURN {a, 2}") is None  # read inside a list literal
    # nested VAR value + binary right operand: walks every _walk_idents branch
    assert flag("VAR a = 1 VAR b = VAR c = 2 RETURN c + a RETURN b") is None
    assert flag("SUM([Amount])") is None  # no VAR block at all
    assert flag("VAR a = 1 RETURN a") is None
    assert flag("VAR a = ") is None  # unparseable → silent


def test_countrows_zero_flags_emptiness_comparisons():
    flag = antipattern.countrows_zero
    assert flag("IF(COUNTROWS('Sales') = 0, 1, 2)") is not None
    assert flag("COUNTROWS('Sales') <> 0") is not None
    assert flag("COUNTROWS('Sales') > 0") is not None
    assert flag("0 = COUNTROWS('Sales')") is not None  # reversed operands
    assert flag("0 < COUNTROWS('Sales')") is not None  # reversed >


def test_countrows_zero_message_names_isempty():
    msg = antipattern.countrows_zero("COUNTROWS('T') = 0")
    assert msg is not None
    assert "ISEMPTY" in msg


def test_countrows_zero_leaves_other_comparisons_alone():
    flag = antipattern.countrows_zero
    assert flag("COUNTROWS('Sales') = 1") is None  # not an emptiness test
    assert flag("COUNTROWS('Sales') < 0") is None  # impossible, not emptiness
    assert flag("0 > COUNTROWS('Sales')") is None  # impossible, reversed
    assert flag("SUM([Amount]) = 0") is None  # not COUNTROWS
    assert flag("COUNTROWS('Sales') + 1") is None  # not a comparison
    assert flag("COUNTROWS(") is None  # unparseable → silent


def test_double_negation_flags_wrapped_not():
    flag = antipattern.double_negation
    assert flag("NOT(NOT(x))") is not None
    assert flag("!(!x)") is not None
    assert flag("NOT(!x)") is not None  # mixed spellings cancel too
    assert flag("IF(NOT(NOT(x)), 1, 2)") is not None  # nested in a larger expression
    assert flag("VAR a = NOT(NOT(x)) RETURN a") is not None  # inside a VAR block
    assert flag("{NOT(NOT(x))}") is not None  # inside a list literal
    assert flag("NOT(NOT(NOT(x)))") is not None  # reports once


def test_double_negation_message_says_it_cancels():
    msg = antipattern.double_negation("NOT(NOT(x))")
    assert msg is not None
    assert "is just x" in msg


def test_double_negation_leaves_single_negation_alone():
    flag = antipattern.double_negation
    assert flag("NOT(x)") is None
    assert flag("!x") is None
    assert flag("SUM(NOT(x))") is None
    assert flag("-(-x)") is None  # arithmetic negation, not NOT
    assert flag("NOT(") is None  # unparseable → silent


def test_true_comparison_flags_boolean_against_literal():
    flag = antipattern.true_comparison
    assert flag("FILTER('Sales', [Active] = TRUE())") is not None
    assert flag("FILTER('Sales', TRUE() = [Active])") is not None  # reversed
    assert flag("IF([Active] = FALSE(), 1, 2)") is not None
    assert flag("IF([Active] <> TRUE(), 1, 2)") is not None
    assert flag("CALCULATE([m], [Active] = TRUE())") is not None  # nested


def test_true_comparison_message_says_drop_the_comparison():
    msg = antipattern.true_comparison("[f] = TRUE()")
    assert msg is not None
    assert "write the column directly" in msg  # shape-aware message


def test_true_comparison_leaves_real_boolean_uses_alone():
    flag = antipattern.true_comparison
    assert flag("IF(x, TRUE(), FALSE())") is None  # rule 16's shape, no == comparison
    assert flag("IF([f], TRUE, FALSE)") is None  # bare identifiers, not calls
    assert flag("FILTER('T', [f])") is None  # no comparison at all
    assert flag("[f] = [g]") is None  # no TRUE()/FALSE() call
    assert flag("IF(TRUE(), 1, 2)") is None  # TRUE() not in a comparison
    assert flag("[f] = ") is None  # unparseable → silent


def test_distinctcount_values_flags_redundant_wrap():
    flag = antipattern.distinctcount_values
    assert flag("DISTINCTCOUNT(VALUES('Sales'[Region]))") is not None
    assert flag("DISTINCTCOUNT(DISTINCT([Region]))") is not None
    assert flag("IF(DISTINCTCOUNT(VALUES([R])) > 3, 1, 0)") is not None  # nested


def test_distinctcount_values_message_names_direct_call():
    msg = antipattern.distinctcount_values("DISTINCTCOUNT(VALUES([R]))")
    assert msg is not None
    assert "DISTINCTCOUNT(col)" in msg


def test_distinctcount_values_leaves_real_uses_alone():
    flag = antipattern.distinctcount_values
    assert flag("DISTINCTCOUNT([Region])") is None  # already direct
    assert flag("DISTINCTCOUNT(VALUES('Sales'))") is None  # table arg, not a column
    assert flag("VALUES('Sales'[Region])") is None  # VALUES alone is fine
    assert flag("COUNTROWS(VALUES([Region]))") is None  # rule 19's shape
    assert flag("DISTINCTCOUNT(") is None  # unparseable → silent


def test_if_same_branches_flags_identical_branches():
    flag = antipattern.if_same_branches
    assert flag("IF([cond], [x] * 2, [x] * 2)") is not None
    assert flag("IF([cond], [X] * 2, [x] * 2)") is not None  # case-insensitive
    assert flag("IF([cond], 2, 2.0)") is not None  # numbers compare by value
    assert flag("SUMX('T', IF([c], [x], [x]))") is not None  # nested
    assert flag("IF([c], SUM([a]), SUM([a]))") is not None  # whole calls


def test_if_same_branches_message_says_drop_the_condition():
    msg = antipattern.if_same_branches("IF([c], [x], [x])")
    assert msg is not None
    assert "condition" in msg


def test_if_same_branches_leaves_other_ifs_alone():
    flag = antipattern.if_same_branches
    assert flag("IF([cond], [x], [y])") is None  # genuinely different
    assert flag("IF([cond], 2, 3)") is None
    assert flag("IF(TRUE(), [x], [y])") is None  # rule 16's territory
    assert flag('IF([c], "a", "A")') is None  # strings keep their case
    assert flag("IF([c], 't', 'T')") is not None  # table refs fold case
    assert flag("IF(") is None  # unparseable → silent


def test_if_same_branches_compares_composite_shapes():
    flag = antipattern.if_same_branches
    assert flag("IF([c], {[a], 2}, {[a], 2})") is not None  # list literals
    assert flag("IF([c], NOT([a]), NOT([A]))") is not None  # unary operators
    assert flag("IF([c], VAR v = 1 RETURN v, VAR v = 1 RETURN v)") is not None  # VAR blocks
    assert flag("IF([c], 'T', 'T')") is not None  # table-ref branches
    assert flag("IF([c], 't', 'T')") is not None  # table names fold case
    assert flag("IF([c], 'Sales'[X] * 2, 'Sales'[x] * 2)") is not None  # qualified columns
    assert flag("IF([c], {[a], 2}, {[a], 3})") is None  # different lists


def test_sumx_constant_flags_literal_constants():
    flag = antipattern.sumx_constant
    assert flag("SUMX('Sales', 1)") is not None
    assert flag("SUMX('Sales', 3)") is not None
    assert flag("SUMX('Sales', -1)") is not None  # negated literal
    assert flag("SUMX(FILTER('Sales', [x] > 0), 2)") is not None  # any table arg
    assert flag("CALCULATE(SUMX('T', 1))") is not None  # nested


def test_sumx_constant_message_suggests_countrows():
    msg = antipattern.sumx_constant("SUMX('T', 1)")
    assert msg is not None
    assert "COUNTROWS" in msg


def test_sumx_constant_leaves_expressions_and_other_iterators_alone():
    flag = antipattern.sumx_constant
    assert flag("SUMX('Sales', [Amount])") is None  # real column
    assert flag("SUMX('Sales', 1 + 1)") is None  # not a bare literal
    assert flag("AVERAGEX('T', 1)") is None  # BLANK on empty tables
    assert flag("MAXX('T', 1)") is None  # same empty-table caveat
    assert flag("SUMX(") is None  # unparseable → silent


def test_blank_not_equal_flags_inequality_against_blank():
    flag = antipattern.blank_not_equal
    assert flag("FILTER('T', [x] <> BLANK())") is not None
    assert flag("BLANK() <> [x]") is not None  # reversed operands
    assert flag("CALCULATE([m], [x] <> BLANK())") is not None  # nested


def test_blank_not_equal_message_names_not_isblank():
    msg = antipattern.blank_not_equal("[x] <> BLANK()")
    assert msg is not None
    assert "NOT(ISBLANK(x))" in msg


def test_blank_not_equal_leaves_equality_and_others_alone():
    flag = antipattern.blank_not_equal
    assert flag("IF([x] = BLANK(), 1, 2)") is None  # rule 4's territory
    assert flag("[x] > BLANK()") is None  # not the <> operator
    assert flag("[x] <> 3") is None  # not a BLANK() call
    assert flag("<> BLANK()") is None  # unparseable → silent


def test_trim_nested_flags_double_trim():
    flag = antipattern.trim_nested
    assert flag("TRIM(TRIM([Name]))") is not None
    assert flag("TRIM(TRIM(TRIM([Name])))") is not None  # triple reports once
    assert flag('IF(TRIM(TRIM([Name])) = "x", 1, 0)') is not None  # nested


def test_trim_nested_message_says_one_call():
    msg = antipattern.trim_nested("TRIM(TRIM([Name]))")
    assert msg is not None
    assert "idempotent" in msg


def test_trim_nested_leaves_other_strings_alone():
    flag = antipattern.trim_nested
    assert flag("TRIM([Name])") is None
    assert flag("TRIM(LOWER(TRIM([Name])))") is None  # not adjacent pair
    assert flag("TRIM(TRIM(") is None  # unparseable → silent


def test_filter_true_flags_pass_through_filter():
    flag = antipattern.filter_true
    assert flag("FILTER('Sales', TRUE())") is not None
    assert flag("CALCULATE([m], FILTER('T', TRUE()))") is not None  # nested


def test_filter_true_message_says_write_the_table():
    msg = antipattern.filter_true("FILTER('T', TRUE())")
    assert msg is not None
    assert "write t" in msg


def test_filter_true_leaves_real_filters_alone():
    flag = antipattern.filter_true
    assert flag("FILTER('Sales', [x] > 0)") is None  # real condition
    assert flag("FILTER('Sales', FALSE())") is None  # no one-call replacement
    assert flag("FILTER('Sales', TRUE)") is None  # bare identifier
    assert flag("FILTER('Sales', 1)") is None  # 1 is not TRUE() in DAX
    assert flag("FILTER(") is None  # unparseable → silent


def test_identity_arithmetic_flags_only_multiplicative_identities():
    flag = antipattern.identity_arithmetic
    assert flag("[x] * 1") is not None
    assert flag("1 * [x]") is not None
    assert flag("[x] / 1") is not None
    assert flag("SUMX('T', [a] * 1)") is not None  # nested


def test_identity_arithmetic_message_says_drop_the_operation():
    msg = antipattern.identity_arithmetic("[x] * 1")
    assert msg is not None
    assert "drop the operation" in msg


def test_identity_arithmetic_leaves_real_arithmetic_alone():
    flag = antipattern.identity_arithmetic
    assert flag("0 - [x]") is None  # negation, not identity
    assert flag("1 / [x]") is None  # reciprocal, not identity
    assert flag("[x] + BLANK()") is None  # not a numeric literal
    assert flag("0 * [x]") is None  # absorbing, not identity
    assert flag("[x] * 2") is None
    assert flag("+ 0") is None  # unparseable → silent
    # additive zero converts BLANK to 0 — a zero-forcing idiom, not noise
    assert flag("[x] + 0") is None
    assert flag("0 + [x]") is None
    assert flag("[x] - 0") is None
    assert flag("[x] + -0") is None


def test_idempotent_nested_flags_all_four_functions():
    flag = antipattern.idempotent_nested
    for fn in ("UPPER", "LOWER", "ABS", "INT"):
        assert flag(f"{fn}({fn}([x]))") is not None, fn
    assert flag("CALCULATE([m], ABS(ABS([x])) > 0)") is not None  # nested


def test_idempotent_nested_message_names_the_function():
    msg = antipattern.idempotent_nested("ABS(ABS([x]))")
    assert msg is not None
    assert "ABS" in msg


def test_idempotent_nested_leaves_other_shapes_alone():
    flag = antipattern.idempotent_nested
    assert flag("TRIM(TRIM([s]))") is None  # rule 32's territory
    assert flag("UPPER(LOWER([s]))") is None  # compose, not cancel
    assert flag("UPPER([s])") is None
    assert flag("ABS(ABS(ABS([x])))") is not None  # triple reports once
    assert flag("INT(") is None  # unparseable → silent


def test_countx_constant_flags_constant_tallies():
    flag = antipattern.countx_constant
    assert flag("COUNTX('Sales', 1)") is not None
    assert flag("COUNTAX('Sales', 3)") is not None  # also COUNTAX
    assert flag("COUNTX('Sales', -1)") is not None  # negated literal
    assert flag("CALCULATE(COUNTX('T', 1))") is not None  # nested


def test_countx_constant_message_suggests_countrows():
    msg = antipattern.countx_constant("COUNTX('T', 1)")
    assert msg is not None
    assert "COUNTROWS" in msg


def test_countx_constant_leaves_expressions_alone():
    flag = antipattern.countx_constant
    assert flag("COUNTX('Sales', [Amount])") is None
    assert flag("COUNTAX('Sales', TRUE())") is None  # not a numeric literal
    assert flag("SUMX('T', 1)") is None  # SUM's, rule 30's territory
    assert flag("COUNTX(") is None  # unparseable → silent


def test_power_identity_flags_trivial_exponents():
    flag = antipattern.power_identity
    assert flag("POWER([x], 1)") is not None
    assert flag("POWER([x], 0)") is not None
    assert flag("POWER([x], -0)") is not None  # negated zero is still 0
    assert flag("IF(POWER([x], 1) > 0, 1, 0)") is not None  # nested


def test_power_identity_messages_distinguish_the_two():
    one = antipattern.power_identity("POWER([x], 1)")
    zero = antipattern.power_identity("POWER([x], 0)")
    assert one is not None and zero is not None
    assert "base" in one
    assert "1" in zero


def test_power_identity_leaves_real_powers_alone():
    flag = antipattern.power_identity
    assert flag("POWER([x], 2)") is None
    assert flag("POWER([x], -1)") is None  # reciprocal, not identity
    assert flag("POWER(1, [x])") is None  # base, not exponent
    assert flag("POWER([x], [y])") is None  # non-literal exponent
    assert flag("POW(") is None  # unparseable → silent


def test_absorbed_boolean_flags_absorbing_constants():
    flag = antipattern.absorbed_boolean
    assert flag("OR(TRUE(), [x])") is not None
    assert flag("OR([x], TRUE())") is not None  # either side
    assert flag("TRUE() || [x]") is not None  # infix
    assert flag("[x] || TRUE()") is not None
    assert flag("AND(FALSE(), [x])") is not None
    assert flag("FALSE() && [x]") is not None
    assert flag("IF(OR(TRUE(), [x]), 1, 0)") is not None  # nested


def test_absorbed_boolean_message_says_drop_the_rest():
    msg = antipattern.absorbed_boolean("OR(TRUE(), [x])")
    assert msg is not None
    assert "absorbs" in msg


def test_absorbed_boolean_leaves_identities_and_real_logic_alone():
    flag = antipattern.absorbed_boolean
    assert flag("OR(FALSE(), [x])") is None  # identity, not absorption
    assert flag("AND(TRUE(), [x])") is None  # identity, not absorption
    assert flag("OR([x], [y])") is None
    assert flag("AND([x], [y])") is None
    assert flag("OR(TRUE") is None  # unparseable → silent


def test_coalesce_trailing_blank_flags_trailing_and_single():
    flag = antipattern.coalesce_trailing_blank
    assert flag("COALESCE([x], BLANK())") is not None
    assert flag("COALESCE([x], [y], BLANK())") is not None  # after alternatives
    assert flag("COALESCE([x])") is not None  # single argument
    assert flag("SUMX('T', COALESCE([a], BLANK()))") is not None  # nested


def test_coalesce_trailing_blank_messages_distinguish_shapes():
    trailing = antipattern.coalesce_trailing_blank("COALESCE([x], BLANK())")
    single = antipattern.coalesce_trailing_blank("COALESCE([x])")
    assert trailing is not None and single is not None
    assert "trailing" in trailing
    assert "one argument" in single


def test_coalesce_trailing_blank_leaves_meaningful_shapes_alone():
    flag = antipattern.coalesce_trailing_blank
    assert flag("COALESCE([x], BLANK(), [y])") is None  # middle BLANK short-circuits
    assert flag("COALESCE([x], 0)") is None
    assert flag("COALESCE([x], [y])") is None
    assert flag("COALESCE(") is None  # unparseable → silent


def test_nested_same_predicate_flags_both_branch_positions():
    flag = antipattern.nested_same_predicate
    assert flag("IF([c], IF([c], 1, 2), 3)") is not None  # true branch
    assert flag("IF([c], 3, IF([c], 1, 2))") is not None  # else branch
    assert flag("IF([c], IF([C], 1, 2), 3)") is not None  # predicate folds case


def test_nested_same_predicate_message_says_collapse():
    msg = antipattern.nested_same_predicate("IF([c], IF([c], 1, 2), 3)")
    assert msg is not None
    assert "collapse" in msg


def test_nested_same_predicate_leaves_other_nesting_alone():
    flag = antipattern.nested_same_predicate
    assert flag("IF([c], IF([d], 1, 2), 3)") is None  # different predicates
    assert flag("IF([c], SUMX('T', IF([c], 1, 2)), 3)") is None  # not a direct branch
    assert flag("IF([c], IF([c] * 1, 1, 2), 3)") is None  # different tree shape
    assert flag("IF([c], 1, 2)") is None
    assert flag("IF(") is None  # unparseable → silent


def test_constant_condition_flags_true_and_false_branches():
    flag = antipattern.constant_condition
    assert flag("IF(TRUE(), [Revenue], [Cost])") is not None
    assert flag("IF(FALSE(), [Revenue], [Cost])") is not None
    assert flag("SUMX('T', IF(TRUE(), 1, 2))") is not None  # nested


def test_constant_condition_messages_name_the_live_branch():
    true_msg = antipattern.constant_condition("IF(TRUE(), [A], [B])")
    false_msg = antipattern.constant_condition("IF(FALSE(), [A], [B])")
    assert true_msg is not None and false_msg is not None
    assert "first" in true_msg
    assert "else" in false_msg


def test_constant_condition_leaves_real_conditions_alone():
    flag = antipattern.constant_condition
    assert flag("IF([c], 1, 2)") is None
    assert flag("IF(TRUE, 1, 2)") is None  # bare identifier
    assert flag("IF(TRUE, TRUE(), FALSE())") is None  # not a call condition
    assert flag("IF(TRUE(), 1)") is None  # two arguments — parser's concern


def test_duplicate_coalesce_flags_repeated_arguments():
    flag = antipattern.duplicate_coalesce
    assert flag("COALESCE([x], [x])") is not None
    assert flag("COALESCE([x], [x], [y])") is not None  # after alternatives
    assert flag("COALESCE([x], [X], [y])") is not None  # identifiers fold case
    assert flag("COALESCE([x], BLANK(), BLANK())") is not None


def test_duplicate_coalesce_message_says_unreachable():
    msg = antipattern.duplicate_coalesce("COALESCE([x], [x], [y])")
    assert msg is not None
    assert "unreachable" in msg


def test_duplicate_coalesce_leaves_distinct_arguments_alone():
    flag = antipattern.duplicate_coalesce
    assert flag("COALESCE([x], [y], [z])") is None
    assert flag("COALESCE([x])") is None  # single argument, rule 39's territory
    assert flag("COALESCE(") is None  # unparseable → silent


def test_if_isblank_coalesce_blank_branch_collapses_to_the_expression():
    msg = antipattern.if_isblank_coalesce("IF(ISBLANK([x]), BLANK(), [x])")
    assert msg is not None
    assert "write x directly" in msg  # no COALESCE detour
    assert "COALESCE" not in msg


def test_if_isblank_coalesce_non_blank_yes_branch_keeps_coalesce_advice():
    msg = antipattern.if_isblank_coalesce("IF(ISBLANK([Amt]), 0, [Amt])")
    assert msg is not None
    assert "COALESCE(x, y)" in msg


def test_duplicate_boolean_operand_flags_identical_operands():
    flag = antipattern.duplicate_boolean_operand
    assert flag("[c] && [c]") is not None
    assert flag("[c] || [c]") is not None
    assert flag("AND([c], [c])") is not None
    assert flag("OR([c], [c])") is not None
    assert flag("AND([c], [C])") is not None  # identifiers fold case
    assert flag("AND([a] + 0, [a] + 0)") is not None
    assert flag("IF([x] > 0 && [x] > 0, 1, 0)") is not None  # nested


def test_duplicate_boolean_operand_message_says_keep_one():
    msg = antipattern.duplicate_boolean_operand("[c] && [c]")
    assert msg is not None
    assert "keep one" in msg


def test_duplicate_boolean_operand_leaves_distinct_operands_alone():
    flag = antipattern.duplicate_boolean_operand
    assert flag("[c] && [d]") is None
    assert flag("[c] || [c] && [c]") is not None  # a dup inside counts
    assert flag("[c] + [c]") is None  # arithmetic, not boolean
    assert flag("] &&&") is None  # unparseable → silent


def test_indicator_sum_flags_indicator_if():
    flag = antipattern.indicator_sum
    assert flag("SUMX('Sales', IF([Qty] > 0, 1, 0))") is not None
    assert flag("CALCULATE(SUMX('T', IF([x] > 0, 1, 0)))") is not None  # nested


def test_indicator_sum_message_suggests_filter():
    msg = antipattern.indicator_sum("SUMX('T', IF([x] > 0, 1, 0))")
    assert msg is not None
    assert "FILTER" in msg


def test_indicator_sum_leaves_other_shapes_alone():
    flag = antipattern.indicator_sum
    assert flag("SUMX('Sales', IF([x] > 0, 0, 1))") is None  # inverted
    assert flag("SUMX('Sales', IF([x] > 0, 1, 1))") is None  # rule 29's shape
    assert flag("""SUMX('Sales', IF([x] > 0, "1", "0"))""") is None  # strings
    assert flag("SUMX('Sales', [Qty])") is None
    assert flag("SUMX(") is None  # unparseable → silent


def test_power_identity_flags_caret_identities():
    flag = antipattern.power_identity
    assert flag("[x] ^ 1") is not None
    assert flag("[x] ^ 0") is not None
    assert flag("[x] ^ -0") is not None  # negated zero is still 0
    assert flag("2 ^ -[y]") is None  # non-literal (negated) exponent
    assert flag("[x] ^ 2") is None
    assert flag("[x] ^ -1") is None
    assert flag("[x] ^ [y]") is None


def test_power_identity_caret_message_mentions_caret():
    msg = antipattern.power_identity("[x] ^ 1")
    assert msg is not None
    assert "^ 1" in msg


def test_if_isblank_coalesce_not_isblank_collapses_to_the_expression():
    msg = antipattern.if_isblank_coalesce("IF(NOT(ISBLANK([x])), [x], BLANK())")
    assert msg is not None
    assert "write x directly" in msg
    # bang-spelling must also collapse
    bang = antipattern.if_isblank_coalesce("IF(!ISBLANK([x]), [x], BLANK())")
    assert bang is not None
    assert "write x directly" in bang


def test_if_isblank_coalesce_not_isblank_requires_matching_branches():
    flag = antipattern.if_isblank_coalesce
    assert flag("IF(NOT(ISBLANK([x])), [x], [y])") is None  # else not BLANK()
    assert flag("IF(NOT(ISBLANK([x])), [y], BLANK())") is None  # yes not the tested expr
    assert flag("IF([cond], [x], BLANK())") is None  # condition not ISBLANK


def test_complementary_logic_flags_tautologies():
    flag = antipattern.complementary_logic
    assert flag("[x] || NOT([x])") is not None
    assert flag("NOT([x]) || [x]") is not None
    assert flag("[x] && NOT([x])") is not None
    assert flag("OR([x], NOT([x]))") is not None
    assert flag("AND([x], ![x])") is not None


def test_complementary_logic_leaves_other_logic_alone():
    flag = antipattern.complementary_logic
    assert flag("[x] || [y]") is None
    assert flag("[x] || NOT([y])") is None
    assert flag("NOT([x])") is None
    assert flag("||") is None


def test_zero_divisor_flags_literal_zero():
    flag = antipattern.zero_divisor
    assert flag("DIVIDE([x], 0)") is not None
    assert flag("DIVIDE([x], -0)") is not None
    assert flag("DIVIDE([x], 0, 5)") is not None


def test_zero_divisor_leaves_real_division_alone():
    flag = antipattern.zero_divisor
    assert flag("DIVIDE([x], [y])") is None
    assert flag("DIVIDE([x], 2)") is None
    assert flag("DIVIDE([x], 1)") is None
    assert flag("DIVIDE(") is None


def test_self_comparison_flags_equal_operands():
    flag = antipattern.self_comparison
    assert flag("[x] = [x]") is not None
    assert flag("[x] <> [x]") is not None
    assert flag("[X] = [x]") is not None
    assert flag("IF([a] <> [a], 1, 0)") is not None


def test_self_comparison_leaves_other_shapes_alone():
    flag = antipattern.self_comparison
    assert flag("[x] = [y]") is None
    assert flag("[x] = 1") is None
    assert flag("SUM([x]) = SUM([x])") is None
    assert flag("[x] ==") is None


def test_self_subtraction_flags_same_operand():
    flag = antipattern.self_subtraction
    assert flag("[a] - [a]") is not None
    assert flag("[A] - [a]") is not None
    assert flag("SUMX('T', [qty] - [qty])") is not None


def test_self_subtraction_leaves_other_shapes_alone():
    flag = antipattern.self_subtraction
    assert flag("[a] - [b]") is None
    assert flag("[a] + [a]") is None
    assert flag("SUM([a]) - SUM([a])") is None
    assert flag("[a] -") is None


def test_trivial_var_flags_immediate_return():
    flag = antipattern.trivial_var
    assert flag("VAR a = [x] RETURN a") is not None
    assert flag("VAR Total = [x] + 1 RETURN total") is not None
    assert flag("SUMX('T', VAR v = [q] RETURN v)") is not None


def test_trivial_var_leaves_live_bindings_alone():
    flag = antipattern.trivial_var
    assert flag("VAR a = [x] RETURN a + 1") is None
    # the inner `VAR b = a + 1 RETURN b` is itself trivial and flags
    assert flag("VAR a = [x] VAR b = a + 1 RETURN b") is not None
    assert flag("VAR a = [x] VAR b = a + 1 RETURN b + 1") is None
    assert flag("VAR a = [x] RETURN [y]") is None
    assert flag("VAR a =") is None


def test_duplicate_minmax_flags_identical_arguments():
    flag = antipattern.duplicate_minmax
    assert flag("MAX([x], [x])") is not None
    assert flag("MIN([X], [x])") is not None
    assert flag("CALCULATE(MAX([a], [a]))") is not None


def test_duplicate_minmax_leaves_other_calls_alone():
    flag = antipattern.duplicate_minmax
    assert flag("MIN([x], [y])") is None
    assert flag("MAX([x], 0)") is None
    assert flag("MIN([x])") is None
    assert flag("MIN(") is None


def test_not_constant_flags_boolean_literals():
    flag = antipattern.not_constant
    assert flag("NOT(TRUE())") is not None
    assert flag("NOT(FALSE())") is not None
    assert flag("NOT(BLANK())") is not None
    assert flag("!TRUE()") is not None


def test_not_constant_leaves_expressions_alone():
    flag = antipattern.not_constant
    assert flag("NOT([x])") is None
    assert flag("NOT TRUE") is None
    assert flag("NOT(") is None


def test_selectedvalue_blank_default_flags_zero_arg_blank():
    flag = antipattern.selectedvalue_blank_default
    assert flag("SELECTEDVALUE('T'[c], BLANK())") is not None
    assert flag("SELECTEDVALUE([c], blank())") is not None


def test_selectedvalue_blank_default_leaves_real_fallbacks_alone():
    flag = antipattern.selectedvalue_blank_default
    assert flag("SELECTEDVALUE([c])") is None
    assert flag("SELECTEDVALUE([c], 0)") is None
    assert flag("SELECTEDVALUE([c], BLANK(), 1)") is None
    assert flag("SELECTEDVALUE(") is None


def test_if_switch_flags_nested_equality_lookups():
    flag = antipattern.if_switch
    assert flag("IF([x] = 1, 2, IF([x] = 2, 3, 4))") is not None
    assert flag("SUMX('T', IF([c] = 1, 2, IF([c] = 3, 4, 5)))") is not None


def test_if_switch_leaves_other_ifs_alone():
    flag = antipattern.if_switch
    assert flag("IF([x] = 1, 2, 3)") is None
    assert flag("IF([x] = 1, 2, IF([y] = 2, 3, 4))") is None
    assert flag("IF([x] > 1, 2, IF([x] = 2, 3, 4))") is None
    assert flag("IF([x] = 1, 2, IF([x] = 1, 3, 4))") is None
    assert flag("IF(") is None


def test_countrows_false_filter_flags_empty_filter():
    flag = antipattern.countrows_false_filter
    assert flag("COUNTROWS(FILTER('T', FALSE()))") is not None
    assert flag("CALCULATE(COUNTROWS(FILTER('T', FALSE())))") is not None


def test_countrows_false_filter_leaves_other_filters_alone():
    flag = antipattern.countrows_false_filter
    assert flag("COUNTROWS(FILTER('T', TRUE()))") is None
    assert flag("COUNTROWS(FILTER('T', [x] > 0))") is None
    assert flag("COUNTROWS('T')") is None
    assert flag("COUNTROWS(") is None


def test_nested_negated_predicate_flags_both_branches():
    flag = antipattern.nested_negated_predicate
    assert flag("IF([c], IF(NOT([c]), 1, 2), 3)") is not None
    assert flag("IF([c], 3, IF(NOT([C]), 1, 2))") is not None
    assert flag("SUMX('T', IF([x], IF(![x], 1, 2), 3))") is not None


def test_nested_negated_predicate_leaves_other_shapes_alone():
    flag = antipattern.nested_negated_predicate
    assert flag("IF([c], IF([c], 1, 2), 3)") is None  # rule 40's shape
    assert flag("IF([c], IF(NOT([d]), 1, 2), 3)") is None
    assert flag("IF([c], IF(NOT([c]), 1, 2), 3) + 1") is not None
    assert flag("IF([c], 1, 2)") is None


def test_divide_by_one_flags_literal_one():
    flag = antipattern.divide_by_one
    assert flag("DIVIDE([x], 1)") is not None
    assert flag("DIVIDE([x], -1)") is None
    assert flag("DIVIDE([x], 1, 0)") is not None
    assert flag("CALCULATE(DIVIDE([a], 1))") is not None


def test_divide_by_one_leaves_real_division_alone():
    flag = antipattern.divide_by_one
    assert flag("DIVIDE([x], [y])") is None
    assert flag("DIVIDE([x], 2)") is None
    assert flag("DIVIDE([x], 0)") is None  # rule 46's shape


def test_repeated_round_flags_same_precision():
    flag = antipattern.repeated_round
    assert flag("ROUND(ROUND([x], 2), 2)") is not None
    assert flag("ROUND(ROUND([x], [n]), [N])") is not None
    assert flag("SUMX('T', ROUND(ROUND([a], 0), 0))") is not None


def test_repeated_round_leaves_different_precision_alone():
    flag = antipattern.repeated_round
    assert flag("ROUND(ROUND([x], 2), 4)") is None
    assert flag("ROUND([x], 2)") is None
    assert flag("ROUNDUP(ROUNDUP([x], 2), 2)") is None
    assert flag("ROUND(") is None


def test_concatenate_two_args_flags_exactly_two():
    flag = antipattern.concatenate_two_args
    assert flag("CONCATENATE([a], [b])") is not None
    assert flag("SUMX('T', CONCATENATE([a], \"x\"))") is not None


def test_concatenate_two_args_leaves_other_shapes_alone():
    flag = antipattern.concatenate_two_args
    assert flag("[a] & [b]") is None
    assert flag("CONCATENATE([a])") is None
    assert flag("CONCATENATE([a], [b], [c])") is None
    assert flag("CONCATENATE(") is None


def test_empty_in_flags_empty_list():
    flag = antipattern.empty_in
    assert flag("[x] IN {}") is not None
    assert flag("IF([x] IN {}, 1, 2)") is not None


def test_empty_in_leaves_real_lists_alone():
    flag = antipattern.empty_in
    assert flag("[x] IN {1, 2}") is None
    assert flag("[x] = 1") is None
    assert flag("[x] IN [y]") is None
    assert flag("[x] IN") is None


def test_literal_condition_flags_numeric_comparisons():
    flag = antipattern.literal_condition
    assert flag("IF(1 = 1, 2, 3)") is not None
    assert flag("IF(1 <> 2, 2, 3)") is not None
    assert flag("IF(3 > 2, 2, 3)") is not None
    assert flag("SUMX('T', IF(1 < 2, [a], 0))") is not None


def test_literal_condition_leaves_live_conditions_alone():
    flag = antipattern.literal_condition
    assert flag("IF([x] = 1, 2, 3)") is None
    assert flag("IF(1 IN {1}, 2, 3)") is None
    assert flag("IF(1 && 2, 2, 3)") is None
    assert flag("IF(") is None


def test_literal_condition_handles_signed_numeric_literals():
    flag = antipattern.literal_condition
    yes = flag("IF(-1 = -1, 2, 3)") or ""
    assert "-1 = -1" in yes
    assert "yes branch (2)" in yes
    less = flag("IF(-1 < 0, 2, 3)") or ""
    assert "-1 < 0" in less
    assert "yes branch (2)" in less
    no = flag("IF(-1 > 0, 2, 3)") or ""
    assert "-1 > 0" in no
    assert "else branch (3)" in no


def test_coalesce_leading_blank_flags_leading_zero_arg_blank():
    flag = antipattern.coalesce_leading_blank
    assert flag("COALESCE(BLANK(), [x])") is not None
    assert flag("COALESCE(BLANK(), [x], [y])") is not None
    assert flag("SUMX('T', COALESCE(blank(), [a]))") is not None


def test_coalesce_leading_blank_leaves_others_alone():
    flag = antipattern.coalesce_leading_blank
    assert flag("COALESCE([x], BLANK())") is None  # rule 39's shape
    # both leading and trailing blanks present: this rule legitimately fires
    assert flag("COALESCE(BLANK(), [x], BLANK())") is not None
    assert flag("COALESCE(BLANK(1), [x])") is None
    assert flag("COALESCE(") is None


def test_switch_constant_first_case_flags():
    flag = antipattern.switch_constant_first_case
    assert flag("SWITCH(TRUE(), TRUE(), 1, 2)") is not None
    assert flag("SWITCH(TRUE(), true(), [a], [b], [c])") is not None


def test_switch_constant_first_case_leaves_others_alone():
    flag = antipattern.switch_constant_first_case
    assert flag("SWITCH(TRUE(), FALSE(), 1, 2)") is None
    assert flag("SWITCH(TRUE(), [c], 1, TRUE(), 2)") is None
    assert flag("SWITCH([x], TRUE(), 1, 2)") is None
    assert flag("SWITCH(TRUE(), TRUE(), 1)") is None
    assert flag("SWITCH(") is None


def test_coalesce_unreachable_flags_middle_blank():
    flag = antipattern.coalesce_unreachable_after_blank
    assert flag("COALESCE([x], BLANK(), [y])") is not None
    assert flag("COALESCE([a], [b], blank(), [c])") is not None


def test_coalesce_unreachable_leaves_end_positions_alone():
    flag = antipattern.coalesce_unreachable_after_blank
    assert flag("COALESCE([x], [y], BLANK())") is None  # rule 39
    assert flag("COALESCE(BLANK(), [x])") is None  # rule 61
    assert flag("COALESCE([x], [y])") is None


def test_redundant_distinct_flags_both_orders():
    flag = antipattern.redundant_distinct
    assert flag("DISTINCT(VALUES('T'[c]))") is not None
    assert flag("VALUES(DISTINCT('T'[c]))") is not None
    assert flag("CALCULATE(DISTINCT(VALUES([c])))") is not None


def test_redundant_distinct_leaves_real_calls_alone():
    flag = antipattern.redundant_distinct
    assert flag("VALUES('T'[c])") is None
    assert flag("DISTINCT('T'[c])") is None
    assert flag("DISTINCT(DISTINCT([c]))") is None
    assert flag("DISTINCT(") is None


def test_isblank_constant_flags_literals_and_blank():
    flag = antipattern.isblank_constant
    assert flag("ISBLANK(1)") is not None
    assert flag('ISBLANK("x")') is not None
    assert flag("ISBLANK(BLANK())") is not None


def test_isblank_constant_leaves_live_tests_alone():
    flag = antipattern.isblank_constant
    assert flag("ISBLANK([x])") is None
    assert flag("ISBLANK(SUM([x]))") is None
    assert flag("ISBLANK(TRUE())") is None
    assert flag("ISBLANK(") is None


def test_duplicate_switch_case_flags_repeat():
    flag = antipattern.duplicate_switch_case
    assert flag("SWITCH([x], 1, 2, 1, 3, 4)") is not None
    assert flag('SWITCH([x], "a", 1, "a", 2, 0)') is not None
    assert flag("CALCULATE(SWITCH([x], 1, 2, 1, 3, 4))") is not None


def test_duplicate_switch_case_leaves_distinct_cases_alone():
    flag = antipattern.duplicate_switch_case
    assert flag("SWITCH([x], 1, 2, 2, 3, 4)") is None
    assert flag("SWITCH([x], 1, 2, 1, 3)") is not None  # duplicate case, 3 is default
    assert flag("SWITCH([x], 1, 2, 3)") is None  # 3 is the default, not a case
    assert flag("SWITCH([x], 1, 2)") is None


def test_countrows_at_least_one_flags_both_orders():
    flag = antipattern.countrows_at_least_one
    assert flag("IF(COUNTROWS('T') >= 1, 1, 2)") is not None
    assert flag("IF(1 <= COUNTROWS('T'), 1, 2)") is not None


def test_countrows_at_least_one_leaves_other_bounds_alone():
    flag = antipattern.countrows_at_least_one
    assert flag("COUNTROWS('T') >= 2") is None
    assert flag("COUNTROWS('T') > 1") is None
    assert flag("COUNTROWS('T') = 1") is None
    assert flag("COUNTROWS(") is None


def test_countrows_at_least_one_requires_one_argument():
    flag = antipattern.countrows_at_least_one
    assert flag("COUNTROWS() >= 1") is None
    assert flag("1 <= COUNTROWS()") is None
    assert flag("COUNTROWS('T', 'U') >= 1") is None
    assert flag("1 <= COUNTROWS('T', 'U')") is None


def test_single_column_iterator_bare_flags_each_family():
    flag = antipattern.single_column_iterator_bare
    assert flag("SUMX('T', [Amount])") is not None
    assert flag("AVERAGEX('T', [Amount])") is not None
    assert flag("MINX('T', [Amount])") is not None
    assert flag("MAXX('T', [Amount])") is not None
    assert flag("SUMX('T', [Amount] * [Qty])") is None


def test_single_column_iterator_bare_leaves_qualified_form_alone():
    flag = antipattern.single_column_iterator_bare
    assert flag("SUMX('T', 'T'[Amount])") is None  # rule 14's shape
    assert flag("SUM('T'[Amount])") is None
    assert flag("SUMX(") is None


def test_single_column_iterator_bare_needs_a_table_reference():
    flag = antipattern.single_column_iterator_bare
    assert flag("SUMX(VALUES(P[n]), [Sales])") is None
    assert flag("SUMX(FILTER('T', [a] > 1), [Amount])") is None
    assert flag("SUMX(ALL('T'), [Amount])") is None
    assert flag("SUMX(Sales, [Amount])") is not None  # unquoted table name


def test_single_column_iterator_bare_excludes_var_table_names():
    flag = antipattern.single_column_iterator_bare
    assert flag("VAR t = FILTER('T', [a] > 1) RETURN SUMX(t, [Amount])") is None
    assert flag("VAR t = 'T' RETURN MAXX(t, [Amount])") is None
    assert flag("VAR x = 1 RETURN SUMX(Sales, [Amount])") is not None


def test_constant_condition_walks_nested_calls():
    """Rule 41 must apply inside iterators and larger expressions, not only at the root."""
    flag = antipattern.constant_condition
    assert flag("SUMX('T', IF(TRUE(), 1, 2))") is not None
    assert flag("CALCULATE([m], IF(FALSE(), [a], [b]))") is not None
    assert flag("IF(TRUE(), 1, 2) + 3") is not None
    assert flag("IF([c], 1, 2)") is None


def test_divide_alternate_messages_name_the_third_argument():
    assert "returns alt" in antipattern.zero_divisor("DIVIDE([x], 0, 5)")
    assert "always returns BLANK" in antipattern.zero_divisor("DIVIDE([x], 0)")
    assert "returns x" in antipattern.divide_by_one("DIVIDE([x], 1, 0)")
    assert "alternate" in antipattern.divide_by_one("DIVIDE([x], 1, 0)")


def test_negated_multiplication_flags_minus_one():
    flag = antipattern.negated_multiplication
    assert flag("[x] * -1") is not None
    assert flag("-1 * [x]") is not None
    assert flag("SUMX('T', [a] * -1)") is not None


def test_negated_multiplication_leaves_other_arithmetic_alone():
    flag = antipattern.negated_multiplication
    assert flag("[x] * 1") is None  # rule 34's shape
    assert flag("[x] * -2") is None
    assert flag("[x] + -1") is None
    assert flag("[x] / -1") is None  # division, rule 3


def test_self_call_comparison_flags_deterministic_calls():
    flag = antipattern.self_call_comparison
    assert flag("SUM([x]) = SUM([x])") is not None
    assert flag("IF(MAX([a], [b]) <> MAX([a], [b]), 1, 0)") is not None
    assert flag("ABS([x]) = ABS([X])") is not None


def test_self_call_comparison_never_flags_volatile_calls():
    flag = antipattern.self_call_comparison
    assert flag("NOW() = NOW()") is None
    assert flag("RAND() <> RAND()") is None
    assert flag("TODAY() = TODAY()") is None
    assert flag("[x] = [x]") is None  # rule 47's shape
    assert flag("SUM([x]) = SUM([y])") is None


def test_nested_isblank_flags_double_guard():
    flag = antipattern.nested_isblank
    assert flag("ISBLANK(ISBLANK([x]))") is not None
    assert flag("IF(ISBLANK(isblank([x])), 1, 2)") is not None


def test_nested_isblank_leaves_single_guards_alone():
    flag = antipattern.nested_isblank
    assert flag("ISBLANK([x])") is None
    assert flag("ISBLANK(SUM([x]))") is None
    assert flag("ISBLANK(") is None


def test_abs_zero_comparison_flags_equality():
    flag = antipattern.abs_zero_comparison
    assert flag("ABS([x]) = 0") is not None
    assert flag("0 = ABS([x])") is not None
    assert flag("IF(ABS([x]) = 0, 1, 2)") is not None


def test_abs_zero_comparison_leaves_other_bounds_alone():
    flag = antipattern.abs_zero_comparison
    assert flag("ABS([x]) = 1") is None
    assert flag("ABS([x]) < 0") is None  # rule 15's shape
    assert flag("ABS([x]) <= 0") is None
    assert flag("ABS([x]) <> 0") is None


def test_blank_in_minmax_flags_both_functions():
    flag = antipattern.blank_in_minmax
    assert flag("MAX([x], BLANK())") is not None
    assert flag("MIN(BLANK(), [x])") is not None


def test_blank_in_minmax_leaves_other_shapes_alone():
    flag = antipattern.blank_in_minmax
    assert flag("MAX([x], [y])") is None
    assert flag("MIN([x], 0)") is None
    assert flag("MAX([x])") is None
    assert flag("MAX(") is None


def test_if_repeats_condition_flags_repeated_test():
    flag = antipattern.if_repeats_condition
    assert flag("IF([x] > 0, 1, [x] > 0)") is not None
    assert flag("SUMX('T', IF([a] = 1, 2, [a] = 1))") is not None


def test_if_repeats_condition_leaves_live_conditions_alone():
    flag = antipattern.if_repeats_condition
    assert flag("IF([x] > 0, 1, [x] < 0)") is None
    assert flag("IF([x], 1, [x])") is None  # bare condition, not a comparison
    assert flag("IF(NOW() > [x], 1, NOW() > [x])") is None
    assert flag("IF([x] > 0, 1, 0)") is None


def test_if_always_blank_flags_both_arrangements():
    flag = antipattern.if_always_blank
    assert flag("IF(ISBLANK([x]), [x], BLANK())") is not None
    assert flag("IF(NOT(ISBLANK([x])), BLANK(), [x])") is not None


def test_if_always_blank_leaves_real_conditionals_alone():
    flag = antipattern.if_always_blank
    assert flag("IF(ISBLANK([x]), 0, [x])") is None  # rule 20's shape
    assert flag("IF([x], BLANK(), [y])") is None
    assert flag("IF(ISBLANK([x]), [y], BLANK())") is None
    assert flag("IF(") is None


def test_sumx_add_zero_flags_identity_add():
    flag = antipattern.sumx_add_zero
    assert flag("SUMX('T', [a] + 0)") is not None
    assert flag("SUMX('T', 0 + [a])") is not None
    assert flag("CALCULATE(SUMX('T', [a] + 0))") is not None


def test_sumx_add_zero_leaves_other_shapes_alone():
    flag = antipattern.sumx_add_zero
    assert flag("SUMX('T', [a] + 1)") is None
    assert flag("SUMX('T', [a] * 1)") is None
    # x - 0 is now supported by the generalized rule (issue #141)
    assert flag("SUM('T'[a])") is None


def test_true_comparison_message_is_shape_aware():
    msg = antipattern.true_comparison
    assert "write the column directly" in (msg("[flag] = TRUE()") or "")
    assert "write NOT col" in (msg("[flag] = FALSE()") or "")
    assert "write NOT col" in (msg("[flag] <> TRUE()") or "")
    assert "write the column directly" in (msg("[flag] <> FALSE()") or "")
    assert "[flag] <> FALSE()" in (msg("IF([f] <> FALSE(), 1, 2)") or "")


def test_plain_aggregate_family_includes_productx():
    flag = antipattern.single_column_iterator_bare
    assert flag("PRODUCTX('T', [a])") is not None
    assert "PRODUCT" in (flag("PRODUCTX('T', [a])") or "")


def test_iterator_add_identity_family_and_minus_zero():
    flag = antipattern.sumx_add_zero
    for name, plain in (("SUMX", "SUM"), ("MAXX", "MAX"), ("MINX", "MIN"),
                        ("AVERAGEX", "AVERAGE"), ("COUNTX", "COUNT"),
                        ("COUNTAX", "COUNTA"), ("PRODUCTX", "PRODUCT")):
        msg = flag(f"{name}('T', [a] + 0)")
        assert msg is not None and plain in msg, name
    assert flag("SUMX('T', [a] - 0)") is not None
    assert flag("SUMX('T', 0 - [a])") is None  # negation, not identity
    assert flag("SUMX('T', [a] + 1)") is None


def test_countrows_zero_message_is_shape_aware():
    flag = antipattern.countrows_zero
    eq = flag("COUNTROWS('T') = 0") or ""
    ne = flag("COUNTROWS('T') <> 0") or ""
    gt = flag("COUNTROWS('T') > 0") or ""
    assert "= 0" in eq and "ISEMPTY(t)" in eq
    assert "<> 0" in ne and "NOT(ISEMPTY(t))" in ne
    assert "> 0" in gt and "NOT(ISEMPTY(t))" in gt


def test_iterator_add_zero_message_names_operator():
    msg = antipattern.sumx_add_zero("SUMX('T', [a] - 0)") or ""
    assert "x - 0" in msg and "+/-" not in msg
    assert "x + 0" in (antipattern.sumx_add_zero("SUMX('T', [a] + 0)") or "")


def test_literal_condition_message_names_surviving_branch():
    yes = antipattern.literal_condition("IF(1 = 1, 2, 3)") or ""
    no = antipattern.literal_condition("IF(1 = 2, 2, 3)") or ""
    assert "yes branch (2)" in yes
    assert "else branch (3)" in no
    assert "1.0" not in yes


def test_divide_negated_flags_negative_one_divisor():
    msg = antipattern.divide_negated("DIVIDE([x], -1)") or ""
    assert "-x" in msg and "BLANK" in msg
    alt = antipattern.divide_negated("DIVIDE([x], -1, 0)") or ""
    assert "unreachable" in alt


def test_divide_negated_leaves_other_divisors_and_raw_division_alone():
    assert antipattern.divide_negated("DIVIDE([x], 1)") is None
    assert antipattern.divide_negated("DIVIDE([x], -2)") is None
    assert antipattern.divide_negated("[x] / -1") is None


def test_abs_nonpositive_flags_both_operand_orders():
    msg = antipattern.abs_nonpositive("ABS([x]) <= 0") or ""
    mirrored = antipattern.abs_nonpositive("0 >= ABS([x])") or ""
    assert "x = 0" in msg
    assert mirrored == msg


def test_abs_nonpositive_leaves_strict_and_positive_bounds_alone():
    assert antipattern.abs_nonpositive("ABS([x]) < 0") is None
    assert antipattern.abs_nonpositive("ABS([x]) >= 0") is None
    assert antipattern.abs_nonpositive("ABS([x]) <= 1") is None
    assert antipattern.abs_nonpositive("ABS([x]) = 0") is None


def test_zero_divisor_alternate_message_names_zero_not_one():
    msg = antipattern.zero_divisor("DIVIDE([x], 0, 5)") or ""
    assert "zero as a denominator" in msg
    assert "one as a denominator" not in msg


def test_literal_condition_renders_non_literal_surviving_branch():
    col = antipattern.literal_condition("IF(1 <> 2, [a], [b])") or ""
    qualified = antipattern.literal_condition("IF(1 <> 2, 'T'[a], [b])") or ""
    call = antipattern.literal_condition("IF(1 <> 2, SUM('T'[a]), [b])") or ""
    assert "([a])" in col and "the expression" not in col
    assert "('T'[a])" in qualified
    assert "(SUM('T'[a]))" in call


def test_countrows_values_message_names_the_written_function():
    values = antipattern.countrows_values("COUNTROWS(VALUES('T'[c]))") or ""
    distinct = antipattern.countrows_values("COUNTROWS(DISTINCT('T'[c]))") or ""
    assert "COUNTROWS(VALUES(col))" in values
    assert "COUNTROWS(DISTINCT(col))" in distinct


def test_not_comparison_flips_all_six_operators():
    for op, flipped in (
        ("=", "<>"), ("<>", "="), ("<", ">="),
        (">", "<="), ("<=", ">"), (">=", "<"),
    ):
        msg = antipattern.not_comparison(f"NOT([x] {op} [y])") or ""
        assert f"NOT(x {op} y) is x {flipped} y" in msg


def test_not_comparison_leaves_other_shapes_alone():
    assert antipattern.not_comparison("NOT([x])") is None
    assert antipattern.not_comparison("NOT(NOT([x]))") is None
    assert antipattern.not_comparison("NOT([x] IN {1, 2})") is None


def test_not_comparison_handles_bang_spelling():
    msg = antipattern.not_comparison("!([x] > 1)") or ""
    assert "!(x > y) is x <= y" in msg.replace("[x]", "x").replace("1", "y")


def test_not_constant_message_keeps_call_parentheses():
    for name, value in (("TRUE", "FALSE"), ("FALSE", "TRUE"), ("BLANK", "TRUE")):
        msg = antipattern.not_constant(f"NOT({name}())") or ""
        assert f"NOT({name}()) is {value}()" in msg
    assert "NOT(TRUE()) is FALSE()" in (antipattern.not_constant("!(TRUE())") or "")


def test_blank_addition_flags_both_operand_orders():
    for expr in ("BLANK() + [x]", "[x] + BLANK()", "BLANK() + BLANK()"):
        assert "additive identity" in (antipattern.blank_addition(expr) or "")


def test_blank_addition_leaves_other_blank_arithmetic_alone():
    assert antipattern.blank_addition("BLANK() - [x]") is None
    assert antipattern.blank_addition("[x] * BLANK()") is None
    assert antipattern.blank_addition("[x] + 0") is None


def test_isblank_constant_reason_matches_the_argument_shape():
    literal = antipattern.isblank_constant("ISBLANK(1)") or ""
    blank = antipattern.isblank_constant("ISBLANK(BLANK())") or ""
    assert "the argument is a literal" in literal
    assert "the argument is BLANK() itself" in blank
    assert "the argument is a literal" not in blank


def test_duplicate_boolean_operand_flags_duplicates_in_longer_chains():
    flag = antipattern.duplicate_boolean_operand
    assert flag("[a] && [b] && [a]")
    assert flag("[a] || [b] || [c] || [a]")
    assert flag("AND(AND([a], [b]), [a])")
    assert flag("OR([a], OR([b], [a]))")
    assert flag("[a] && ([b] && [a])")


def test_duplicate_boolean_operand_chain_exemptions():
    flag = antipattern.duplicate_boolean_operand
    assert flag("[a] && [b] && [c]") is None
    assert flag("[a] && [b] || [a]") is None
    assert flag("AND([a], [b])") is None
    assert flag("[a] && [b] || [c] && [d]") is None


def test_statistical_iterators_join_calculate_and_nesting_rules():
    for name in ("PRODUCTX", "MEDIANX", "GEOMEANX", "PERCENTILEX.INC", "PERCENTILEX.EXC",
                 "STDEVX.P", "STDEVX.S", "VARX.P", "VARX.S"):
        expr = f"{name}('T', CALCULATE([x]))"
        assert antipattern.calculate_inside_iterator(expr), name
        assert antipattern.nested_iterators(f"SUMX('T', {name}('T', [x]))"), name


def test_rankx_keeps_its_calculate_idiom_and_filter_rule_is_unchanged():
    assert antipattern.calculate_inside_iterator("RANKX(ALL('T'), CALCULATE([x]))") is None
    assert antipattern.filter_inside_aggregate("MEDIANX(FILTER('T', [a]), [b])") is None
    assert antipattern.filter_inside_aggregate("SUMX(FILTER('T', [a]), [b])")


def test_duplicate_minmax_flags_repeats_through_nested_calls():
    flag = antipattern.duplicate_minmax
    assert "nested in MAX" in (flag("MAX([x], MAX([x], [y]))") or "")
    assert "nested in MIN" in (flag("MIN([a], MIN([b], [a]))") or "")
    assert flag("MAX(MAX([a], [b]), MAX([c], [a]))")
    assert flag("MAX([x], MAX([y], MAX([z], [x])))")
    assert "(x, x) returns x" in (flag("MAX([x], [x])") or "")


def test_duplicate_minmax_chain_exemptions():
    flag = antipattern.duplicate_minmax
    assert flag("MAX([x], MAX([y], [z]))") is None
    assert flag("MAX([x], MIN([x], [y]))") is None
    assert flag("MAX([x], MAX([y]))") is None
    assert flag("SUM(MAX([x], [y]))") is None


def test_divide_blank_alternate_flags_the_default_alternate():
    msg = antipattern.divide_blank_alternate("DIVIDE([a], [b], BLANK())") or ""
    assert "DIVIDE(x, y)" in msg
    assert antipattern.divide_blank_alternate("divide([a], [b], blank())")


def test_divide_blank_alternate_silent_shapes():
    flag = antipattern.divide_blank_alternate
    assert flag("DIVIDE([a], [b])") is None
    assert flag("DIVIDE([a], [b], 0)") is None
    assert flag("DIVIDE([a], 0, BLANK())") is None
    assert flag("DIVIDE([a], 1, BLANK())") is None
    assert flag("DIVIDE([a], -1, BLANK())") is None


def test_switch_true_single_case_flags_both_arities():
    flag = antipattern.switch_true_single_case
    assert "IF(cond, a, b)" in (flag("SWITCH(TRUE(), [x] > 0, 1, 0)") or "")
    assert flag("SWITCH(TRUE(), ISBLANK([x]), 1)")
    assert flag("switch(true(), [a] && [b], 1, 2)")


def test_switch_true_single_case_silent_shapes():
    flag = antipattern.switch_true_single_case
    assert flag("SWITCH(TRUE(), [x] > 0, 1, [x] < 0, -1, 0)") is None
    assert flag("SWITCH([x], 1, 2, 3)") is None
    assert flag("SWITCH(TRUE(), TRUE(), 1, 2)") is None
    assert flag("SWITCH(TRUE(), 1, 2, 3)") is None
    assert flag("SWITCH(TRUE())") is None


def test_literal_function_names_match_in_any_case():
    assert antipattern.blank_comparison("Blank() = [x]") is not None
    assert antipattern.blank_comparison("[x] = Blank()") is not None
    assert antipattern.bare_all_table("CALCULATE([x], All('T'))") is not None
    assert antipattern.switch_missing_default("Switch([a], 1, 2)") is not None


def test_raw_division_treats_signed_literal_denominators_as_constants():
    flag = antipattern.raw_division
    assert flag("[a] / -2") is None
    assert flag("[a] / +2") is None
    assert flag("[a] / -2.5") is None
    assert flag("[a] / -[b]") is not None
    assert flag("[a] / [b]") is not None


def test_regex_rules_ignore_text_inside_literals_and_comments():
    assert antipattern.earlier_var('IF([a], "use EARLIER(x)", 1)') is None
    assert antipattern.earlier_var("[a] // EARLIER(x)") is None
    assert antipattern.earlier_var("SUM('EARLIER('[c])") is None
    pair = 'IF(HASONEVALUE(T[k]), "VALUES(x)", 1)'
    assert antipattern.values_with_hasonevalue(pair) is None
    other = 'IF([HASONEVALUE(x)], VALUES(T[k]), 1)'
    assert antipattern.values_with_hasonevalue(other) is None
    quoted = 'SUMX(1, "CALCULATE(ALL(T))")'
    assert antipattern.all_first_argument(quoted) is None
    assert antipattern.lowercase_function("// foo(x)\nSUM([a])") is None
    assert antipattern.lowercase_function("/* foo(x) */ SUM([a])") is None
    assert antipattern.lowercase_function("SUM([a]) -- foo(x)") is None
    assert antipattern.lowercase_function('SUM("// foo(x)")') is None
    assert antipattern.lowercase_function("sum([a])") is not None


def test_all_first_argument_needs_an_iterator_or_calculate_not_any_x_suffix():
    flag = antipattern.all_first_argument
    assert flag("MAX(ALL(T[c]))") is None
    assert flag("MIN(ALL(T[c]), 1)") is None
    assert flag("CALCULATE(ALL(T[c]))") is not None
    assert flag("RANKX(ALL(T), [m])") is not None
    assert flag("PERCENTILEX.INC(ALL(T), [m], 0.5)") is not None
    assert flag("sumx(ALL('Sales'), [Amount])") is not None


def test_unused_variable_counts_a_table_variable_used_as_a_column_qualifier():
    flag = antipattern.unused_variable
    assert flag("VAR v = SUMMARIZE(T, T[a]) RETURN MAX(v[a])") is None
    assert flag("VAR v = T VAR w = MAX(v[a]) RETURN w") is None
    assert flag("VAR v = T RETURN MAX(Other[a])") is not None
    assert flag("VAR v = T RETURN MAX('v'[a])") is not None  # a quoted name is a real table


def test_single_column_iterator_flags_unquoted_table_names():
    flag = antipattern.single_column_iterator
    assert flag("SUMX(Sales, Sales[Amount])") is not None
    assert flag("AVERAGEX('Sales', Sales[Amount])") is not None
    assert flag("SUMX(Sales, Other[Amount])") is None
    assert flag("VAR v = FILTER(T, T[a] > 1) RETURN SUMX(v, v[a])") is None
