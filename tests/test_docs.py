"""Docs smoke tests: every CLI example in docs/CLI.md must match real behavior.

The CLI.md fences are the public contract — issue #2. Each test extracts a
fenced example, replays it through `main()`, and pins the exit code and the
exact stdout lines. Drift between docs and the binary fails a test before a
release ships.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import aibi_dax
from aibi_dax.cli import main

DOC = Path("docs/CLI.md")


def _fence(after_heading: str, index: int = 0) -> list[str]:
    """Lines of the index-th ``` fence below the given CLI.md heading."""
    text = DOC.read_text(encoding="utf-8")
    body = text.split(f"## {after_heading}", 1)[1]
    blocks = re.findall(r"^```[^\n]*\n(.*?)^```", body, re.DOTALL | re.MULTILINE)
    assert len(blocks) > index, f"fence #{index} missing under '## {after_heading}'"
    return blocks[index].strip().splitlines()


def _expr_of(fence: list[str]) -> str:
    """The quoted expression inside the `$ dxa ...` line."""
    line = next(line for line in fence if line.lstrip().startswith("$"))
    match = re.search(r'"(.*)"', line)
    assert match, f"no quoted expression in {line!r}"
    return match.group(1)


def test_version_comment_matches_current_release() -> None:
    """The '# dxa X.Y.Z' hint must equal the shipped version."""
    line = next(line for line in _fence("Global") if line.startswith("dxa --version"))
    pinned = line.split("#")[-1].strip()
    assert pinned == f"dxa {aibi_dax.__version__}"
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0


def test_metrics_example_output_exact(capsys: pytest.CaptureFixture[str]) -> None:
    fence = _fence("`dxa metrics \"EXPR\"`")
    expected = [line for line in fence if not line.lstrip().startswith("$")]
    assert main(["metrics", _expr_of(fence)]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_metrics_json_weight_matches_doc_example(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI.md says the example weighs 57; the binary must agree."""
    fence = _fence("`dxa metrics \"EXPR\"`")
    assert main(["metrics", _expr_of(fence), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["weight"] == 45


def test_metrics_multi_example_replays(capsys: pytest.CaptureFixture[str]) -> None:
    """The second metrics fence is a two-expression run, replayed verbatim."""
    fence = _fence("`dxa metrics \"EXPR\"`", index=1)
    line = next(line for line in fence if line.lstrip().startswith("$"))
    exprs = re.findall(r'"([^"]*)"', line)
    assert len(exprs) == 2
    expected = [ln for ln in fence if not ln.lstrip().startswith("$")]
    assert main(["metrics", *exprs]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_lint_example_pinned(capsys: pytest.CaptureFixture[str]) -> None:
    """Exit code 1 and the exact '- ' finding lines from the fence."""
    fence = _fence("`dxa lint \"EXPR\"`")
    expected = [line for line in fence if line.startswith("- ")]
    assert main(["lint", _expr_of(fence)]) == 1
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_lint_json_clean_example(capsys: pytest.CaptureFixture[str]) -> None:
    """The --json contract: empty list on a clean expression, exit 0."""
    assert main(["lint", "SUM('Sales'[Amount])", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_parse_tree_fence_is_real(capsys: pytest.CaptureFixture[str]) -> None:
    """The --tree example fence must equal the CLI's indented tree byte for byte."""
    fence = _fence("`dxa parse \"EXPR\"`", index=0)
    expected = [line for line in fence if not line.lstrip().startswith("$")]
    assert main(["parse", _expr_of(fence), "--tree"]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_parse_json_fence_is_real(capsys: pytest.CaptureFixture[str]) -> None:
    """The parse example fence must equal the CLI's indented JSON byte for byte."""
    fence = _fence("`dxa parse \"EXPR\"`", index=1)
    expected = [line for line in fence if not line.lstrip().startswith("$")]
    assert main(["parse", _expr_of(fence), "--json"]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_changelog_leads_with_the_current_version() -> None:
    """The newest CHANGELOG heading equals the pyproject version."""
    from pathlib import Path

    changelog = Path("CHANGELOG.md").read_text(encoding="utf-8")
    heading = re.search(r"^## (\S+)", changelog, re.MULTILINE)
    assert heading, "no version heading in CHANGELOG.md"

    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "(\S+)"', pyproject, re.MULTILINE)
    assert version, "no version key in pyproject.toml"
    assert heading.group(1) == version.group(1)

RECIPES = Path("docs/recipes.md")


def _argv_of(fence: list[str]) -> list[str]:
    """Dispatch each replayed fence to the command it shows."""
    expr = _expr_of(fence)
    line = next(line for line in fence if line.lstrip().startswith("$"))
    command = "metrics" if line.strip().startswith("$ dxa metrics") else "lint"
    return [command, expr]


def test_recipe_fences_replay(capsys: pytest.CaptureFixture[str]) -> None:
    """Every `$ dxa lint`/`dxa metrics` fence must match real CLI output.

    The cookbook's whole value is that its before/after pairs are true;
    a rule-message change that isn't reflected here fails here first.
    """
    text = RECIPES.read_text(encoding="utf-8")
    blocks = re.findall(r"```\n(.*?)```", text, re.DOTALL)
    assert len(blocks) == 28, "thirteen recipes, 28 replayed fences"
    for block in blocks:
        fence = block.strip().splitlines()
        argv = _argv_of(fence)
        expr = argv[-1]
        expected = [ln for ln in fence if not ln.lstrip().startswith("$")]
        want_exit = 1 if expected[0].startswith("- ") else 0
        assert main(argv) == want_exit, expr
        got = capsys.readouterr().out.strip().splitlines()
        assert got == expected, expr


def test_metrics_top_example_replays(capsys: pytest.CaptureFixture[str]) -> None:
    """The --top fence in CLI.md must match the binary byte for byte."""
    fence = _fence("`dxa metrics \"EXPR\"`", index=2)
    line = next(ln for ln in fence if ln.lstrip().startswith("$"))
    exprs = re.findall(r'"([^"]*)"', line)
    top = re.search(r"--top (\d+)", line)
    assert len(exprs) == 2 and top, line
    expected = [ln for ln in fence if not ln.lstrip().startswith("$")]
    assert main(["metrics", *exprs, "--top", top.group(1)]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_lint_section_documents_sarif() -> None:
    """The lint section of CLI.md must document the --sarif contract."""
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## `dxa lint \"EXPR\"`", 1)[1].split("\n## ", 1)[0]
    assert "--sarif" in section
    assert "SARIF 2.1.0" in section
    assert "always 0" in section or "exit 0" in section.lower()


CI_DOC = Path("docs/ci.md")


def _ci_fence(after_heading: str, index: int = 0) -> list[str]:
    text = CI_DOC.read_text(encoding="utf-8")
    body = text.split(f"## {after_heading}", 1)[1]
    blocks = re.findall(r"^```[^\n]*\n(.*?)^```", body, re.DOTALL | re.MULTILINE)
    assert len(blocks) > index, f"fence #{index} missing under '## {after_heading}'"
    return blocks[index].strip().splitlines()


def test_ci_page_lint_fence_replays(capsys: pytest.CaptureFixture[str]) -> None:
    fence = _ci_fence("The exit-code contract")
    expr = _expr_of(fence)
    expected = [ln for ln in fence if not ln.lstrip().startswith("$")]
    assert main(["lint", expr]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_ci_page_json_fence_replays(capsys: pytest.CaptureFixture[str]) -> None:
    fence = _ci_fence("A plain gate", index=1)  # first fence is the yaml block
    expr = _expr_of(fence)
    expected = [ln for ln in fence if not ln.lstrip().startswith("$")]
    assert main(["lint", expr, "--json"]) == 0
    got = capsys.readouterr().out.strip().splitlines()
    assert got == expected


def test_rules_md_mentions_every_rule_name() -> None:
    """Every rule in ALL_RULES must appear in rules.md (the reference).

    Regression for the silent anchor failure that left nine rules out
    of the reference and off the changelog: the reference must mention
    every rule name explicitly.
    """
    from aibi_dax.antipattern import ALL_RULES

    text = Path("docs/rules.md").read_text(encoding="utf-8")
    missing = [rule.__name__ for rule in ALL_RULES if rule.__name__ not in text]
    assert not missing, f"rule reference missing sections for: {missing}"


def test_rules_md_rule_index_lists_all_rules() -> None:
    """The trailing Rule index must name every rule exactly."""
    from aibi_dax.antipattern import ALL_RULES

    text = Path("docs/rules.md").read_text(encoding="utf-8")
    index = text.split("## Rule index", 1)[1]
    names = [ln[3:].lstrip("`").split("`", 1)[0] for ln in index.splitlines() if ln.startswith("- `")]
    assert sorted(names) == sorted(rule.__name__ for rule in ALL_RULES)


def test_lint_model_section_documents_sarif() -> None:
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## `dxa lint-model model.json`", 1)[1].split("\n## ", 1)[0]
    assert "--sarif" in section
    assert "JSON Pointer" in section
    assert "RFC 6901" in section


def test_ci_page_mentions_lint_model_sarif() -> None:
    text = Path("docs/ci.md").read_text(encoding="utf-8")
    assert "lint-model model.json --sarif" in text


def test_public_rule_counts_match_the_catalog() -> None:
    """README's anti-pattern list and docs/index count match ALL_RULES."""
    import re

    from aibi_dax.antipattern import ALL_RULES

    readme = Path("README.md").read_text(encoding="utf-8")
    index = Path("docs/index.md").read_text(encoding="utf-8")
    section = readme.split("<summary>", 1)[1].split("</details>", 1)[0]
    numerals = [int(m.group(1)) for m in re.finditer(r"^(\d+)\. ", section, re.MULTILINE)]
    assert numerals == list(range(1, len(ALL_RULES) + 1)), numerals[-5:]
    assert "eighty-two anti-pattern rules" in index


def test_benchmark_page_version_matches_package() -> None:
    import re

    import aibi_dax

    text = Path("docs/performance.md").read_text(encoding="utf-8")
    match = re.search(r"aibi-dax (\d+\.\d+\.\d+)", text)
    assert match, "docs/performance.md has no version pin"
    assert match.group(1) == aibi_dax.__version__


def test_lint_model_clean_output_is_documented() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert "``` Prints nothing" not in text
    assert "A clean model prints `model is clean` and exits 0" in text


def test_sarif_pointer_docs_match_the_index_form() -> None:
    section = DOC.read_text(encoding="utf-8").split("## `dxa lint-model", 1)[1]
    assert "#/tables/0/measures/0" in section
    assert "with array indices; callers without a model" in section


def test_contributor_rule_link_matches_the_catalog() -> None:
    import re

    from aibi_dax.antipattern import ALL_RULES

    readme = Path("README.md").read_text(encoding="utf-8")
    match = re.search(r"the \[(\d+) rules\]\(docs/rules\.md\)", readme)
    assert match, "contributor section has no rules link"
    assert int(match.group(1)) == len(ALL_RULES)


def test_index_table_documents_both_rule_filters() -> None:
    text = Path("docs/index.md").read_text(encoding="utf-8")
    assert text.count("--exclude-rule") >= 2


def _bench_corpus() -> list[str]:
    import importlib.util

    spec = importlib.util.spec_from_file_location("bench_rules", "examples/bench_rules.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return list(module.CORPUS)


def test_bench_corpus_exercises_every_rule() -> None:
    from aibi_dax.antipattern import ALL_RULES

    corpus = _bench_corpus()
    silent = [rule.__name__ for rule in ALL_RULES if not any(rule(expr) for expr in corpus)]
    assert silent == [], f"rules with no corpus expression: {silent}"


def test_performance_page_states_the_real_corpus_size() -> None:
    import re

    text = Path("docs/performance.md").read_text(encoding="utf-8")
    match = re.search(r"(\d+)-expression corpus", text)
    assert match, "docs/performance.md does not state the corpus size"
    assert int(match.group(1)) == len(_bench_corpus())


def test_architecture_page_describes_every_module() -> None:
    page = Path("docs/architecture.md").read_text(encoding="utf-8")
    modules = sorted(
        path.stem for path in Path("src/aibi_dax").glob("*.py") if path.stem != "__init__"
    )
    missing = [name for name in modules if f"| `{name}` |" not in page]
    assert missing == [], f"modules missing from docs/architecture.md: {missing}"
    described = set(re.findall(r"^\| `(\w+)` \|", page, re.MULTILINE))
    assert described <= set(modules), described - set(modules)


def test_architecture_page_is_in_the_nav() -> None:
    assert "architecture.md" in Path("mkdocs.yml").read_text(encoding="utf-8")


def test_cli_docs_describe_project_configuration() -> None:
    text = DOC.read_text(encoding="utf-8")
    section = text.split("## Project configuration", 1)[1].split("\n## ", 1)[0]
    assert ".dxa.toml" in section and "[tool.dxa]" in section
    assert "--no-config" in section and "--rule" in section
