# Cookbook

Real measures, flagged and fixed. Each recipe shows the original with
the findings it triggers, then the rewrite that silences them — with a
sentence on why the rewrite is correct. Every fence below is replayed
against the CLI by the test suite, so the output here is the output
you get.

## Data-shape: group first, compute second

The original puts a computed expression in `SUMMARIZE`'s grouping
list, where it is silently ignored — `SUMMARIZE` only groups by plain
columns:

```
$ dxa lint "SUMMARIZE('Sales', [Region], [Qty] + 1)"
- SUMMARIZE only groups by plain column references — a computed argument is silently ignored; group first with SUMMARIZE, then compute with ADDCOLUMNS.
```

The fix groups first, then computes over the grouped result:

```
$ dxa lint "ADDCOLUMNS(SUMMARIZE('Sales', [Region]), [Qty] + 1)"
no findings
```

`ADDCOLUMNS` evaluates its expression per grouped row, which is
exactly the semantics the original was reaching for.

## Filter-safety: one filter argument per conjunct

`AND(...)` in a `CALCULATE` filter is a single boolean over the
current filter context — not the two independent filters it reads as:

```
$ dxa lint "CALCULATE([Total], AND([Qty] > 0, [Price] > 100))"
- AND(...) in a CALCULATE filter is one boolean over the current context — pass each conjunct as its own filter argument; CALCULATE already ANDs them.
```

`CALCULATE` already ANDs its filter arguments, so passing them
separately states the same condition with the semantics you meant:

```
$ dxa lint "CALCULATE([Total], [Qty] > 0, [Price] > 100)"
no findings
```

Splitting is safe because each argument becomes its own filter.
`OR(...)` must *not* be split — there is no equivalent — which is why
the rule stays silent on it.

## Refactoring: dead bindings and redundant wrappers

A `VAR` that nothing reads hides the measure's real inputs:

```
$ dxa lint "VAR Margin = [Sales] - [Cost] RETURN [Sales]"
- VAR Margin is never referenced before RETURN — drop it, or use it; a dead binding hides the measure's real inputs.
```

Either use it or delete it. Using it in the result makes the intent
explicit (a bare `RETURN Margin` would just restate the value):

```
$ dxa lint "VAR Margin = [Sales] - [Cost] RETURN Margin * 2"
no findings
```

## Collapsing hand-rolled error handling

`IF(ISERROR(x), y, x)` is `IFERROR(x, y)` spelled out by hand — and
here the tested expression is a raw division, which raises a second
finding:

```
$ dxa lint "IF(ISERROR([Qty] / [Pack]), 0, [Qty] / [Pack])"
- Raw '/' division — use DIVIDE(num, den) to absorb zero-denominator errors.
- IF(ISERROR(x), y, x) is a hand-rolled IFERROR(x, y) — one function says it directly.
```

`DIVIDE` absorbs zero denominators itself, so one call replaces the
whole construct:

```
$ dxa lint "DIVIDE([Qty], [Pack])"
no findings
```

## Emptiness: say what you mean

Counting rows to test for emptiness works but buries the intent:

```
$ dxa lint "FILTER('Sales', COUNTROWS('Returns') = 0)"
- COUNTROWS(t) = 0 — ISEMPTY(t); one call states the emptiness test directly.
```

`ISEMPTY` is the emptiness predicate:

```
$ dxa lint "FILTER('Sales', ISEMPTY('Returns'))"
no findings
```

For the non-empty case (`<> 0` or `> 0`) wrap it: `NOT(ISEMPTY(...))`.

## Boolean constants that swallow whole conditions

A constant absorbs the other operand in a boolean operator, so the
other side never changes the result:

```
$ dxa lint "OR(TRUE(), [Active])"
- OR(TRUE(), x) is TRUE() — TRUE absorbs every other operand; drop the rest.
```

Write the constant itself when the absorbed form appears in a measure.
Conversely, a complemented pair (`x || NOT(x)`) is also a constant:

```
$ dxa lint "[x] || NOT([x])"
- x OR NOT(x) is TRUE() and x AND NOT(x) is FALSE() — the complementary operands always win.
```

Both rewrites shorten the expression without changing any result.

## Conditions that cannot vary

Literal comparisons and constant IF conditions make a branch
unreachable even when the measure runs over thousands of rows:

```
$ dxa lint "IF(1 = 1, 2, 3)"
- IF(1 = 1, ...) — literal comparison; it always returns the yes branch (2).
```

