"""SARIF 2.1.0 documents for CI code scanning."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from . import __version__
from .antipattern import Rule, rule_summary
from .lint import lint_findings
from .model_io import Model

REPO_URL = "https://github.com/SourinRakshit-ai/aibi-dax"


def _driver(rules: list[Rule]) -> dict[str, Any]:
    return {
        "name": "aibi-dax",
        "version": __version__,
        "informationUri": REPO_URL,
        "rules": [
            {
                "id": rule.__name__,
                "shortDescription": {"text": rule_summary(rule) or rule.__name__},
            }
            for rule in rules
        ],
    }


def _measure_pointers(
    model: Model, rules: list[Rule] | None = None
) -> dict[str, list[tuple[str, set[str]]]]:
    """Map measure keys to (RFC 6901 pointer, firing rules) entries in model order.

    Measures that share a name get one entry each so findings can be
    matched to the measure that produced them.
    """
    out: dict[str, list[tuple[str, set[str]]]] = {}
    for table_index, table in enumerate(model.get("tables", [])):
        table_name = str(table.get("name", "?"))
        for measure_index, measure in enumerate(table.get("measures", [])):
            key = f"{table_name}.{measure.get('name', '?')}"
            firing = {
                rule for rule, _ in lint_findings(str(measure.get("expression", "")), rules)
            }
            out.setdefault(key, []).append(
                (f"#/tables/{table_index}/measures/{measure_index}", firing)
            )
    for measure_index, measure in enumerate(model.get("measures", [])):
        key = f"?.{measure.get('name', '?')}"
        firing = {
            rule for rule, _ in lint_findings(str(measure.get("expression", "")), rules)
        }
        out.setdefault(key, []).append((f"#/measures/{measure_index}", firing))
    return out


def build_model_sarif(
    findings: list[tuple[str, str, str]],
    rules: list[Rule],
    path_hint: str,
    model: Model | None = None,
) -> dict[str, Any]:
    """One-run SARIF 2.1.0 document for `dxa lint-model --sarif`.

    Each finding triple is (measure_key, rule, message). The
    `locations[].physicalLocation.artifactLocation.uri` for a result
    is the model path as given on the command line, with a JSON
    Pointer fragment into the measure. When the model is supplied the
    fragment uses array indices (`#/tables/0/measures/0`), which is
    the only form that resolves against a JSON array. Without a model
    the legacy name-based fragment is kept for callers that cannot
    resolve indices. When the model comes from stdin the uri is `-`.
    """
    pointers = _measure_pointers(model, rules) if model is not None else {}
    used: dict[tuple[str, str], int] = {}
    results: list[dict[str, Any]] = []
    for key, rule_name, message in findings:
        entries = pointers.get(key, [])
        owners = [pointer for pointer, firing in entries if rule_name in firing] or [
            pointer for pointer, _ in entries
        ]
        fragment = None
        if owners:
            turn = used.get((key, rule_name), 0)
            used[(key, rule_name)] = turn + 1
            fragment = owners[min(turn, len(owners) - 1)]
        if fragment is None:
            table, _sep, measure = key.partition(".")
            if table == "?":
                fragment = f"#/measures/{_escape_pointer(measure)}"
            else:
                fragment = (
                    f"#/tables/{_escape_pointer(table)}/measures/{_escape_pointer(measure)}"
                )
        uri = f"{quote(path_hint, safe='/:')}#{quote(fragment[1:], safe='/~')}"
        results.append(
            {
                "ruleId": rule_name,
                "level": "warning",
                "message": {"text": message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri}
                        }
                    }
                ],
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{"tool": {"driver": _driver(rules)}, "results": results}],
    }


def _escape_pointer(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def build_sarif(findings: list[tuple[str, str]], rules: list[Rule]) -> dict[str, Any]:
    """One-run SARIF 2.1.0 document for `dxa lint --sarif`.

    `rules` is the inventory the run was linted against (so a
    `--rule`-filtered document describes only those rules). Findings
    arrive as (rule, message) pairs from `lint_findings`.
    """
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {"driver": _driver(rules)},
                "results": [
                    {
                        "ruleId": rule_name,
                        "level": "warning",
                        "message": {"text": message},
                    }
                    for rule_name, message in findings
                ],
            }
        ],
    }
