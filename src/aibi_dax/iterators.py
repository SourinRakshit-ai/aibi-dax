"""One inventory of DAX row-iterator functions for rules and metrics.

The anti-pattern rules and the complexity weight used to keep separate
lists that drifted apart. Everything that needs to know "is this call an
X-iterator" reads these sets instead.
"""

from __future__ import annotations

#: The seven iterators the FILTER-in-aggregate rule has always covered.
CLASSIC_ITERATORS: frozenset[str] = frozenset(
    {"SUMX", "AVERAGEX", "MAXX", "MINX", "COUNTX", "COUNTAX", "CONCATENATEX"}
)

#: Statistical and product X functions: same row-context behaviour as SUMX.
STATISTICAL_ITERATORS: frozenset[str] = frozenset(
    {
        "PRODUCTX",
        "MEDIANX",
        "GEOMEANX",
        "PERCENTILEX.INC",
        "PERCENTILEX.EXC",
        "STDEVX.P",
        "STDEVX.S",
        "VARX.P",
        "VARX.S",
    }
)

#: Iterators whose row context makes CALCULATE placement and nesting
#: matter. RANKX is deliberately absent: CALCULATE inside RANKX is the
#: canonical ranking idiom, not a mistake.
ROW_ITERATORS: frozenset[str] = CLASSIC_ITERATORS | STATISTICAL_ITERATORS

#: Everything that adds per-row cost, for the complexity weight.
WEIGHTED_ITERATORS: frozenset[str] = ROW_ITERATORS | {"RANKX"}
