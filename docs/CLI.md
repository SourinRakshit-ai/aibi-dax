# CLI reference — `dxa`

## Global

```
dxa --version        # dxa 0.2.2
dxa --help
```

## `dxa --completions bash|zsh|fish`

Prints a completion script on stdout and exits 0 — subcommands, every
flag, and rule names after `--rule` / for `explain`. The scripts are
generated from the parser itself, so they cannot drift from the real
CLI. An unknown shell (or none) exits 2 with usage and the three names:

```
$ dxa --completions tcsh
usage: dxa [-h] [--version] [--completions [SHELL]]
           {metrics,rank,explain,lint,lint-model,parse} ...
dxa: error: unsupported shell 'tcsh' — one of: bash, zsh, fish
```

Install by writing the script where the shell looks for it:

- **bash** — `dxa --completions bash > ~/.local/share/bash-completion/completions/dxa`
  (needs `bash-completion` loaded)
- **zsh** — `dxa --completions zsh > ~/.zfunc/_dxa`, with `fpath=(~/.zfunc $fpath)`
  before `compinit`; or straight into the current shell with
  `source <(dxa --completions zsh)`
- **fish** — `dxa --completions fish > ~/.config/fish/completions/dxa.fish`

## `dxa metrics "EXPR"`

Prints six aligned metrics plus the composite weight:

```
$ dxa metrics "SUMX('Sales', CALCULATE([Amount]))"
tokens      9
lines       1
chars       34
functions   2
depth       2
iterators   1
weight      45
```

`--json` wraps the same payload: `{"metrics": {...}, "weight": 45}`.
`--file PATH` reads the expression from a file (`-` for stdin), matching
`dxa lint`.

Several expressions may be given at once — one block each, in argument
order, every one validated before anything is printed:

```
$ dxa metrics "SUM('Sales'[Amount])" "SUMX('Sales', CALCULATE([Amount]))"
expr: SUM('Sales'[Amount])
tokens      5
lines       1
chars       20
functions   1
depth       1
iterators   0
weight      13

expr: SUMX('Sales', CALCULATE([Amount]))
tokens      9
lines       1
chars       34
functions   2
depth       2
iterators   1
weight      45
```

With `--json` a multi-expression run emits `{"results": [{"expr",
"metrics", "weight"}, ...]}` in argument order; a single expression
keeps the one-object payload shown above. `--file` always supplies
exactly one expression, and mixing it with positionals exits 2.

`--top N` keeps only the N heaviest expressions by weight and reports
them heaviest-first (ties keep argument order), mirroring `dxa rank
--top` — the "which of these costs the most" question:

```
$ dxa metrics "SUM([x])" "IF(1, 2, 3)" --top 1
expr: IF(1, 2, 3)
tokens      8
lines       1
chars       11
functions   1
depth       1
iterators   0
weight      16
```

A multi-expression run stays a multi-expression run in `--json`
(`{"results": [...]}` even when one survives); a single expression's
payload is unchanged. `N` below 1 exits 2 (`dxa: --top must be at
least 1`); `N` larger than the count keeps everything.

## `dxa rank model.json [--top N] [--min-weight W]`

Weighs every measure in a shared-schema model dump:

```
$ dxa rank model.json --top 3
    57  Sales.Iterator Calc
    34  Sales.If Stair
    12  Sales.Clean Total
```

`--min-weight 40` keeps only measures at or above that weight, which is
the review question "what crosses the line"; `--top N` then applies to
the filtered set. `--top N` must be at least 1, as on `metrics`; a smaller
value exits 2. It composes with `--table` — which matches table
names case-insensitively — and `--json`. An unknown table name exits 2
with the available names on stderr, so a typo never looks like an empty
model. Measures outside any table are reported with table `?` and can be
selected with `--table ?`. The path may be `-` to read the dump from stdin.

## `dxa lint "EXPR"`

