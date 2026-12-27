"""Tests for the dxa CLI."""

import io
import json
from pathlib import Path

import pytest

import aibi_dax
from aibi_dax.antipattern import ALL_RULES
from aibi_dax.cli import main

MODEL = {
    "tables": [
        {"name": "Sales", "measures": [
            {"name": "Bad", "expression": "SUMX('Sales', CALCULATE([Amount]))"},
            {"name": "Good", "expression": "SUM('Sales'[Amount])"},
        ]},
    ],
}


@pytest.fixture()
def model_path(tmp_path):
    p = tmp_path / "model.json"
    p.write_text(json.dumps(MODEL), encoding="utf-8")
    return str(p)


def test_version():
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0


def test_metrics_human_and_json(capsys):
    assert main(["metrics", "SUM('Sales'[Amount])"]) == 0
    plain = capsys.readouterr().out
    assert "functions" in plain and "weight" in plain

    assert main(["metrics", "SUM('Sales'[Amount])", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["metrics"]["functions"] == 1


def test_rank_orders_measures(model_path, capsys):
    assert main(["rank", model_path, "--top", "2"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert "Sales.Bad" in lines[0]
    assert len(lines) == 2


def test_rank_json_payload(model_path, capsys):
    assert main(["rank", model_path, "--top", "2", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0] == {"table": "Sales", "name": "Bad", "weight": payload[0]["weight"]}
    assert payload[0]["weight"] > payload[1]["weight"]


def test_rank_table_filter(tmp_path, capsys):
    other = dict(MODEL)
    other["tables"] = MODEL["tables"] + [
        {"name": "Other", "measures": [
            {"name": "Heavy", "expression": "SUMX('S', AVERAGEX('S', CALCULATE([x])))"},
        ]},
    ]
    p2 = tmp_path / "two.json"
    p2.write_text(json.dumps(other), encoding="utf-8")

    assert main(["rank", str(p2), "--table", "Other"]) == 0
    out = capsys.readouterr().out
    assert "Other.Heavy" in out and "Sales" not in out

    assert main(["rank", str(p2), "--table", "Nope"]) == 2
    assert "unknown table Nope" in capsys.readouterr().err


def test_lint_model_json_and_clean_exit(model_path, capsys, tmp_path):
    assert main(["lint-model", model_path, "--json"]) == 1
    found = json.loads(capsys.readouterr().out)
    assert set(found) == {"Sales.Bad"}
    assert isinstance(found["Sales.Bad"], list)


def test_lint_model_table_filter(model_path, tmp_path, capsys):
    other = dict(MODEL)
    other["tables"] = MODEL["tables"] + [
        {"name": "Other", "measures": [
            {"name": "Worse", "expression": "SUMX('Sales', CALCULATE([Amount]))"},
        ]},
    ]
    p2 = tmp_path / "two.json"
    p2.write_text(json.dumps(other), encoding="utf-8")

    assert main(["lint-model", str(p2), "--table", "Other"]) == 1
    out = capsys.readouterr().out
    assert "Other.Worse:" in out and "Sales.Bad" not in out

    assert main(["lint-model", str(p2), "--table", "Nope"]) == 2
    assert "unknown table Nope" in capsys.readouterr().err


def test_lint_model_rule_filter(model_path, capsys):
    assert main(["lint-model", model_path, "--rule", "calculate_inside_iterator"]) == 1
    out = capsys.readouterr().out
    assert "Sales.Bad:" in out and "CALCULATE inside" in out

    assert main(["lint-model", model_path, "--rule", "raw_division"]) == 0
    assert "model is clean" in capsys.readouterr().out

    assert main(["lint-model", model_path, "--rule", "single_column_iterator"]) == 0
    assert "model is clean" in capsys.readouterr().out

    assert main(["lint-model", model_path, "--rule", "no_such_rule"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_lint_clean_and_dirty(capsys):
    assert main(["lint", "SUM('Sales'[Amount])"]) == 0
    assert "no findings" in capsys.readouterr().out
    assert main(["lint", "SUMX('Sales', CALCULATE([Amount]))"]) == 1
    assert "CALCULATE" in capsys.readouterr().out


def test_lint_json_dirty_and_clean(capsys):
    assert main(["lint", "SUMX('Sales', CALCULATE([Amount]))", "--json"]) == 1
    findings = json.loads(capsys.readouterr().out)
    assert isinstance(findings, list) and any("CALCULATE" in m for m in findings)
    assert main(["lint", "SUM('Sales'[Amount])", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_parse_tree_output(capsys):
    assert main(["parse", "1 + [A]", "--tree"]) == 0
    assert capsys.readouterr().out == (
        "Binary op='+'\n"
        "  left:\n"
        "    Literal text='1'\n"
        "  right:\n"
        "    ColumnRef name='A'\n"
    )


def test_lint_rule_filter(capsys):
    assert main(["lint", "SUMX('Sales', CALCULATE([Amount]))", "--rule", "too_many_ifs"]) == 0
    assert "no findings" in capsys.readouterr().out

    assert main(["lint", "SUMX('Sales', CALCULATE([Amount]))", "--rule", "nested_iterators"]) == 0

    assert main(["lint", "SUMX('Sales', CALCULATE([Amount]))", "--rule", "calculate_inside_iterator"]) == 1
    assert "CALCULATE inside" in capsys.readouterr().out

    assert main(["lint", "[x]", "--rule", "nope"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_lint_list_rules(capsys):
    assert main(["lint", "--list-rules"]) == 0
    out = capsys.readouterr().out
    lines = out.strip().splitlines()
    assert len(lines) == 82
    assert lines[0].startswith("calculate_inside_iterator")
    assert any("single_column_iterator" in l for l in lines)
    assert any("abs_negative_comparison" in l for l in lines)
    assert any("if_true_false_branches" in l for l in lines)
    assert any("nested_calculate" in l for l in lines)
    assert any("countrows_values" in l for l in lines)
    assert any("if_isblank_coalesce" in l for l in lines)
    assert any("summarize_extra_column" in l for l in lines)
    assert any("if_iserror_iferror" in l for l in lines)
    assert any("and_in_calculate" in l for l in lines)
    assert any("unused_variable" in l for l in lines)
    assert any("countrows_zero" in l for l in lines)
    assert any("double_negation" in l for l in lines)
    assert any("true_comparison" in l for l in lines)
    assert any("distinctcount_values" in l for l in lines)
    assert any("if_same_branches" in l for l in lines)
    assert any("sumx_constant" in l for l in lines)
    assert any("blank_not_equal" in l for l in lines)
    assert any("trim_nested" in l for l in lines)
    assert any("filter_true" in l for l in lines)
    assert any("identity_arithmetic" in l for l in lines)
    assert any("idempotent_nested" in l for l in lines)
    assert any("countx_constant" in l for l in lines)
    assert any("power_identity" in l for l in lines)
    assert any("absorbed_boolean" in l for l in lines)
    assert any("coalesce_trailing_blank" in l for l in lines)
    assert any("nested_same_predicate" in l for l in lines)
    assert any("constant_condition" in l for l in lines)
    assert any("duplicate_coalesce" in l for l in lines)
    assert any("duplicate_boolean_operand" in l for l in lines)
    assert any("indicator_sum" in l for l in lines)
    assert any("countrows_false_filter" in l for l in lines)
    assert any("if_switch" in l for l in lines)
    assert any("selectedvalue_blank_default" in l for l in lines)
    assert any("not_constant" in l for l in lines)
    assert any("duplicate_minmax" in l for l in lines)
    assert any("trivial_var" in l for l in lines)
    assert any("self_subtraction" in l for l in lines)
    assert any("self_comparison" in l for l in lines)
    assert any("zero_divisor" in l for l in lines)
    assert any("complementary_logic" in l for l in lines)
    assert any("nested_negated_predicate" in l for l in lines)
    assert any("divide_by_one" in l for l in lines)
    assert any("repeated_round" in l for l in lines)
    assert any("concatenate_two_args" in l for l in lines)
    assert any("empty_in" in l for l in lines)
    assert any("literal_condition" in l for l in lines)
    assert any("coalesce_leading_blank" in l for l in lines)
    assert any("switch_constant_first_case" in l for l in lines)
    assert any("coalesce_unreachable_after_blank" in l for l in lines)
    assert any("redundant_distinct" in l for l in lines)
    assert any("isblank_constant" in l for l in lines)
    assert any("duplicate_switch_case" in l for l in lines)
    assert any("countrows_at_least_one" in l for l in lines)
    assert any("single_column_iterator_bare" in l for l in lines)
    assert any("negated_multiplication" in l for l in lines)
    assert any("self_call_comparison" in l for l in lines)
    assert any("nested_isblank" in l for l in lines)
    assert any("abs_zero_comparison" in l for l in lines)
    assert any("blank_in_minmax" in l for l in lines)
    assert any("if_repeats_condition" in l for l in lines)
    assert any("if_always_blank" in l for l in lines)
    assert any("sumx_add_zero" in l for l in lines)
    # every documented rule keeps its name column aligned
    assert all(len(l.split(maxsplit=1)[0]) <= 36 for l in lines)


def test_lint_without_expression_errors():
    assert main(["lint"]) == 2


def test_explain_prints_full_docstring(capsys):
    assert main(["explain", "single_column_iterator"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("single_column_iterator\n----------------------\n")
    assert "plain aggregate in disguise" in out

    assert main(["explain", "nope"]) == 2
    err = capsys.readouterr().err
    assert "unknown rule nope" in err and "abs_negative_comparison" in err


def test_lint_model_exit_codes(model_path, capsys):
    assert main(["lint-model", model_path]) == 1
    assert "Sales.Bad:" in capsys.readouterr().out


def test_parse_tree_as_json(capsys):
    assert main(["parse", "1 + [A]", "--json"]) == 0
    tree = json.loads(capsys.readouterr().out)
    assert tree["type"] == "Binary" and tree["op"] == "+"
    assert tree["left"] == {"type": "Literal", "text": "1"}
    assert tree["right"] == {"type": "ColumnRef", "name": "A"}


def test_parse_json_types_calls_and_lists(capsys):
    assert main(["parse", "F({1}, 'T'[c])", "--json"]) == 0
    tree = json.loads(capsys.readouterr().out)
    assert tree["type"] == "Call" and tree["name"] == "F"
    assert [a["type"] for a in tree["args"]] == ["List", "QualifiedColumn"]
    assert tree["args"][0]["items"] == [{"type": "Literal", "text": "1"}]


def test_parse_error_is_exit_two(capsys):
    assert main(["parse", "1 +"]) == 2
    assert "error" in capsys.readouterr().err.lower()


def test_lint_model_summary_counts_by_rule(model_path, capsys):
    assert main(["lint-model", model_path, "--summary"]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == ["    1  calculate_inside_iterator"]

    assert main(["lint-model", model_path, "--summary", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {"calculate_inside_iterator": 1}


def test_lint_model_summary_respects_filters(model_path, capsys):
    assert main(["lint-model", model_path, "--summary", "--rule", "calculate_inside_iterator"]) == 1
    assert "calculate_inside_iterator" in capsys.readouterr().out

    assert main(["lint-model", model_path, "--summary", "--rule", "raw_division"]) == 0
    assert "model is clean" in capsys.readouterr().out

    assert main(["lint-model", model_path, "--summary", "--table", "Nope"]) == 2
    assert "unknown table Nope" in capsys.readouterr().err


def test_lint_reads_a_multiline_measure_from_a_file(tmp_path, capsys):
    measure = (
        "VAR total = SUM('Sales'[Amount])\n"
        "RETURN\n"
        "    IF(total > 0, total / [Count], BLANK())\n"
    )
    p = tmp_path / "measure.dax"
    p.write_text(measure, encoding="utf-8")

    assert main(["lint", "--file", str(p)]) == 1
    out = capsys.readouterr().out
    assert "raw division" in out.lower() or "/" in out

    assert main(["lint", "--file", str(p), "--rule", "raw_division"]) == 1
    assert capsys.readouterr().out.startswith("- ")

    assert main(["lint", "--file", str(p), "--json"]) == 1
    assert isinstance(json.loads(capsys.readouterr().out), list)


def test_lint_file_usage_errors(tmp_path, capsys):
    p = tmp_path / "m.dax"
    p.write_text("SUM('Sales'[Amount])", encoding="utf-8")

    assert main(["lint", "SUM([x])", "--file", str(p)]) == 2
    assert "not both" in capsys.readouterr().err

    assert main(["lint", "--file", str(tmp_path / "missing.dax")]) == 2
    assert "cannot read" in capsys.readouterr().err

    assert main(["lint"]) == 2
    assert "--file PATH" in capsys.readouterr().err


def test_lint_file_clean_measure_exits_zero(tmp_path, capsys):
    p = tmp_path / "clean.dax"
    p.write_text("SUM('Sales'[Amount])\n", encoding="utf-8")

    assert main(["lint", "--file", str(p)]) == 0
    assert "no findings" in capsys.readouterr().out


def test_metrics_and_parse_read_from_a_file(tmp_path, capsys):
    p = tmp_path / "measure.dax"
    p.write_text("VAR t = SUM('Sales'[Amount])\nRETURN t / [Count]\n", encoding="utf-8")

    assert main(["metrics", "--file", str(p)]) == 0
    out = capsys.readouterr().out
    assert "weight" in out and "functions" in out

    assert main(["metrics", "--file", str(p), "--json"]) == 0
    assert "weight" in json.loads(capsys.readouterr().out)

    assert main(["parse", "--file", str(p), "--tree"]) == 0
    tree = capsys.readouterr().out
    assert "Var name=" in tree or "Binary op='/' " in tree


def test_expression_resolver_errors_are_identical_across_commands(tmp_path, capsys):
    p = tmp_path / "m.dax"
    p.write_text("SUM([x])", encoding="utf-8")
    for command in ("metrics", "parse", "lint"):
        assert main([command, "SUM([x])", "--file", str(p)]) == 2
        assert "not both" in capsys.readouterr().err

        assert main([command, "--file", str(tmp_path / "gone.dax")]) == 2
        assert "cannot read" in capsys.readouterr().err

        assert main([command]) == 2
        assert f"{command} needs an expression" in capsys.readouterr().err


def test_lint_list_rules_json_is_tooling_friendly(capsys):
    assert main(["lint", "--list-rules", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert isinstance(payload, list) and len(payload) == 82
    assert payload[0]["name"] == "calculate_inside_iterator"
    assert all(set(entry) == {"name", "summary"} for entry in payload)
    assert all(entry["summary"] for entry in payload)
    names = [entry["name"] for entry in payload]
    assert len(names) == len(set(names))


def test_lint_json_without_list_rules_still_reports_findings(capsys):
    assert main(["lint", "SUMX('Sales', CALCULATE([Amount]))", "--json"]) == 1
    assert isinstance(json.loads(capsys.readouterr().out), list)


def test_explain_is_case_and_whitespace_tolerant(capsys):
    assert main(["explain", "single_column_iterator"]) == 0
    canonical = capsys.readouterr().out

    assert main(["explain", "Single_Column_Iterator"]) == 0
    assert capsys.readouterr().out == canonical

    assert main(["explain", "  RAW_DIVISION  "]) == 0
    out = capsys.readouterr().out
    assert out.startswith("raw_division\n------------\n")

    assert main(["explain", "not_a_rule"]) == 2
    assert "unknown rule not_a_rule" in capsys.readouterr().err


def test_file_dash_reads_stdin(monkeypatch, capsys):
    for command, expected in [
        ("lint", "no findings"),
        ("metrics", "weight"),
        ("parse", "Call(name='SUM'"),
    ]:
        monkeypatch.setattr("sys.stdin", io.StringIO("SUM('Sales'[Amount])\n"))
        assert main([command, "--file", "-"]) == 0
        assert expected in capsys.readouterr().out


def test_file_dash_still_rejects_two_sources(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("SUM([x])"))
    assert main(["lint", "SUM([x])", "--file", "-"]) == 2
    assert "not both" in capsys.readouterr().err


def test_rank_min_weight_filters_before_top(model_path, capsys):
    assert main(["rank", model_path, "--min-weight", "40"]) == 0
    out = capsys.readouterr().out.strip()
    assert "Sales.Bad" in out and "Sales.Good" not in out

    # --top applies to the filtered set, not before the filter
    assert main(["rank", model_path, "--min-weight", "40", "--top", "1"]) == 0
    assert capsys.readouterr().out.strip().count("\n") == 0

    assert main(["rank", model_path, "--min-weight", "13", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in payload] == ["Bad", "Good"]

    assert main(["rank", model_path, "--min-weight", "999"]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_blank_expression_is_rejected_by_every_expression_command(monkeypatch, capsys):
    for command in ("lint", "metrics", "parse"):
        assert main([command, ""]) == 2
        err = capsys.readouterr().err
        assert f"{command} got an empty expression" in err

        assert main([command, "   \n\t "]) == 2
        assert "empty expression" in capsys.readouterr().err


def test_blank_file_or_stdin_is_rejected_with_its_source(monkeypatch, tmp_path, capsys):
    blank = tmp_path / "blank.dax"
    blank.write_text(" \n\n", encoding="utf-8")

    assert main(["lint", "--file", str(blank)]) == 2
    err = capsys.readouterr().err
    assert "empty expression" in err and str(blank) in err

    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["metrics", "--file", "-"]) == 2
    err = capsys.readouterr().err
    assert "empty expression from stdin" in err


def test_explain_json_matches_the_list_rules_inventory(capsys):
    assert main(["explain", "Raw_Division", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"name", "summary", "doc"}
    assert payload["name"] == "raw_division"
    assert payload["doc"].startswith("/ without DIVIDE(")
    assert "raw_division\n" not in payload["doc"]

    assert main(["lint", "--list-rules", "--json"]) == 0
    inventory = {row["name"]: row["summary"] for row in json.loads(capsys.readouterr().out)}
    assert payload["summary"] == inventory["raw_division"]

    assert main(["explain", "nope", "--json"]) == 2
    assert "unknown rule nope" in capsys.readouterr().err


def test_model_loader_errors_are_one_line_not_tracebacks(tmp_path, capsys):
    missing = str(tmp_path / "nope.json")
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")
    array = tmp_path / "array.json"
    array.write_text("[1, 2, 3]", encoding="utf-8")

    for command in ("rank", "lint-model"):
        for path, needle in [
            (missing, "cannot read"),
            (str(broken), "is not valid JSON"),
            (str(array), "is not a model dump"),
        ]:
            assert main([command, path]) == 2
            err = capsys.readouterr().err
            assert needle in err
            assert "Traceback" not in err
            assert err.startswith("dxa: ") and err.endswith("\n")

    # a valid model still uses the conventional 0/1 codes
    good = tmp_path / "good.json"
    good.write_text(json.dumps(MODEL), encoding="utf-8")
    assert main(["rank", str(good)]) == 0
    assert main(["lint-model", str(good)]) == 1
    capsys.readouterr()


def test_model_commands_read_the_dump_from_stdin(monkeypatch, capsys):
    dump = json.dumps(MODEL)

    monkeypatch.setattr("sys.stdin", io.StringIO(dump))
    assert main(["lint-model", "-"]) == 1
    assert "Sales.Bad" in capsys.readouterr().out

    monkeypatch.setattr("sys.stdin", io.StringIO(dump))
    assert main(["rank", "-", "--top", "1", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["name"] == "Bad"

    monkeypatch.setattr("sys.stdin", io.StringIO(dump))
    assert main(["lint-model", "-", "--summary", "--table", "Sales"]) == 1
    assert "calculate_inside_iterator" in capsys.readouterr().out


def test_stdin_model_errors_name_stdin_not_a_path(monkeypatch, capsys):
    for text, needle in [
        ("", "stdin is not valid JSON"),
        ("not json", "stdin is not valid JSON"),
        ("[1, 2]", "stdin is not a model dump"),
    ]:
        monkeypatch.setattr("sys.stdin", io.StringIO(text))
        assert main(["lint-model", "-"]) == 2
        err = capsys.readouterr().err
        assert needle in err and "Traceback" not in err

    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(MODEL)))
    assert main(["rank", "-", "--min-weight", "999"]) == 0
    assert capsys.readouterr().out.strip() == ""


def test_rule_flag_is_repeatable(capsys):
    expr = "IF([a], 1, IF([b], 2, IF([c], 3, [D]/[E])))"

    # the union of two rules, each firing once
    assert main(["lint", expr, "--rule", "too_many_ifs", "--rule", "raw_division"]) == 1
    out = capsys.readouterr().out
    assert "nested IF" in out and "DIVIDE" in out

    # a repeated name runs that rule once
    assert main(["lint", expr, "--rule", "raw_division", "--rule", "raw_division"]) == 1
    assert capsys.readouterr().out.count("DIVIDE") == 1

    # a single name behaves exactly as before
    assert main(["lint", expr, "--rule", "raw_division"]) == 1
    assert "DIVIDE" in capsys.readouterr().out and "nested IF" not in capsys.readouterr().out


def test_unknown_rule_anywhere_in_the_list_exits_2_before_output(capsys):
    expr = "IF([a], 1, IF([b], 2, IF([c], 3, [D]/[E])))"

    assert main(["lint", expr, "--rule", "raw_division", "--rule", "nope"]) == 2
    err = capsys.readouterr().err
    assert "unknown rule nope" in err and "calculate_inside_iterator" in err
    assert capsys.readouterr().out == ""

    assert main(["lint-model", "unused.json", "--rule", "nope", "--rule", "also_bad"]) == 2
    err = capsys.readouterr().err
    assert "unknown rule nope, also_bad" in err
    assert capsys.readouterr().out == ""


def test_lint_model_rule_flag_is_repeatable(model_path, capsys):
    assert main(["lint-model", model_path, "--rule", "calculate_inside_iterator",
                 "--rule", "raw_division"]) == 1
    assert "Sales.Bad:" in capsys.readouterr().out

    assert main(["lint-model", model_path, "--summary", "--rule", "raw_division",
                 "--rule", "single_column_iterator"]) == 0
    assert "model is clean" in capsys.readouterr().out


def test_metrics_multiple_expressions_print_one_block_each(capsys):
    assert main(["metrics", "SUM('Sales'[Amount])", "SUMX('S', CALCULATE([A]))"]) == 0
    out = capsys.readouterr().out
    blocks = [b for b in out.split("\n\n") if b.strip()]
    assert len(blocks) == 2
    assert blocks[0].startswith("expr: SUM('Sales'[Amount])\n")
    assert blocks[1].startswith("expr: SUMX('S', CALCULATE([A]))\n")
    assert out.count("weight") == 2
    assert "iterators   1" in blocks[1]


def test_metrics_single_expression_has_no_header(capsys):
    """One expression stays byte-identical to the pre-multi output."""
    assert main(["metrics", "SUM('Sales'[Amount])"]) == 0
    out = capsys.readouterr().out
    assert not out.startswith("expr:")
    assert "expr:" not in out
    assert out.startswith("tokens")


def test_metrics_multiple_expressions_json_lists_them_in_order(capsys):
    assert main(["metrics", "SUM('S'[A])", "SUMX('S', [A])", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    results = payload["results"]
    assert [r["expr"] for r in results] == ["SUM('S'[A])", "SUMX('S', [A])"]
    assert results[0]["metrics"]["functions"] == 1
    assert results[1]["metrics"]["iterators"] == 1
    assert results[0]["weight"] == 13
    assert results[1]["weight"] == 34
    assert all("metrics" in r and "weight" in r for r in results)


def test_metrics_single_expression_json_stays_the_old_object(capsys):
    assert main(["metrics", "SUM('S'[A])", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"metrics", "weight"}
    assert "results" not in payload


def test_metrics_file_plus_positional_is_rejected(tmp_path, capsys):
    p = tmp_path / "m.dax"
    p.write_text("SUM('S'[A])", encoding="utf-8")
    assert main(["metrics", "--file", str(p), "SUM([x])"]) == 2
    assert "not both" in capsys.readouterr().err
    assert capsys.readouterr().out == ""


def test_metrics_empty_positional_in_a_multi_run_prints_nothing(capsys):
    """All positionals are validated before any block is emitted."""
    assert main(["metrics", "SUM('S'[A])", ""]) == 2
    err = capsys.readouterr()
    assert err.out == ""
    assert "empty expression" in err.err


def test_table_filter_matches_case_insensitively(tmp_path, capsys):
    other = dict(MODEL)
    other["tables"] = MODEL["tables"] + [
        {"name": "Other", "measures": [
            {"name": "Heavy", "expression": "SUMX('S', AVERAGEX('S', CALCULATE([x])))"},
        ]},
    ]
    p2 = tmp_path / "two.json"
    p2.write_text(json.dumps(other), encoding="utf-8")

    assert main(["rank", str(p2), "--table", "other"]) == 0
    out = capsys.readouterr().out
    assert "Other.Heavy" in out and "Sales" not in out

    assert main(["lint-model", str(p2), "--table", "sales"]) == 1
    out = capsys.readouterr().out
    assert "Sales.Bad:" in out and "Other" not in out

    assert main(["lint-model", str(p2), "--table", "OTHER"]) == 1
    out = capsys.readouterr().out
    assert "Other.Heavy:" in out and "Sales" not in out


def test_table_filter_never_selects_a_nameless_table(tmp_path, capsys):
    """A non-string name can't be selected by any spelling — even '?'."""
    nameless = {"tables": [{"measures": [
        {"name": "M", "expression": "SUMX('S', CALCULATE([x]))"},
    ]}]}
    p = tmp_path / "noname.json"
    p.write_text(json.dumps(nameless), encoding="utf-8")

    for spelling in ("none", "None", "?", ""):
        assert main(["rank", str(p), "--table", spelling]) == 2
        assert "unknown table" in capsys.readouterr().err, spelling

    # unfiltered, the nameless table still ranks (rendered as "?")
    assert main(["rank", str(p), "--top", "1"]) == 0
    assert "?" in capsys.readouterr().out


def test_explain_without_argument_lists_the_inventory(capsys):
    """`dxa explain` alone prints the rule list instead of an argparse error."""
    assert main(["explain"]) == 0
    inventory = capsys.readouterr().out.strip().splitlines()
    assert main(["lint", "--list-rules"]) == 0
    listed = capsys.readouterr().out.strip().splitlines()
    assert inventory[: len(listed)] == listed  # same name + summary lines
    assert len(inventory) == len(listed) + 2  # blank line + hint
    assert inventory[-1].startswith("run `dxa explain RULE`")
    assert all(line.startswith("  ") is False for line in inventory[: len(listed)])


def test_explain_without_argument_json_matches_list_rules(capsys):
    assert main(["explain", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert main(["lint", "--list-rules", "--json"]) == 0
    assert payload == json.loads(capsys.readouterr().out)
    assert len(payload) == 82
    assert all({"name", "summary"} == set(item) for item in payload)


def test_metrics_top_keeps_heaviest_first(capsys):
    """--top N keeps the N heaviest expressions, reported heaviest-first."""
    exprs = ["SUM([x])", "SUMX('T', [a] / [b])", "IF(1, 2, 3)"]  # weights 12, 36, 16
    assert main(["metrics", *exprs, "--top", "2"]) == 0
    out = capsys.readouterr().out
    blocks = [b for b in out.strip().split("\n\n") if b.startswith("expr:")]
    assert [b.splitlines()[0] for b in blocks] == [
        "expr: SUMX('T', [a] / [b])",
        "expr: IF(1, 2, 3)",
    ]
    assert blocks[0].splitlines()[-1].split()[-1] == "36"
    assert blocks[1].splitlines()[-1].split()[-1] == "16"


def test_metrics_top_one_still_reports_as_a_multi_run(capsys):
    """Several expressions given → {"results": ...} even when one survives."""
    assert main(["metrics", "SUM([x])", "IF(1, 2, 3)", "--top", "1", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"results"}
    assert [r["expr"] for r in payload["results"]] == ["IF(1, 2, 3)"]


def test_metrics_top_larger_than_count_keeps_all(capsys):
    assert main(["metrics", "SUM([x])", "IF(1, 2, 3)", "--top", "10"]) == 0
    out = capsys.readouterr().out
    assert out.count("expr:") == 2
    assert out.index("IF(1, 2, 3)") < out.index("SUM([x])")  # still heaviest-first


def test_metrics_top_ties_keep_argument_order(capsys):
    """The sort is stable: equal weights stay in the order given."""
    assert main(["metrics", "SUM([x])", "SUM([y])", "--top", "1"]) == 0
    assert "SUM([x])" in capsys.readouterr().out


def test_metrics_top_below_one_exits_two(capsys):
    assert main(["metrics", "SUM([x])", "--top", "0"]) == 2
    assert "--top must be at least 1" in capsys.readouterr().err
    # the argument error precedes expression resolution entirely
    assert main(["metrics", "--top", "-1"]) == 2


def test_metrics_top_single_expression_shape_is_unchanged(capsys):
    """One expression (with or without --file) keeps the one-object payload."""
    assert main(["metrics", "SUM([x])", "--top", "3"]) == 0
    plain = capsys.readouterr().out
    assert plain.startswith("tokens")
    assert main(["metrics", "SUM([x])", "--top", "3", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"metrics", "weight"}


def test_lint_sarif_emits_valid_document(capsys):
    assert main(["lint", "SUM([x] / [y])", "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["$schema"].endswith("sarif-2.1.0.json")
    assert doc["version"] == "2.1.0"
    run = doc["runs"][0]
    assert run["tool"]["driver"]["name"] == "aibi-dax"
    assert run["tool"]["driver"]["version"] == aibi_dax.__version__
    assert len(run["tool"]["driver"]["rules"]) == len(ALL_RULES)
    assert [r["ruleId"] for r in run["results"]] == ["raw_division"]
    assert run["results"][0]["level"] == "warning"


def test_lint_sarif_clean_expression_has_no_results_but_exits_zero(capsys):
    assert main(["lint", "SUM([x])", "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["runs"][0]["results"] == []


def test_lint_sarif_respects_the_rule_filter(capsys):
    assert main(["lint", "SUM([x] / [y])", "--rule", "unused_variable", "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["runs"][0]["results"] == []
    rule_ids = [r["id"] for r in doc["runs"][0]["tool"]["driver"]["rules"]]
    assert rule_ids == ["unused_variable"]


def test_lint_sarif_conflicts_with_json(capsys):
    assert main(["lint", "SUM([x])", "--sarif", "--json"]) == 2
    assert "mutually exclusive" in capsys.readouterr().err


_MODEL = (
    '{"tables": [{"name": "Sales", "measures": ['
    '{"name": "Iterator Calc", "expression": "SUMX(\'Sales\', CALCULATE([Amount]))"},'
    '{"name": "Clean Total", "expression": "SUM(\'Sales\'[Amount])"}'
    ']}]}'
)


def _write_model(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    return path


def test_lint_model_sarif_emits_valid_document(tmp_path, capsys):
    path = _write_model(tmp_path / "model.json", _MODEL)
    assert main(["lint-model", str(path), "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    run = doc["runs"][0]
    assert run["tool"]["driver"]["name"] == "aibi-dax"
    assert run["tool"]["driver"]["version"] == aibi_dax.__version__
    assert len(run["tool"]["driver"]["rules"]) == len(ALL_RULES)
    results = run["results"]
    rule_ids = [r["ruleId"] for r in results]
    assert "calculate_inside_iterator" in rule_ids
    assert rule_ids.count("calculate_inside_iterator") == 1
    loc = results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert loc.endswith("#/tables/0/measures/0")


def test_lint_model_sarif_clean_model_exits_zero(tmp_path, capsys):
    path = _write_model(
        tmp_path / "clean.json",
        '{"tables": [{"name": "T", "measures": [{"name": "OK", "expression": "SUM([x])"}]}]}',
    )
    assert main(["lint-model", str(path), "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["runs"][0]["results"] == []


def test_lint_model_sarif_conflicts_with_json_and_summary(tmp_path, capsys):
    path = _write_model(tmp_path / "model.json", _MODEL)
    assert main(["lint-model", str(path), "--sarif", "--json"]) == 2
    assert "mutually exclusive" in capsys.readouterr().err
    assert main(["lint-model", str(path), "--sarif", "--summary"]) == 2
    assert "mutually exclusive" in capsys.readouterr().err


def test_lint_model_sarif_table_filter_and_rule_filter(tmp_path, capsys):
    path = _write_model(tmp_path / "model.json", _MODEL)
    assert main(["lint-model", str(path), "--sarif", "--rule", "raw_division"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["runs"][0]["results"] == []
    rule_ids = [r["id"] for r in doc["runs"][0]["tool"]["driver"]["rules"]]
    assert rule_ids == ["raw_division"]
    assert main(["lint-model", str(path), "--sarif", "--table", "CALENDAR"]) == 2
    assert "unknown table CALENDAR" in capsys.readouterr().err


def test_exclude_rule_filters_findings(capsys):
    expr = "[a] / [b] + [x] = BLANK()"
    assert main(["lint", expr, "--exclude-rule", "raw_division"]) == 1
    assert "DIVIDE" not in capsys.readouterr().out
    # the other rule still fires
    assert main(["lint", expr, "--exclude-rule", "blank_comparison"]) == 1
    out = capsys.readouterr().out
    assert "DIVIDE" in out
    assert "ISBLANK" not in out
    # exclusions win over --rule
    assert main(["lint", expr, "--rule", "raw_division",
                 "--exclude-rule", "raw_division"]) == 0
    assert capsys.readouterr().out.strip() == "no findings"


def test_exclude_rule_unknown_exits_two(capsys):
    assert main(["lint", "[x]", "--exclude-rule", "no_such_rule"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_parse_json_and_tree_conflict(capsys):
    assert main(["parse", "[x] + 1", "--json", "--tree"]) == 2
    assert "mutually exclusive" in capsys.readouterr().err
    assert main(["parse", "[x] + 1", "--json"]) == 0
    assert main(["parse", "[x] + 1", "--tree"]) == 0


def test_list_rules_with_rule_filter(capsys):
    assert main(["lint", "--list-rules", "--rule", "raw_division"]) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and out[0].startswith("raw_division")

    assert main(["lint", "--list-rules", "--rule", "raw_division", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == 1 and payload[0]["name"] == "raw_division"

    assert main(["lint", "--list-rules"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == len(ALL_RULES)

    assert main(["lint", "--list-rules", "--rule", "nope"]) == 2
    assert "unknown rule" in capsys.readouterr().err


def test_list_rules_honours_exclude_rule(capsys):
    assert main(["lint", "--list-rules", "--exclude-rule", "raw_division"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == len(ALL_RULES) - 1
    assert not any(line.startswith("raw_division") for line in lines)


def test_list_rules_json_exclude_rule_and_unknown_names(capsys):
    assert main(["lint", "--list-rules", "--json", "--exclude-rule", "raw_division"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload) == len(ALL_RULES) - 1
    assert all(item["name"] != "raw_division" for item in payload)
    assert main(["lint", "--list-rules", "--exclude-rule", "not_a_rule"]) == 2
    assert "unknown rule not_a_rule" in capsys.readouterr().err


def test_lint_model_sarif_pointer_uses_array_indices(tmp_path, capsys):
    body = (
        '{"tables": [{"name": "Sales/2024", "measures": ['
        '{"name": "A~B", "expression": "[x] / [y]"}'
        ']}]}'
    )
    path = _write_model(tmp_path / "slash.json", body)
    assert main(["lint-model", str(path), "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    loc = doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"].endswith("#/tables/0/measures/0")


def test_model_sarif_without_model_keeps_name_fragment():
    from aibi_dax.sarif import build_model_sarif

    doc = build_model_sarif([("T.M", "raw_division", "msg")], [], "model.json")
    uri = doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri == "model.json#/tables/T/measures/M"


def test_model_sarif_encodes_uri_path_and_pointer():
    from aibi_dax.sarif import build_model_sarif

    doc = build_model_sarif(
        [("My Table.M 1/2~3", "raw_division", "msg")], [], "my model #1.json"
    )
    uri = doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri == "my%20model%20%231.json#/tables/My%20Table/measures/M%201~12~03"


def test_model_sarif_points_duplicate_measure_names_at_their_own_index():
    from aibi_dax.antipattern import ALL_RULES
    from aibi_dax.lint import lint_model_findings
    from aibi_dax.sarif import build_model_sarif

    model = {"tables": [{"name": "Sales", "measures": [
        {"name": "X", "expression": "[a] / [b]"},
        {"name": "X", "expression": "IFERROR([a], 0)"},
    ]}]}
    doc = build_model_sarif(lint_model_findings(model), ALL_RULES, "my model.json", model)
    results = doc["runs"][0]["results"]
    assert [(r["ruleId"], r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"])
            for r in results] == [
        ("raw_division", "my%20model.json#/tables/0/measures/0"),
        ("iferror_overuse", "my%20model.json#/tables/0/measures/1"),
    ]

    same_rule = {"tables": [{"name": "Sales", "measures": [
        {"name": "X", "expression": "[a] / [b]"},
        {"name": "X", "expression": "[c] / [d]"},
    ]}]}
    doc = build_model_sarif(lint_model_findings(same_rule), ALL_RULES, "m.json", same_rule)
    assert [r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
            for r in doc["runs"][0]["results"]] == [
        "m.json#/tables/0/measures/0",
        "m.json#/tables/0/measures/1",
    ]

    # A finding whose rule is not in the precomputed firing sets still lands
    # on the first matching measure name.
    fallback = build_model_sarif(
        [("Sales.X", "raw_division", "msg")], [], "m.json", same_rule
    )
    uri = fallback["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    assert uri == "m.json#/tables/0/measures/0"


def test_rank_rejects_non_positive_top(model_path, capsys):
    for top in (0, -1):
        assert main(["rank", model_path, "--top", str(top)]) == 2
        assert "--top must be at least 1" in capsys.readouterr().err


def test_unknown_table_is_rejected_by_rank_and_lint_model(model_path, capsys):
    for command in ("rank", "lint-model"):
        assert main([command, model_path, "--table", "nope"]) == 2
        err = capsys.readouterr().err
        assert "unknown table nope" in err
        assert "Sales" in err


def test_cli_reports_deep_nesting_as_input_error(capsys):
    deep = "(" * 400 + "1" + ")" * 400
    assert main(["parse", deep]) == 2
    assert "nested too deeply" in capsys.readouterr().err
    assert main(["lint", deep]) == 0
    assert "no findings" in capsys.readouterr().out


_BAD_SHAPES = {
    "tables must be a list": {"tables": {"a": 1}},
    "tables must be a list ": {"tables": None},
    "tables[0] must be an object": {"tables": ["T"]},
    "tables[0].measures must be a list": {"tables": [{"name": "T", "measures": None}]},
    "tables[0].measures[0] must be an object": {"tables": [{"name": "T", "measures": ["x"]}]},
    "measures must be a list": {"measures": "nope"},
    "measures[0] must be an object": {"measures": [1]},
}


def test_malformed_model_shapes_exit_two_without_a_traceback(tmp_path, capsys):
    for expected, obj in _BAD_SHAPES.items():
        path = _write_model(tmp_path / "bad.json", json.dumps(obj))
        for command in ("rank", "lint-model"):
            assert main([command, str(path)]) == 2, (command, obj)
            err = capsys.readouterr().err
            assert "is not a model dump" in err and expected.strip() in err, (command, err)


def test_malformed_stdin_model_shapes_exit_two(monkeypatch, capsys):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO('{"tables": ["T"]}'))
    assert main(["lint-model", "-"]) == 2
    assert "stdin is not a model dump: tables[0] must be an object" in capsys.readouterr().err


def test_partial_models_still_load(tmp_path, capsys):
    for obj in ({}, {"tables": []}, {"tables": [{"name": "T"}]}):
        path = _write_model(tmp_path / "ok.json", json.dumps(obj))
        assert main(["lint-model", str(path)]) == 0
        capsys.readouterr()


def test_non_utf8_inputs_exit_two_with_one_line(tmp_path, capsys):
    bad = tmp_path / "bad.bin"
    bad.write_bytes(b"\xff\xfe\x00not utf8")
    for argv in (["lint", "--file", str(bad)], ["rank", str(bad)], ["lint-model", str(bad)]):
        assert main(argv) == 2, argv
        err = capsys.readouterr().err
        assert "is not valid UTF-8" in err and str(bad) in err, argv
        assert "Traceback" not in err


_TWO_TABLES = json.dumps({"tables": [
    {"name": "A", "measures": [{"name": "X", "expression": "SUM([a])"}]},
    {"name": "B", "measures": [
        {"name": "Y", "expression": "SUM([a])"},
        {"name": "Z", "expression": "[x] / [y]"},
    ]},
]})


def test_model_sarif_pointers_survive_table_and_measure_filters(tmp_path, capsys):
    path = _write_model(tmp_path / "two.json", _TWO_TABLES)
    data = json.loads(_TWO_TABLES)
    for extra in (["--table", "B"], ["--measure", "z"], ["--table", "b", "--measure", "Z"]):
        assert main(["lint-model", str(path), "--sarif", *extra]) == 0
        doc = json.loads(capsys.readouterr().out)
        uri = doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        pointer = uri.split("#", 1)[1].strip("/").split("/")
        node = data
        for part in pointer:
            node = node[int(part)] if isinstance(node, list) else node[part]
        assert node["name"] == "Z", (extra, uri)


def test_lint_model_measure_filter(tmp_path, capsys):
    path = _write_model(tmp_path / "two.json", _TWO_TABLES)
    assert main(["lint-model", str(path), "--measure", "z"]) == 1
    out = capsys.readouterr().out
    assert "B.Z:" in out and "B.Y" not in out
    assert main(["lint-model", str(path), "--measure", "Y"]) == 0
    assert "model is clean" in capsys.readouterr().out
    assert main(["lint-model", str(path), "--measure", "z", "--summary", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {"raw_division": 1}


def test_lint_model_measure_filter_rejects_unknown_names(tmp_path, capsys):
    path = _write_model(tmp_path / "two.json", _TWO_TABLES)
    assert main(["lint-model", str(path), "--measure", "nope"]) == 2
    err = capsys.readouterr().err
    assert "unknown measure nope" in err and "X, Y, Z" in err
    assert main(["lint-model", str(path), "--table", "A", "--measure", "Z"]) == 2
    assert "unknown measure Z" in capsys.readouterr().err


def test_lint_model_json_clean_model_prints_json(tmp_path, capsys):
    path = _write_model(tmp_path / "clean.json", json.dumps({"tables": [
        {"name": "T", "measures": [{"name": "M", "expression": "SUM(T[a])"}]},
    ]}))
    assert main(["lint-model", str(path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_lint_model_stdin_with_bom(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("\ufeff" + json.dumps({"tables": []})))
    assert main(["lint-model", "-"]) == 0


_TOP_LEVEL = json.dumps({
    "tables": [{"name": "Sales", "measures": [
        {"name": "TableMeasure", "expression": "SUM([x])"},
    ]}],
    "measures": [{"name": "GlobalMeasure", "expression": "[x] / [y]"}],
})


def test_lint_model_and_rank_include_top_level_measures(tmp_path, capsys):
    path = _write_model(tmp_path / "top.json", _TOP_LEVEL)
    assert main(["lint-model", str(path)]) == 1
    out = capsys.readouterr().out
    assert "?.GlobalMeasure:" in out and "division" in out

    assert main(["lint-model", str(path), "--summary", "--json"]) == 1
    assert json.loads(capsys.readouterr().out) == {"raw_division": 1}

    assert main(["rank", str(path), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert {"table": "?", "name": "GlobalMeasure", "weight": rows[1]["weight"]} == rows[1]
    assert len(rows) == 2


def test_top_level_measure_filters_and_pointer(tmp_path, capsys):
    path = _write_model(tmp_path / "top.json", _TOP_LEVEL)
    data = json.loads(_TOP_LEVEL)

    assert main(["lint-model", str(path), "--measure", "globalmeasure"]) == 1
    out = capsys.readouterr().out
    assert "?.GlobalMeasure:" in out and "TableMeasure" not in out

    assert main(["lint-model", str(path), "--measure", "TableMeasure"]) == 0
    assert "model is clean" in capsys.readouterr().out

    assert main(["lint-model", str(path), "--table", "?"]) == 1
    out = capsys.readouterr().out
    assert "?.GlobalMeasure:" in out and "TableMeasure" not in out

    assert main(["lint-model", str(path), "--table", "Sales"]) == 0
    assert "model is clean" in capsys.readouterr().out

    assert main(["lint-model", str(path), "--table", "?", "--measure", "GlobalMeasure"]) == 1
    assert "?.GlobalMeasure:" in capsys.readouterr().out

    assert main(["rank", str(path), "--table", "?", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [(r["table"], r["name"]) for r in rows] == [("?", "GlobalMeasure")]

    assert main(["rank", str(path), "--table", "Sales", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [(r["table"], r["name"]) for r in rows] == [("Sales", "TableMeasure")]

    assert main(["lint-model", str(path), "--sarif"]) == 0
    doc = json.loads(capsys.readouterr().out)
    uri = doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
    pointer = uri.split("#", 1)[1].strip("/").split("/")
    node = data
    for part in pointer:
        node = node[int(part)] if isinstance(node, list) else node[part]
    assert node["name"] == "GlobalMeasure", uri


def test_top_level_filter_error_lists_available_names(tmp_path, capsys):
    path = _write_model(tmp_path / "top.json", _TOP_LEVEL)
    assert main(["lint-model", str(path), "--measure", "Nope"]) == 2
    err = capsys.readouterr().err
    assert "GlobalMeasure" in err and "TableMeasure" in err

    assert main(["lint-model", str(path), "--table", "Nope"]) == 2
    err = capsys.readouterr().err
    assert "Sales" in err and "?" in err
