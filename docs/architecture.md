# Architecture

`dxa` is a small pipeline. Text goes in, tokens come out of the lexer, the
parser turns tokens into a tree, rules read that tree, and the CLI decides
what to print and which exit code to return.

```
expression text ──► lexer ──► parser ──► antipattern rules ──► lint ──► cli
                      │                        ▲                         │
                      └──► complexity (weight) ┘                         └─► sarif
```

## Modules

| Module | Responsibility |
| --- | --- |
| `lexer` | Splits text into tokens; blanks comments; reports unterminated strings, table names and columns. |
| `parser` | Recursive-descent parser producing a small frozen-dataclass AST. `parse()` is memoized, which is where the lint speed comes from. |
| `iterators` | The single inventory of row-iterator function names, shared by the rules and the weight. |
| `antipattern` | One function per rule (`ALL_RULES` is the ordered catalog). A rule takes an expression string and returns a message or `None`. |
| `lint` | Runs rules over one expression or a whole model dump, after blanking comments. |
| `complexity` | Token, function, depth and iterator counts, plus the composite weight used by `metrics` and `rank`. |
| `config` | Finds `.dxa.toml` or `[tool.dxa]` in `pyproject.toml` and returns the project's default excluded rules. |
| `model_io` | Loads and shape-checks model JSON dumps, enumerates measures. |
| `sarif` | Builds SARIF 2.1.0 documents for `lint --sarif` and `lint-model --sarif`. |
| `completions` | Generates bash, zsh and fish completion scripts from the argparse parser. |
| `cli` | Argument parsing, input resolution (`--file`, stdin), filters, output formats and exit codes. |

## How a rule works

Rules are pure functions: no I/O, no state. Most are AST-driven. They call
`parse(expr)`, catch `ParseError` (unparseable text stays silent), and walk
the tree with helpers such as `_walk_calls` and `_walk_binaries`. Operands are
compared with `_canonical`, which folds identifier case and compares numbers by
value. A rule that needs an exemption states it in its docstring, and
`dxa explain RULE` prints that docstring.

## Adding a rule

1. Write the function in `antipattern.py` and append it to `ALL_RULES`.
2. Add a docs entry and an index line in `docs/rules.md`.
3. Raise the rule count in the README list, `docs/index.md`, the README
   contributor link, and the pins in `tests/test_cli.py` and
   `tests/test_docs.py`.
4. Add a positive form to `CORPUS` in `examples/bench_rules.py` and update the
   corpus size and rule count in `docs/performance.md`; a docs test requires
   every rule to fire on at least one corpus expression.
5. Add tests for the flagged shapes and the silent ones.

## Gates

Run the commands in [CONTRIBUTING](https://github.com/SourinRakshit-ai/aibi-dax/blob/main/CONTRIBUTING.md)
before opening a pull request: tests, `mypy --strict`, ruff, the 95% coverage
floor and `mkdocs build --strict`.
