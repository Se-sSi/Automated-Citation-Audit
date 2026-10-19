# PDF Citation Audit

Give it a PDF. It finds every work the document cites and copies each reference
entry into a JSON file exactly as printed, then checks every one against Crossref
or OpenLibrary and writes a second JSON file with the corrections and a link for
each source it could find.

```
python main.py
```

Set `PDF_FILE` at the top of `main.py` first. `RAW_JSON_FILE` and
`RESOLVED_JSON_FILE` next to it set where the two JSON files are written.

## Install

Python 3.11 or newer.

```bash
pip install -r requirements.txt
```

## Setup

Everything is configured in one file, `config.toml`, which ships ready to use: a
local Ollama model that needs no key at all.

To use a cloud provider instead, put its API key in an environment variable —
keys are never written into the file or the repository:

```powershell
setx GROQ_API_KEY "gsk_...."    # Windows, then open a new terminal
```

```bash
export GROQ_API_KEY="gsk_...."  # macOS or Linux, in ~/.zshrc or ~/.bashrc
```

A provider whose variable is unset is skipped, not an error, so unused blocks can
sit in the file. See [Choosing models](#choosing-models) for the providers, their
sign-up links, and how to turn the Groq block on.

## Use it

Open `main.py` and point `PDF_FILE` at the document you want:

```python
PDF_FILE = "thesis.pdf"
```

The path is relative to the folder you run from, so `PDF_FILE = "thesis.pdf"`
means the PDF in that folder. Put the path in if it lives somewhere else.

Then run it:

```bash
python main.py
```

That is the whole program. It runs two steps and prints where each file went:

1. `extract_citations_to_json` copies every reference entry it finds into
   `RAW_JSON_FILE`, rewritten live after every request, so a run that dies
   half-way still leaves everything found so far on disk.
2. `resolve_single_citation` checks each citation one at a time and rewrites
   `RESOLVED_JSON_FILE` after every lookup, the same way.

Both functions are importable, so your own code can run the same two steps:

```python
import json
from pathlib import Path

from citation_audit import extract_citations_to_json, load, resolve_single_citation
from citation_audit.verify import make_resolvers

path = extract_citations_to_json("thesis.pdf", "citations.json")
citations = json.loads(Path(path).read_text(encoding="utf-8"))

settings = load()
link_resolver, book_resolver = make_resolvers(settings)
checked = [
    resolve_single_citation(
        citation,
        settings=settings,
        link_resolver=link_resolver,
        book_resolver=book_resolver,
    )
    for citation in citations
]
```

Anything you would otherwise put in an environment variable belongs in
`config.toml` instead, and applies to every call.

Both functions read `config.toml` for everything. `extract_citations_to_json`
can still override the model per call with `model=`, `base_url=` and `api_key=`.

## The config file

Everything lives in `config.toml`. The models you have keys for go in a list of
`[[providers]]` blocks, each with its models in priority order.

| Setting | What it does |
| --- | --- |
| `[[providers]] name` | Label for this service, shown in logs. |
| `[[providers]] key_env` | Name of the environment variable holding the API key. |
| `[[providers]] key` | Fallback literal key, for local servers such as Ollama. |
| `[[providers]] base_url` | Endpoint. Any OpenAI-compatible URL. |
| `[[providers]] models` | That service's models, best first. |
| `[[providers]] timeout` | Seconds one request may take. `0` = never time out. |
| `[[providers]] max_completion_tokens` | How much the model may write. Needed for reasoning models. |
| `[[providers]] reasoning_effort` | `"none"` skips a thinking model's reasoning. |
| `[prompt] system` | Sent as the system message. How the model should answer. |
| `[prompt] task` | Sent with the document. What to look for. **Edit this one.** |
| `[limits] chunk_tokens` | Text per request, in tokens. Default `3000`; `0` = one request. |
| `[limits] match_threshold` | Confidence needed to call a link verified. Default `0.75`. |
| `[resolution] mailto` | Your email. Unlocks Crossref's polite pool. Recommended. |
| `[resolution] openalex_key` | Optional. Adds open-access PDF links. |
| `[resolution] books` | Resolve books through OpenLibrary. Default `true`. |

## How a reference gets its link

Resolution is deliberately picky, because a wrong link that looks right is worse than
no link at all. A candidate has to agree with the citation on enough to be called
verified, and anything less is reported as a guess or left unresolved.

- **A printed DOI is checked, not trusted.** Reference lists carry typos, and a DOI
  that resolves can still belong to a different paper. The record is compared with
  the citation first; if it disagrees, the DOI is rejected with an explanation and
  the search starts over.
- **A DOI Crossref does not hold does not end the search.** The reference is still
  looked up by title, author and year.
- **Books go to OpenLibrary, not Crossref.** Crossref is built for articles, so
  searching it for a book title tends to return an article *about* that book, which
  matches on title and year and looks like a clean hit. Books get an ISBN instead.

## Choosing where the JSON files go

`RAW_JSON_FILE` and `RESOLVED_JSON_FILE` at the top of `main.py` set the two
outputs. When you call `extract_citations_to_json` yourself, its `output_path=`
argument does the same; with no path given the file is named after the PDF, so
`thesis.pdf` becomes `thesis_citations.json` beside it. Relative paths resolve
from the folder you run `python` from, missing folders are created, and the full
path is printed each time a file is written.

## Automatic model switching

Free tiers run out. Rather than fail, the tool walks your list: it starts on the
first model and, when one reports it is rate limited, out of quota or temporarily
overloaded (HTTP 429 or 503), moves to the next model in that block, then to the
next block.

```toml
[[providers]]
name = "groq"
base_url = "https://api.groq.com/openai/v1"
key_env = "GROQ_API_KEY"
models = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]

[[providers]]
name = "ollama"
base_url = "http://localhost:11434/v1"
key = "ollama"
models = ["qwen3:4b"]
```

Four things worth knowing:

- **Switching only, never back.** A model that ran out of capacity is not asked
  again for the rest of the run, so you pay the failure once, not per chunk.
- **A local model is the safety net.** Ollama never rate limits, so putting it last
  means a busy free tier cannot stop the audit.
- **Bad keys fail loudly.** A rejected key or an unknown model name is not a
  capacity problem, so it stops the run instead of quietly degrading every chunk.
- **Blank key means skip, not error.** Keep unused providers in the file; they are
  ignored until you paste a key in.

### Seeing the switches

Every switch is logged with the provider's own reason, whether or not `DEBUG` is
on, so a switched run is never mistaken for a clean one:

```
WARNING: Model switch: groq/openai/gpt-oss-120b -> ollama/qwen3:4b (Error code: 429 - rate limit reached)
```

`main.py` has a `DEBUG` toggle at the top that adds the priority order and which
model answered each chunk:

```
DEBUG = True
```

```
  model priority order: groq/openai/gpt-oss-120b -> ollama/qwen3:4b
  [1/3] asking groq/openai/gpt-oss-120b
  !! model switch: groq/openai/gpt-oss-120b -> ollama/qwen3:4b
     reason: Error code: 429 - rate limit reached
```

## Choosing models

The models live in `[[providers]]` blocks in `config.toml`, in priority order: the
first model of the first usable block answers, and a rate limit or outage (HTTP 429
or 503) moves to the next one without losing the run. Every provider listed here
gives a free key and states that it does not train on what you send it.

- **Ollama** — runs on this computer. No account, no cost, and nothing leaves the
  machine, so it cannot train on your documents. This is the block that ships
  active. Start it with `ollama serve` and pull the model once with
  `ollama pull qwen3:4b`. Its context window decides whether it is fast: start the
  server with `OLLAMA_CONTEXT_LENGTH=16384` (`setx OLLAMA_CONTEXT_LENGTH "16384"`
  on Windows, then reopen Ollama), or the KV cache spills onto the CPU and even a
  trivial prompt takes half a minute. A 4B model suits an 8 GB card; an 8B model
  does not fully fit and is slower overall.
- **Groq** — free tier, no credit card, no training on requests. Key:
  <https://console.groq.com/keys>. Uncomment its block in `config.toml`.
  `max_completion_tokens` is required there: its gpt-oss models reason before they
  answer and would otherwise spend the provider's whole default allowance thinking,
  returning no JSON at all. Groq's gpt-oss models reject
  `reasoning_effort = "none"` with a 400 — they take only `low`, `medium`, `high`.
- **OpenRouter** — its `:free` models are served only by providers that may train
  on your text, which this project rules out, so it is not included. Paid models
  can be used with `extra_body = { provider = { data_collection = "deny" } }` to
  refuse training outright. Key: <https://openrouter.ai/keys>.
- **Cloudflare Workers AI** — free daily allowance; states it does not train on or
  share your content. Its endpoint includes your account id, so set
  `base_url = "https://api.cloudflare.com/client/v4/accounts/<ACCOUNT_ID>/ai/v1"`
  and take the model names from
  <https://developers.cloudflare.com/workers-ai/models/>.

Any other OpenAI-compatible endpoint works the same way: add a block with its
`base_url` and model names.

Availability on a free tier changes as providers rotate model versions, so treat
the names in `config.toml` as a starting point rather than a guarantee. Two rules
keep the list working over time:

- **Pin an explicit version, not a `-latest` alias.** An alias resolves to whatever
  is newest at request time, so it inherits that version's congestion and can
  change under you mid-run.
- **Keep at least two fallbacks after your first choice.** Models become
  unavailable, and a single-entry list has nowhere to fall back to.

To use a different service, add a `[[providers]]` block for it. Any
OpenAI-compatible endpoint works.

A model that returns HTTP 404 is not on your account's tier, and one that returns
HTTP 503 is congested rather than unusable. Both are worth swapping out of the
list when you see them consistently.

## What the output looks like

Function one copies what the PDF printed, field for field:

```json
[
  {
    "id": "r3",
    "name": "How do personality, team processes and task characteristics relate to job satisfaction and software quality?",
    "authors": "Silvia T. Acuña, Marta Gómez, Natalia Juristo",
    "correctAuthors": null,
    "year": "2009",
    "correctYear": null,
    "source": "10.1016/j.infsof.2008.08.006",
    "foundSource": true,
    "rawText": "[1] Silvia T. Acuña, Marta Gómez, and Natalia Juristo. 2009. How do personality, team processes and task characteristics relate to job satisfaction and software quality? _Information and Software Technology_ 51, 3 (2009), 627-639. doi:10.1016/j.infsof.2008.08.006"
  }
]
```

Function two keeps every printed field, fills the correction fields from the
record it found, brings `name` and `source` up to the verified values, and
replaces `rawText` with a note saying what was checked and what changed:

```json
{
  "id": "r3",
  "name": "How do personality, team processes and task characteristics relate to job satisfaction and software quality?",
  "authors": "Silvia T. Acuña, Marta Gómez, Natalia Juristo",
  "correctAuthors": "Silvia T. Acuña, Marta Gómez, Natalia Juristo",
  "year": "2009",
  "correctYear": "2009",
  "source": "https://doi.org/10.1016/j.infsof.2008.08.006",
  "foundSource": true,
  "rawText": "Verified via crossref-doi (confidence 1.00). Corrections: source corrected to https://doi.org/10.1016/j.infsof.2008.08.006."
}
```

Being left unresolved is the normal, correct outcome for anything the tool
cannot verify. It never invents a link, because a wrong link is worse than none.

## Guessed matches

Reference lists are often typed from memory, so a citation can misspell a title or
print the wrong year. When the strict pass rejects every candidate, the tool makes
one deliberately forgiving second attempt: a larger candidate pool, a lower
confidence bar, and a much wider tolerance for year disagreements.

Anything that forgiving pass finds is marked in the note instead of passing as
verified: the entry's `rawText` starts with `GUESS (not verified)` rather than
`Verified`, together with the confidence and the reason it is only a guess. A
guess is a starting point for your own search, not something to cite directly.

## Books

A reference list citing a book is citing something Crossref is not built to describe.
A Crossref search for "Naturalistic Inquiry" returns a 1985 journal article that
reviews the book: same title, same year, wrong work entirely, and a confident-looking
match on every field the resolver checks.

Books are therefore resolved through [OpenLibrary](https://openlibrary.org) instead,
and reported with an ISBN and a link to the right edition. A book is recognised by an
ISBN printed in the entry. If OpenLibrary has nothing, the reference is reported
unresolved with the reason, rather than being allowed to pick up a
plausible-looking article DOI.

Turn it off with `[resolution] books = false` if you would rather everything went
through Crossref.

## Ligatures in the PDF

Many academic PDFs are typeset with fonts that draw `fi`, `fl`, `ff` and `ffi` as
single shapes, and give each one a character code of its own. Text extractors
decode those codes against the font's base encoding, so the ligature comes out as
punctuation instead: this project's example PDF extracts as `bene!ts` and
`re#exive` rather than `benefits` and `reflexive`.

The tool reads each font's own encoding and repairs the text. Two details make it
reliable:

- **The mapping is per font, not per document.** In the example PDF, code 33 means
  `fi` in the roman typeface and `ff` in the italic one, so `bene!ts` and `a!ect`
  are both correct as extracted. A single substitution table gets half the words
  wrong whichever way it is applied.
- **Only a code with a letter on each side is repaired**, and only to a spelling the
  document really contains. A `#` opening a Markdown heading and a `|` holding a
  table together have no letter beside them, so they survive untouched.

The repaired text is what the model reads, so it affects extraction quality
directly. This is handled inside `pdf_text.py` and needs no configuration.

## Cost

Free. Every provider listed above gives a free key or runs on your own machine, so
you are limited by request rate rather than money. Crossref and OpenAlex are free
too. Sending your email as `[resolution] mailto` gets you into Crossref's polite
pool, which has the higher limits.

## How it fits together

```
main.py                     sets PDF_FILE and runs the two steps
config.toml                 your key, model, prompts and settings
citation_audit/
    config.py               reads config.toml
    extract.py              function one: the model reads the bibliography, writes JSON
    verify.py               function two: looks one citation up, fills the corrections
    pdf_text.py             reads the PDF, splits it into chunks, repairs ligatures
    model_router.py         tries models in priority order, records every switch
    llm_client.py           talks to one model, forces structured JSON back
    resolve.py              matches citations against Crossref and OpenAlex
    books.py                resolves books through OpenLibrary, by ISBN
    models.py               the data shapes
    errors.py               the error types
```

The chain: `pdf_text` extracts text, `extract` asks the model for citations as
JSON, `resolve` and `books` check each one against Crossref or OpenLibrary, and
`verify` folds the answers back into the JSON.

Two documents go deeper:

- [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md) walks the whole run step by step,
  including the resolution rules and why each one exists.
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) covers working on the project: how to
  run it, how to check a change, and the conventions the code follows.

## Troubleshooting

**`config.toml not found`** — the file ships with the project and holds no
secrets, so restore it: `git checkout config.toml`.

**`No usable model in config.toml`** — every `[[providers]]` block has a blank
key, or lists no models. Set the environment variable named by the block's
`key_env`, or delete the blocks you do not need.

**`HTTP 400 ... Please pass a valid API key`** — the provider rejected the key.
Check you pasted the whole thing with no spaces, that the environment variable
named by `key_env` is set (and you opened a new terminal after setting it), and
that `base_url` points at that provider.

**`HTTP 503 ... high demand`** — the model is congested rather than broken. The run
moves to the next model in the list by itself; the `Model switch` lines in the log
show whether that happened. To stop it happening, reorder `models` so a less busy
model comes first.

**`HTTP 404` on a model name** — the model is not available on your account's tier.
Replace it with one that is; see [Choosing models](#choosing-models).

**`No text could be read from this PDF`** — it is a scan. Run OCR on it first.

**Extracted text contains stray punctuation inside words**, such as `bene!ts` or
`re#exive`. That is a ligature the PDF's fonts draw as one shape; see
[Ligatures in the PDF](#ligatures-in-the-pdf). Confirm whether the PDF is the cause
by extracting it directly and comparing, since a damaged scan looks similar.

**Everything is unresolved** — normal for older or non-indexed venues. Lower
`[limits] match_threshold` to accept weaker matches, at the cost of some wrong
matches.

**Accents are missing from a few words** — Google's OpenAI-compatible endpoint
intermittently returns a NUL character where an accented letter belongs, so the
letter is lost before the tool ever sees it. Damaged characters are stripped and the
run reports how many were dropped. Re-running is
usually enough, since it is intermittent. Names are read from the PDF by the model,
so accents are otherwise preserved correctly.

**`HTTP 429 ... quota`** — you hit a free tier's rate limit or daily quota. The run
moves to the next model by itself; if every model is throttled, wait for the limit
to reset or move to another provider.

## Further reading

- [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md) — the whole run, step by step.
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — working on the project.
- [`specs/pdf-citation-audit.md`](specs/pdf-citation-audit.md) — the original
  specification, including the decisions behind the design.

## Not in scope

No OCR, no GUI, no batch processing, and no support for reference lists in images.
