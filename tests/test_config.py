"""Project configuration: discovery, precedence and error handling."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from aibi_dax.cli import main
from aibi_dax.config import ConfigError, _fallback_rules, load_excluded_rules

EXPR = "[a] / [b] + [x] = BLANK()"


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_dxa_toml_is_found_from_a_subdirectory(tmp_path):
    _write(tmp_path / ".dxa.toml", 'exclude_rules = ["raw_division"]\n')
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    rules, source = load_excluded_rules(nested)
    assert rules == ["raw_division"] and source == tmp_path / ".dxa.toml"


def test_pyproject_table_and_precedence(tmp_path):
    _write(tmp_path / "pyproject.toml", '[tool.dxa]\nexclude_rules = ["raw_division"]\n')
    assert load_excluded_rules(tmp_path)[0] == ["raw_division"]
    _write(tmp_path / ".dxa.toml", 'exclude_rules = ["blank_comparison"]\n')
    assert load_excluded_rules(tmp_path)[0] == ["blank_comparison"]


def test_pyproject_without_a_dxa_table_is_skipped(tmp_path):
    _write(tmp_path / "pyproject.toml", '[project]\nname = "x"\n')
    assert load_excluded_rules(tmp_path) == ([], None)


def test_pyproject_with_scalar_tool_is_skipped(tmp_path):
    _write(tmp_path / "pyproject.toml", "tool = 1\n")
    assert load_excluded_rules(tmp_path) == ([], None)
    _write(tmp_path / "pyproject.toml", "[tool]\ndxa = 1\n")
    assert load_excluded_rules(tmp_path) == ([], None)


def test_malformed_files_raise_config_errors(tmp_path):
    _write(tmp_path / ".dxa.toml", "exclude_rules = [\n")
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_excluded_rules(tmp_path)
    _write(tmp_path / ".dxa.toml", "exclude_rules = 3\n")
    with pytest.raises(ConfigError, match="must be a list"):
        load_excluded_rules(tmp_path)


def test_fallback_reader_handles_both_layouts():
    assert _fallback_rules('exclude_rules = ["a", \'b\']\n[other]\nx = 1\n', None) == ["a", "b"]
    multi = '[project]\nname = "x"\n[tool.dxa]\nexclude_rules = [\n  "a",\n  "b",\n]\n[tool.other]\n'
    assert _fallback_rules(multi, "tool.dxa") == ["a", "b"]
    assert _fallback_rules('[project]\nname = "x"\n', "tool.dxa") is None


def test_lint_applies_config_and_flags_override(tmp_path, monkeypatch, capsys):
    _write(tmp_path / ".dxa.toml", 'exclude_rules = ["raw_division"]\n')
    monkeypatch.chdir(tmp_path)
    assert main(["lint", EXPR]) == 1
    out = capsys.readouterr().out
    assert "Raw '/' division" not in out and "BLANK" in out
    assert main(["lint", EXPR, "--no-config"]) == 1
    assert "Raw '/' division" in capsys.readouterr().out
    assert main(["lint", EXPR, "--rule", "raw_division"]) == 1
    assert "Raw '/' division" in capsys.readouterr().out
    assert main(["lint", "--list-rules", "--json"]) == 0
    assert "raw_division" not in {r["name"] for r in json.loads(capsys.readouterr().out)}


def test_lint_model_applies_config(tmp_path, monkeypatch, capsys):
    _write(tmp_path / ".dxa.toml", 'exclude_rules = ["raw_division"]\n')
    model = _write(tmp_path / "m.json", json.dumps(
        {"tables": [{"name": "T", "measures": [{"name": "M", "expression": "[a] / [b]"}]}]}
    ))
    monkeypatch.chdir(tmp_path)
    assert main(["lint-model", str(model)]) == 0
    assert "model is clean" in capsys.readouterr().out
    assert main(["lint-model", str(model), "--no-config"]) == 1
    capsys.readouterr()


def test_unknown_rule_in_config_exits_two_and_names_the_file(tmp_path, monkeypatch, capsys):
    _write(tmp_path / ".dxa.toml", 'exclude_rules = ["not_a_rule"]\n')
    monkeypatch.chdir(tmp_path)
    assert main(["lint", EXPR]) == 2
    err = capsys.readouterr().err
    assert "unknown rule not_a_rule" in err and ".dxa.toml" in err
    assert main(["lint", EXPR, "--no-config"]) == 1
    capsys.readouterr()
    _write(tmp_path / ".dxa.toml", "exclude_rules = [\n")
    assert main(["lint", EXPR]) == 2
    assert "invalid TOML" in capsys.readouterr().err


def test_fallback_reader_ignores_comments():
    commented = 'exclude_rules = [\n  "a",  # "b"\n  # "c",\n  "d",\n]\n'
    assert _fallback_rules(commented, None) == ["a", "d"]
    header = '[project]\nname = "x"\n[tool.dxa]  # dxa settings\nexclude_rules = ["a"]\n'
    assert _fallback_rules(header, "tool.dxa") == ["a"]
    assert _fallback_rules('[tool.dxa]\n# exclude_rules = ["a"]\n', "tool.dxa") is None
    assert _fallback_rules('exclude_rules = ["a#b"]  # tail\n', None) == ["a#b"]


def test_utf8_bom_in_config_is_accepted(tmp_path):
    (tmp_path / ".dxa.toml").write_bytes(b'\xef\xbb\xbfexclude_rules = ["raw_division"]\n')
    assert load_excluded_rules(tmp_path)[0] == ["raw_division"]


def test_non_utf8_config_raises_config_error(tmp_path):
    (tmp_path / ".dxa.toml").write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ConfigError, match="not valid UTF-8"):
        load_excluded_rules(tmp_path)


def test_unreadable_config_raises_config_error(tmp_path):
    path = _write(tmp_path / ".dxa.toml", "exclude_rules = []\n")
    path.chmod(0)
    try:
        if path.stat().st_mode & 0o444 and os.access(path, os.R_OK):
            pytest.skip("permissions not enforced for this user")
        with pytest.raises(ConfigError, match="cannot read"):
            load_excluded_rules(tmp_path)
    finally:
        path.chmod(0o644)


def test_lint_exits_two_on_non_utf8_config(tmp_path, monkeypatch, capsys):
    (tmp_path / ".dxa.toml").write_bytes(b"\xff\xfe\x00")
    monkeypatch.chdir(tmp_path)
    assert main(["lint", EXPR]) == 2
    assert "not valid UTF-8" in capsys.readouterr().err
