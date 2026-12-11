# Performance

The linter is designed for interactive use: `dxa lint-model` runs in
milliseconds over realistic dumps, so nothing here needs caching,
threading, or a server. This page records what each stage costs and how
the numbers are produced.

## Corpus

`examples/bench_rules.py` defines a 90-expression corpus in which every
one of the 80 rules fires on at least one expression (a docs test pins
that), alongside clean and near-miss forms — plain aggregates, division
shapes, BLANK comparisons, IF/SWITCH stairs, iterators (nested and
single-column), VAR blocks, ALL filters, IFERROR, EARLIER, and lowercase
calls. The model benchmark instantiates the corpus four times as tables
`T0..T3`.

Reproduce with:

```
python examples/bench_rules.py
```

## Per-rule cost

Mean time per expression per rule, best of five runs of 50 rounds over
the corpus (macOS, CPython 3.13, aibi-dax 0.2.2 with all 80 rules). The
table lists the original fourteen rules:

| Rule                      | µs/expr |
| ------------------------- | ------: |
| `raw_division`              |   3.2 |
| `lowercase_function`        |   1.8 |
| `single_column_iterator`    |   1.8 |
| `calculate_inside_iterator` |   1.7 |
| `switch_missing_default`    |   1.7 |
| `concat_ampersand`          |   1.7 |
| `nested_iterators`          |   1.6 |
| `bare_all_table`            |   1.6 |
| `blank_comparison`          |   1.6 |
| `too_many_ifs`              |   1.6 |
| `iferror_overuse`           |   1.6 |
| `all_first_argument`        |   1.0 |
| `earlier_var`               |   0.8 |
| `values_with_hasonevalue`   |   0.3 |

## Pipeline cost

| Stage            | Before memoization | Current |
| ---------------- | -----------------: | ------: |
| `lint_expression` |       2258 µs/expr | 134 µs/expr |
| `lint_model`      |        807 ms/model | 48.5 ms/model |

Measured with all 80 rules over the 90-expression corpus (the earlier
figures, 202 → 25 µs and 17.8 → 2.2 ms, came from the original
fourteen-rule engine). The ~17× gain comes from one change: `parse()` is memoized
(`lru_cache`, 512 entries). Every AST-driven rule parses the expression
it inspects, so without the cache one `lint_expression` call reparsed the
same string once per rule. Trees are frozen dataclasses, so sharing them
across rules and calls is safe.

## Notes for contributors

- Bench numbers are machine-dependent; treat tables here as relative
  comparisons, not absolute promises.
- Add the corpus form for any new rule to `CORPUS` in
  `examples/bench_rules.py` and re-run the bench before adding a row here.
- The docs smoke tests pin CLI output, not performance numbers — timing
  drift alone will not fail CI, but a large regression should open an
  issue rather than a silent docs edit.