When the condition is TRUE() or FALSE() directly, the surviving
branch is the whole expression:

```
$ dxa lint "IF(TRUE(), [Sales], [Cost])"
- IF(TRUE(), x, y) — the condition is a constant; the first branch always runs; drop the dead branch and the call.
```

Write the surviving branch. The remaining branches are dead weight and
distract from the calculation the measure actually performs.

## Factoring a repeated subexpression into a VAR

Some cleanups are a reviewer's call rather than a lint finding. A measure
that repeats the same subtraction in its condition and its result computes
it twice; a VAR names the value once:

```
$ dxa lint "IF([Sales] - [Cost] > 0, [Sales] - [Cost], 0)"
no findings
```

Both forms pass the linter — dxa does not flag repeated subexpressions.
The rewrite still makes the intent explicit and gives the engine one
evaluation to work with:

```
$ dxa lint "VAR Margin = [Sales] - [Cost] RETURN IF(Margin > 0, Margin, 0)"
no findings
```

The VAR rules that do fire are the opposite case: a dead binding or a
binding immediately returned. Read `unused_variable` and `trivial_var` in
the rule reference for those. This recipe is about the useful middle
ground — a binding that is actually read more than once.

## Rewrite numeric no-ops before they reach the engine

Two shapes look like arithmetic but are really a simpler predicate or a
negation. `DIVIDE` by negative one never divides, and a non-positive
absolute value can only be zero:

```
$ dxa lint "DIVIDE([Revenue], -1)"
- DIVIDE(x, -1) is -x — a denominator of -1 is scalar negation, and BLANK propagates through both forms.
```

Write the negation directly. Plain subtraction from zero keeps BLANK
propagation and avoids argparse treating a leading minus as a flag:

```
$ dxa lint "0 - [Revenue]"
no findings
```

The ABS comparison is an equality test in disguise:

```
$ dxa lint "IF(ABS([Delta]) <= 0, 1, 0)"
- ABS(x) <= 0 means x = 0 — an absolute value is never negative, so the only non-positive case is zero.
```

Name the predicate you actually mean:

```
$ dxa lint "IF([Delta] = 0, 1, 0)"
no findings
```

## Fold negation into comparisons and count distinct values directly

A NOT wrapper around a comparison is one operator away from a simpler
predicate. The rewrite keeps the same result for every value, BLANK
included:

```
$ dxa lint "NOT([Status] = [Closed])"
- NOT(x = y) is x <> y — folding the negation into the comparison leaves one operator instead of a wrapper.
```

```
$ dxa lint "[Status] <> [Closed]"
no findings
```

Counting a one-column DISTINCT table is a DISTINCTCOUNT with extra work:

```
$ dxa lint "COUNTROWS(DISTINCT('Sales'[CustomerKey]))"
- COUNTROWS(DISTINCT(col)) over one column — DISTINCTCOUNT(col) returns the same count without materializing the distinct table.
```

```
$ dxa lint "DISTINCTCOUNT('Sales'[CustomerKey])"
no findings
```

## Drop BLANK from additions, and judge iterators by weight not spelling

BLANK is the additive identity in DAX. Adding it to a number changes
nothing and costs a call:

```
$ dxa lint "BLANK() + [Revenue]"
- BLANK() + x is x — BLANK is the additive identity; write the other expression directly.
```

```
$ dxa lint "[Revenue]"
no findings
```

The weight used for ranking counts iterators case-insensitively, because
DAX function names are case-insensitive. The same iterator spelled in
lower case gets the same weight:

```
$ dxa metrics "SUMX('T', [x])"
tokens      6
lines       1
chars       14
functions   1
depth       1
iterators   1
weight      34
```

```
$ dxa metrics "sumx('T', [x])"
tokens      6
lines       1
chars       14
functions   1
depth       1
iterators   1
weight      34
```

The linter still reports the lower-case spelling as a style finding;
weight and style are separate questions.

## Where to go next

- [Anti-pattern rules](rules.md) — every rule, why it fires, and its
  AST-driven exemptions.
- [Performance](performance.md) — what the weight measures and where
  the cost actually goes.
- [CLI reference](CLI.md) — flags, JSON shapes, and exit codes.
- [Continuous integration](ci.md) — wiring the linter into a pipeline,
  with a GitHub Actions SARIF example.
