"""Load model dumps (TMDL-exported JSON) and enumerate measures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

Model = dict[str, Any]
Measure = dict[str, Any]


def validate_model(data: object) -> Model:
    """Check the dump's shape; raise TypeError naming the first bad part.

    The top level must be an object. A present `tables` must be a list
    of objects, and a present `measures` must be a list of objects.
    Missing keys are fine (partial dumps are legal); wrong types are
    input errors, reported with a path like `tables[0].measures`.
    """
    if not isinstance(data, dict):
        raise TypeError("model dump must be a JSON object")
    if "tables" not in data:
        return data
    tables = data["tables"]
    if not isinstance(tables, list):
        raise TypeError("tables must be a list")
    for t_index, table in enumerate(tables):
        if not isinstance(table, dict):
            raise TypeError(f"tables[{t_index}] must be an object")
        if "measures" not in table:
            continue
        measures = table["measures"]
        if not isinstance(measures, list):
            raise TypeError(f"tables[{t_index}].measures must be a list")
        for m_index, measure in enumerate(measures):
            if not isinstance(measure, dict):
                raise TypeError(f"tables[{t_index}].measures[{m_index}] must be an object")
    return data


def load_model(path: str | Path) -> Model:
    """Load a model JSON dump from disk; rejects malformed shapes."""
    return validate_model(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def list_measures(model: Model) -> list[Measure]:
    """Yield every measure annotated with its table name."""
    out: list[Measure] = []
    for table in model.get("tables", []):
        for measure in table.get("measures", []):
            out.append({**measure, "table": table.get("name", "?")})
    return out
