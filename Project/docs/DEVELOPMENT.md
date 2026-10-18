# Development

How to work on this project: run it, check a change, and follow the conventions the
code already uses.

For what the program does at runtime, see [`HOW-IT-WORKS.md`](HOW-IT-WORKS.md).

## Requirements

Python 3.11 or newer. `tomllib` is used for configuration and comes with the
interpreter, so there is no dotenv dependency. API keys are read from the operating
system's environment variables with `os.environ`, which is also part of the standard
library.

```bash
pip install -r requirements.txt
```

`requirements.txt` pins direct dependencies only. Transitive packages are left to
pip, because a full freeze stops an upgrade from landing.

## First-time setup

```bash
copy config.example.toml config.toml     # Windows
cp config.example.toml config.toml       # macOS or Linux
```

Set the environment variable named by the provider you want to use. The template
turns on two free providers that state they do not train on your text: Groq first
(key: <https://console.groq.com/keys>), then local Ollama. On Windows:

```powershell
setx GROQ_API_KEY "gsk_...."             # then open a new terminal
```

On macOS or Linux, add `export GROQ_API_KEY="gsk_...."` to `~/.zshrc` or
`~/.bashrc`. A provider whose variable is not set is skipped, so a block can sit in
the file unused. Keys are never written to `config.toml`.

`OPENROUTER_API_KEY` is read the same way, but the OpenRouter block ships commented
out: its `:free` models are served only by providers that may train on your text,
which this project rules out, and requesting one while refusing data collection comes
back as `404 ... matching your data policy (Free model training)`. That block's comment
explains the two ways to enable it.

`config.toml` is in `.gitignore`. Check `git status` before committing if you are
unsure whether a file is tracked; never stage it.

## Running

```bash
python main.py
```

Four settings at the top of `main.py` control a run:

| Setting | Purpose |
| --- | --- |
| `PDF_FILE` | The document to audit, relative to the folder you run from. |
| `RAW_JSON_FILE` | Where step one writes the citations it extracted, as printed. |
| `RESOLVED_JSON_FILE` | Where step two writes the checked citations. |
| `DEBUG` | Prints the model priority order, per-chunk progress, and every model switch. |

These are ordinary module-level constants. Editing them is the intended way to change
what a run covers.

`main.py` runs the two functions in turn. From Python they take everything as an
argument instead:

```python
from citation_audit import extract_citations_to_json, resolve_single_citation

extract_citations_to_json("thesis.pdf", "citations.json", max_pages=3, debug=True)

# Step two checks one citation at a time, so a list is checked in a loop.
checked = resolve_single_citation(citation)
```

`pipeline.audit_pdf` is the older all-in-one entry point: the same two stages, written
straight to the text report. It is what the report checks still exercise.

## Checking a change

Run these in order. Ruff and the parser are fast; the live run is not, so do it last.

```bash
python -m ruff check --isolated --line-length 100 --target-version py311 \
    --select "E,F,I,UP,B,SIM,RUF" citation_audit main.py

python -m compileall -q citation_audit

python main.py
```

There is no repository test suite, so checks live as standalone scripts outside the
working tree, under `%TEMP%\opencode\`. Each is a plain script that prints `passed`
and `failed` counts, and each covers one area:

| Script | Covers |
| --- | --- |
| `two_function_test.py` | The citation schema, reference-section slicing, corrections and notes |
| `resolver_regression_test.py` | DOI verification, venue demotion, ISBN handling, duplicate DOIs |
| `extract_file_test.py` | Function one's JSON output and its default path |
| `ligature_test.py` | Per-font ligature repair against the example PDF |
| `numbering_test.py` | Printed reference numbers and their fallbacks |
| `column_test.py` | Summary column alignment in the report |
| `section_order_test.py` | Section ordering and guess markers |
| `output_test.py` | Output path resolution and directory creation |
| `classifier_test.py` | Capacity versus configuration error classification |
| `failover_test.py` | Model switching and switch reporting |
| `router_test.py` | Priority order and exhaustion behaviour |
| `guess_test.py` | The forgiving second pass |

Each script is self-contained and fast. Run the ones matching the area you touched,
then all of them before committing anything that changes resolution or extraction.

Note that `router_test.py` prints an exhaustion message as part of its normal output.
That is the expected case passing, not a failure.

### Verifying a resolution change against a real reference

`resolver_regression_test.py` uses stubbed HTTP, so it is deterministic and free. When a
rule needs checking against real metadata, run the full audit and read the report for
the specific reference:

```bash
python main.py
```

The example PDF yields 55 references, so a full run is the honest end-to-end check
for anything touching extraction or resolution.

## Conventions

**Comments explain reasoning, not mechanics.** The code says what it does. A comment
earns its place by explaining *why* a rule exists — the failure it prevents, the
constraint it works around, the signal it relies on. Restating the line below it is
noise.

A comment that records why a constant took its value should state the general rule, not
one worked example. "A candidate count that was too small" goes stale; "a short row
count hides the right record when a venue competes with the title in the query" does
not. Examples belong in tests, where they are executable.

**Nothing time-dependent.** No comments or documentation claiming which models are
currently available, which are overloaded, or what a run measured on a particular day.
Providers rotate model versions, so such notes are wrong within weeks. Write the
ordering principle and let `config.example.toml` hold the names.

**Config file comments are instructions.** `config.example.toml` is read by whoever
sets the tool up, so its comments say what to do and what happens if it is wrong.

**One concern per module.** Each module owns a stage of the pipeline. `resolve.py`
does not write reports; `report.py` does not call APIs. When a change seems to need a
cross-module reach, that is usually a sign a new module is warranted.

**Resolution rules are conservative by default.** When two options are available, the
one that avoids presenting a wrong link as verified wins, even at the cost of leaving a
reference unresolved. A user can look up an unresolved reference; they cannot easily
undo a confident wrong link. The constants that encode this are
`DEFAULT_MATCH_THRESHOLD` in `resolve.py` and `BOOK_MATCH_THRESHOLD` in `books.py`,
each with a deliberately forgiving second value beside it for the guess pass.

**Errors name the fix.** An exception message should tell the user what to change,
since every message here surfaces directly to the terminal.

## Commit messages

One logical change per commit, with the reasoning in the body rather than the subject.
The subject states what the change does; the body explains why it was needed. For
example:

```
Verify a printed DOI instead of trusting it

Reference lists carry typos, and a DOI that resolves can still belong to a
different paper. Compare the record with the citation before trusting it, and
fall back to a search when they disagree.
```

A commit that fixes a bug should say what the bug was. That is often the only place
the reasoning survives after the code changes again.

## Dependencies

Adding a module means adding it to `requirements.txt` in the same commit, pinned to
the version installed locally. Prefer the standard library where it will do: `tomllib`
replaced a dotenv library, and `urllib` would cover a simple request.

## Before finishing

- Ruff passes on `citation_audit` and `main.py`.
- Every module still parses.
- The relevant test scripts pass, and the full audit still runs.
- `git status` shows only intended files, and `config.toml` is not among them.