Anti-pattern findings for one expression. Exit code 0 when clean, 1 with
`-` lines per finding. `--json` prints the findings as a JSON list (`[]`
when clean). `--rule NAME` runs one rule (function name) and may be
repeated to run several — findings are the union; exit 2 with
the rule list on stderr if any name is unknown. `--list-rules` prints the rule
inventory with each rule's summary and exits 0; `--rule NAME` (repeatable)
narrows that inventory to the selected rules and `--exclude-rule NAME` (repeatable) removes rules from it, with the same unknown-name exit 2. Exclusions win over selections, as they do on `lint`. `--list-rules --json`
prints that inventory as `[{"name": …, "summary": …}]` for editor
plugins and CI allow-lists. `--file PATH` reads the
expression from a file instead, so a measure copied from a model keeps
its newlines and quotes; `--file -` reads stdin, so
`cat measure.dax | dxa lint --file -` works in a pipeline. Pass one
source or the other, never both. `--sarif` prints a SARIF 2.1.0
document for CI code scanning (GitHub's `upload-sarif` action, say):
one `runs[]` entry whose `tool.driver` names `aibi-dax` and the
current version, `driver.rules[]` mirroring the `--list-rules`
summaries, and `results[]` carrying `ruleId`, `level: "warning"` and
`message.text`. With `--sarif` the exit code is always 0 — findings
travel inside the document, not the exit status; usage errors remain
exit 2. `--json` and `--sarif` are mutually exclusive.
`lint-model --sarif` is the whole-model equivalent, with one
`locations[]` entry per finding; see below. See the
[CI integration page](ci.md) for the GitHub Actions recipe. A blank expression — nothing, or only
whitespace, from any source — exits 2 with `got an empty expression
from …` rather than passing silently:

```
$ dxa lint "IF(a, 1, IF(b, 2, IF(c, 3, [D]/[E])))"
- 3 nested IF calls — SWITCH(TRUE(), ...) reads better and evaluates faster.
- Raw '/' division — use DIVIDE(num, den) to absorb zero-denominator errors.
(exit 1)
```

## `dxa explain [RULE]`

Full documentation for one rule — its docstring, underlined. With no
argument, prints the rule inventory (the same name + summary lines as
`dxa lint --list-rules`) followed by a hint, and exits 0 — `--json`
then emits the same JSON array `--list-rules --json` does. Exit 2 with
the complete rule list on stderr if the name is unknown. Names match
case-insensitively and ignore surrounding whitespace; the heading always
prints the canonical lower-case name. `--json` emits
`{"name", "summary", "doc"}` — the same summary as `--list-rules --json`
and the docstring without the heading, for editor hovers:

```
$ dxa explain earlier_var
earlier_var
-----------
EARLIER is superseded by VAR capture — flat and type-checkable.
```

## Project configuration

A project can set default excluded rules once instead of repeating
`--exclude-rule` in every CI step and editor task. Put them in `.dxa.toml`:

```toml
exclude_rules = ["lowercase_function", "too_many_ifs"]
```

or in `pyproject.toml`:

```toml
[tool.dxa]
exclude_rules = ["lowercase_function"]
```

The file is found by walking up from the working directory; in one directory
`.dxa.toml` wins over `pyproject.toml`, and the first directory with a
configuration decides. It applies to `dxa lint`, `dxa lint-model` and
`dxa lint --list-rules`. A rule you name with `--rule` still runs, and
`--no-config` ignores the file. An unknown rule name in the file exits 2 and
names the file; so does malformed TOML.

## `dxa lint-model model.json`

Groups findings by `table.measure`; `--table T` restricts to one table
(an unknown name exits 2 rather than reporting a false clean model),
matched case-insensitively. Measures stored outside any table are keyed
with table `?`, included in model-wide runs and SARIF (`#/measures/{i}`),
and selected by `--table ?`; filtering to a real table excludes them.
`--measure M` restricts to one measure the same way (any case, composable
with `--table`; an unknown name exits 2 and lists the available measures),
which is the quick check after editing a single measure in a large model. `--sarif` prints a SARIF 2.1.0 document
with one result per finding, each carrying a `locations[]` entry:
`physicalLocation.artifactLocation.uri` is the model path as passed
to `--model` (`-` for stdin), followed by a JSON Pointer fragment
into the measure — `model.json#/tables/0/measures/0`,
with array indices; callers without a model fall back to name segments
escaped as RFC 6901 requires (`~` → `~0`, `/` → `~1`).
Exit code is always 0 — findings live in the document; usage errors
stay 2. `--sarif` is mutually exclusive with `--json` and `--summary`.
`--rule NAME` runs one rule (function name) and may be repeated to run
several — findings are the union; exit 2 with the rule list
on stderr if any name is unknown. `--exclude-rule NAME` is the inverse
and may be repeated; exclusions win over `--rule`, so a noisy rule can be
turned off without enumerating the rest of the inventory. It works on
`lint` and `lint-model`. Both compose: a CI allow-list can
upload only the rules it enforces, and the SARIF driver's rule
inventory narrows to the same set:

```
$ dxa lint-model model.json --rule raw_division --sarif
{"$schema": ..., "runs": [{"tool": {"driver": {"rules": [{"id": "raw_division", ...}]}}, "results": [...]}]}
```

A clean model prints `model is clean` and exits 0. Findings exit 1 with
`- ` lines per finding; `--json` prints the findings
map. Both model commands (`lint-model` and `rank`) share one loader, so
a missing file, broken JSON or a non-object payload exits 2 with a
single-line reason — `cannot read …`, `is not valid UTF-8: …`, `is not valid JSON: …`,
`is not a model dump: …` (including nested shape errors such as
`tables[0].measures must be a list`) — never a traceback. Passing `-` as the path
reads the model JSON from stdin instead (`tmdlexport | dxa lint-model -`),
and the same errors then name `stdin` rather than a path.

`--summary` swaps the per-measure listing for a model-wide rule
histogram — the count of measures each rule fires on, heaviest first.
It respects `--table` and `--rule`, and `--json` emits the counts as an
object. Exit 1 when anything fires, 0 with `model is clean` otherwise:

```
$ dxa lint-model model.json --summary
    2  calculate_inside_iterator
    1  raw_division
```

## `dxa parse "EXPR"`

Reduces the expression to an AST (recursive descent; exit 2 on a
genuinely unparseable sequence). `--json` prints the tree as JSON, each node carrying a `type` key
with its class name;
`--file PATH` reads the expression from a file instead of the command
line (`-` for stdin), so multiline measures keep their shape.
`--json` and `--tree` are mutually exclusive (exit 2). `--tree` prints it one
node per line, children indented, with `field:`
labels where position alone would not say what the child is:

```
$ dxa parse "1 + [A]" --tree
Binary op='+'
  left:
    Literal text='1'
  right:
    ColumnRef name='A'
```

```
$ dxa parse "1 + [A]" --json
{
  "type": "Binary",
  "op": "+",
  "left": {
    "type": "Literal",
    "text": "1"
  },
  "right": {
    "type": "ColumnRef",
    "name": "A"
  }
}
```

Unparseable sequences exit 2 with a `parse error:` message on stderr.
A missing quote or bracket names the delimiter and where it opened
(`unterminated string starting at char 4`), and doubled delimiters are
escapes, not closers (`"a""b"`, `'T''x'`, `[A]]]]]`).

The grammar covers `VAR … RETURN` blocks, calls, qualified columns,
list literals, and the operator ladder `||`, `&&`, comparison/`IN`,
`+ -`, `&`, `* /`, `^` (right-associative, binds tighter than unary —
so `-2 ^ 2` is `-(2 ^ 2)`), unary. `IN` binds with the comparisons, and its
right side is usually a list. Unary operators are `- + !` and the
keyword `NOT` (either case), so `NOT ISBLANK([x])`, `NOT ([a] = 1)`
and `[a] && NOT [b]` parse. Table qualifiers may be quoted or bare
(`'Sales'[Amount]`, `Sales[Amount]`):

```
$ dxa parse "[k] IN {1, 2}" --tree
Binary op='IN'
  left:
    ColumnRef name='k'
  right:
    List
      Literal text='1'
      Literal text='2'
```
