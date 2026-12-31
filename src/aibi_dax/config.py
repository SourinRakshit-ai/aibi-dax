"""Project configuration: default excluded rules from `.dxa.toml` or pyproject.

The file is found by walking up from the working directory. Within one
directory `.dxa.toml` (top-level `exclude_rules`) wins over
`pyproject.toml` (`[tool.dxa]`); the first directory with a configuration
decides. `tomllib` is used where the interpreter has it, with a minimal
reader for the one supported key on Python 3.10.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None  # type: ignore[assignment]


class ConfigError(ValueError):
    """The configuration file exists but cannot be used."""


_COMMENT_RE = re.compile(r"""("[^"\n]*"|'[^'\n]*')|#[^\n]*""")


def _fallback_rules(text: str, section: str | None) -> list[str] | None:
    """Read `exclude_rules = [...]` without tomllib (top level or one section)."""
    text = _COMMENT_RE.sub(lambda m: m.group(1) or "", text)
    if section is None:
        body = re.split(r"^\s*\[", text, maxsplit=1, flags=re.MULTILINE)[0]
    else:
        match = re.search(
            rf"^\s*\[{re.escape(section)}\]\s*$(.*?)(?=^\s*\[|\Z)",
            text,
            re.MULTILINE | re.DOTALL,
        )
        if not match:
            return None
        body = match.group(1)
    key = re.search(r"^\s*exclude_rules\s*=\s*\[(.*?)\]", body, re.MULTILINE | re.DOTALL)
    if not key:
        return None
    return re.findall(r"""["']([^"']+)["']""", key.group(1))


def _rules_from(path: Path) -> list[str] | None:
    """Excluded rule names from one file, or None when it configures nothing."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ConfigError(f"{path}: not valid UTF-8") from None
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read: {exc.strerror or exc}") from None
    pyproject = path.name == "pyproject.toml"
    if tomllib is None:
        rules = _fallback_rules(text, "tool.dxa" if pyproject else None)
    else:
        try:
            data: dict[str, Any] = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{path}: invalid TOML: {exc}") from None
        if pyproject:
            tool = data.get("tool")
            table = tool.get("dxa") if isinstance(tool, dict) else None
        else:
            table = data
        rules = table.get("exclude_rules") if isinstance(table, dict) else None
    if rules is None:
        return None
    if not isinstance(rules, list) or not all(isinstance(r, str) for r in rules):
        raise ConfigError(f"{path}: exclude_rules must be a list of rule names")
    return list(rules)


def load_excluded_rules(start: Path | None = None) -> tuple[list[str], Path | None]:
    """Excluded rule names and the file they came from (empty when none)."""
    here = (start or Path.cwd()).resolve()
    for directory in (here, *here.parents):
        for name in (".dxa.toml", "pyproject.toml"):
            candidate = directory / name
            if candidate.is_file():
                rules = _rules_from(candidate)
                if rules is not None:
                    return rules, candidate
    return [], None
