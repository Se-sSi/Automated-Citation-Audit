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

Two things to install: this project's Python dependencies, and a local model for
Ollama to run. Nothing else is needed — no account, no API key, no cost.

**1. Python 3.11 or newer.** Check with `python --version`; if it is missing, get it
from <https://www.python.org/downloads/>. From this project's folder:

```bash
pip install -r requirements.txt
```

**2. Ollama.** Download and install it from <https://ollama.com/download>, or on
Windows run this in PowerShell:

```powershell
irm https://ollama.com/install.ps1 | iex
```

Then pull the model the project ships with, `qwen3:4b`, and start the server:

```bash
ollama pull qwen3:4b
ollama serve
```

`ollama serve` keeps running in its own window, so leave it open. On Windows and
macOS the installer also runs Ollama in the background, in which case `ollama serve`
only needs running if the background copy is not up.

**3. Give the model enough context.** Ollama defaults to a small context window
(4k on most machines), while a full request here — the prompt, a chunk of the
bibliography, and the model's answer — runs well past that, so the model has to be
told to allow more. Use **16384**.

The reliable way to set it is **inside the Ollama app**, because that setting is what
the app passes to the server every time it starts:

1. Open the Ollama tray/menu-bar app and go to its **Settings**.
2. Find the **context length** slider or field and set it to **16384**.
3. Restart the app (quit it from the tray, then start it again).

On Linux there is no tray app; set the variable before starting the server instead:

```bash
export OLLAMA_CONTEXT_LENGTH=16384
ollama serve
```

Setting only the environment variable on Windows or macOS is **not enough by itself**:
the tray app starts the server with its own environment, so a `setx
OLLAMA_CONTEXT_LENGTH "16384"` is ignored until the app itself is told the value (its
Settings) or is fully quit and relaunched from a shell that already has the variable.
That is why the context can look set and still come back as `262144` after a restart.

Confirm it worked — the `CONTEXT` column must read `16384` and `PROCESSOR` should be
`100% GPU` (a little CPU offload is fine on a smaller card):

```bash
ollama ps
```

If it still shows `262144` and a mostly-CPU split, the model is loaded at the old
window; force a reload and check again:

```bash
ollama stop qwen3:4b
ollama ps
```

## Setup

That is the whole setup: `config.toml` ships with the Ollama block already active, so
`python main.py` uses `qwen3:4b` with no further editing. Step 3 above is what makes
that work — without it the run spills onto the CPU or fails part-way through a long
bibliography.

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
2. `resolve_single_citation` looks each citation up and rewrites
   `RESOLVED_JSON_FILE` after every lookup, the same way. Both files are keyed by
   the same citation id, so each printed entry sits beside its catalogue record.

Extraction narrows the document to its bibliography first: it looks for a
`References` or `Bibliography` heading and sends only the pages from there on, which
is faster and much less likely to invent an entry from body prose. If the PDF has no
such heading, extraction stops before any model request, writes an empty object,
and the run exits successfully — an exam paper or a body-text-only document is never read
as a bibliography. The log line `used the reference section only (N of M page(s))`
shows when the narrowing happened. Call `extract_citations_to_json(...,
reference_only=False)` to audit an unlabelled list and send the whole document.

Both functions are importable, so your own code can run the same two steps:

```python
import json
from pathlib import Path

from citation_audit import extract_citations_to_json, load, resolve_single_citation
from citation_audit.verify import make_resolvers

path = extract_citations_to_json("thesis.pdf", "extracted.json")
citations = json.loads(Path(path).read_text(encoding="utf-8"))

settings = load()
link_resolver, book_resolver = make_resolvers(settings)
checked = {}
for citation_id, citation in citations.items():
    checked.update(
        resolve_single_citation(
            {**citation, "id": citation_id},
            settings=settings,
            link_resolver=link_resolver,
            book_resolver=book_resolver,
        )
    )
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
| `[[providers]] key_env` | Name of the environment variable holding the API key. Local endpoints need none. |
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
| `[resolution] openalex_key_env` | Optional. Environment variable holding the OpenAlex key. Anonymous requests work; a key raises the daily budget. |
| `[resolution] books` | Resolve books through OpenLibrary. Default `true`. |

## How a reference gets its link

Resolution is deliberately picky, because a wrong link that looks right is worse than
no link at all. A candidate has to agree with the citation on enough to be called
verified, and anything less is reported as a guess or left unresolved.

- **A printed DOI is checked, not trusted.** Reference lists carry typos, and a DOI
  that resolves can still belong to a different paper. The record is compared with
  the citation first; if it disagrees, the DOI is rejected with an explanation and
  the search starts over.
- **A DOI Crossref does not hold does not end the search.** OpenAlex is asked for the
  same DOI, and the reference is still looked up by title, author and year.
- **OpenAlex is the fallback for everything Crossref misses.** A strict Crossref pass
  that finds nothing is followed by an OpenAlex search, then by Crossref's forgiving
  pass. OpenAlex indexes books and chapters that Crossref does not, and its records
  face the same strict matching rules. It answers anonymous requests, so no key is
  needed.
- **Books go to OpenLibrary first, not Crossref.** Crossref is built for articles, so
  searching it for a book title tends to return an article *about* that book, which
  matches on title and year and looks like a clean hit. Books get an ISBN instead.
  When OpenLibrary finds nothing, OpenAlex gets a turn, then a strict Crossref pass.
- **A venue mismatch demotes the match to a guess.** A conference paper and its
  journal version share a title and authors, so the venue is what tells them apart.
  A record from a different venue is still reported, but as a guess with the mismatch
  spelled out.

- **A catalogue's text is decoded before it is shown.** Records sometimes carry HTML
  escapes, and publishers occasionally escape them twice: Crossref holds
  `&amp;#x201C;Active listening&amp;#x201D;` where the title begins and ends with a
  curly quote. Other records carry inline markup such as `<i>` or `<sub>`. The title,
  author and venue taken from a record are unescaped and stripped of markup, so the
  output shows the text the record means and the match is scored against it too.

Every accepted record reports which catalogue produced it, how it was found and what
kind of work it is; the lookup fields are described under
[What the output looks like](#what-the-output-looks-like).

## Choosing where the JSON files go

`RAW_JSON_FILE` and `RESOLVED_JSON_FILE` at the top of `main.py` set the two
outputs. When you call `extract_citations_to_json` yourself, its `output_path=`
argument does the same; with no path given the file is named after the PDF, so
`thesis.pdf` becomes `thesis_extracted.json` beside it. Relative paths resolve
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
models = ["qwen3:4b"]
```

Eight things worth knowing:

- **Switching only, never back.** A model that ran out of capacity is not asked
  again for the rest of the run, so you pay the failure once, not per chunk.
- **A local model is the safety net.** Ollama never rate limits, so putting it last
  means a busy free tier cannot stop the audit.
- **Bad keys fail loudly.** A rejected key or an unknown model name is not a
  capacity problem, so it stops the run instead of quietly degrading every chunk.
- **An unset variable means skip, not error.** Keep unused providers in the file;
  they are ignored until the environment variable named by `key_env` is set.
- **An unreachable endpoint is skipped too.** A refused connection or a timeout moves
  to the next model. If none answer, the run stops with one line naming the endpoints
  it tried and what to start, instead of a connection traceback.
- **A too-large request is split, a rate limit is not.** A size or context refusal
  (HTTP 413 without a rate-limit body, or a context-length message) halves the page
  group and retries, because another model would receive the same oversized request.
  A single page with no reference boundary to split on stops with an explanation
  instead of silently losing its entries. A 413 that reports a per-minute token
  budget (`rate_limit_exceeded`, as Groq's free tier does) is a rate limit: the run
  moves to the next model, whose budget is separate.
- **A rate limit moves on immediately.** The request is not retried on the same key,
  because a provider's `Retry-After` can be a minute and the next model does not have
  to wait for it.
- **A model that answers with nothing usable is skipped too.** A reasoning model that
  spends its whole answer allowance thinking, refuses, or returns output that does not
  match the schema is a problem with that model, so the run moves to the next one
  instead of stopping. If no model can answer, the run stops with one message naming
  them and the last reason.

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
  active, running `qwen3:4b`; [Install](#install) has the full setup. Its context
  window decides whether it is fast: at the default 4k the KV cache spills onto
  the CPU and even a trivial prompt takes half a minute, so raise it to `16384` in
  the app's Settings — see [Install](#install) step 3. A 4B model suits an 8 GB
  card; an 8B model does not fully fit and is slower overall. Any other pulled model
  works too — put its name in `models` in `config.toml`.
- **Groq** — free tier, no credit card, no training on requests. Key:
  <https://console.groq.com/keys>. Uncomment its block in `config.toml`.
  `max_completion_tokens` is required there: its gpt-oss models reason before they
  answer and would otherwise spend the provider's whole default allowance thinking,
  returning no JSON at all. Set `reasoning_effort = "low"` as well: without it the
  model can spend the 16k allowance thinking and cut off a dense bibliography page,
  losing every reference on it. Groq's gpt-oss models reject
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
`base_url` and model names. It must support schema-enforced JSON output
(`response_format`); Ollama and Groq do, and an endpoint that does not is rejected
with the provider's own error.

Availability on a free tier changes as providers rotate model versions, so treat
the names in `config.toml` as a starting point rather than a guarantee. Two rules
keep the list working over time:

- **Pin an explicit version, not a `-latest` alias.** An alias resolves to whatever
  is newest at request time, so it inherits that version's congestion and can
  change under you mid-run.
- **Keep at least two fallbacks after your first choice.** Models become
  unavailable, and a single-entry list has nowhere to fall back to.

A model that returns HTTP 404 is not on your account's tier, and one that returns
HTTP 503 is congested rather than unusable. Both are worth swapping out of the
list when you see them consistently.

## Repeatable results

Most of the pipeline is deterministic: the PDF text, the page chunks, the ids, the
catalogue lookups and the JSON writing depend only on the input files. The model is
the one part that can differ between two runs or two machines. It is called at
temperature 0, which makes it stable in practice, but no provider promises
bit-for-bit identical output.

What changes the result, and what to do about it:

- **A different model answers.** Each model phrases and splits entries its own way,
  so a run that fell back to a second model is not the same run. The switch is always
  logged (`Model switch: ...`) and `DEBUG` shows which model answered each chunk. To
  compare runs, keep the same first model and do not edit the PDF between them.
- **A key's per-minute budget differs.** Groq's free tier gives every model its own
  token and request limits, so the same config can answer from `gpt-oss-120b` on one
  machine and fall back to `gpt-oss-20b` on a busier account. To pin the result,
  leave one model in `[[providers]] models`; to keep a run alive, keep the fallbacks.
- **A provider releases a new model version.** A floating alias or a retired version
  changes the model under you, so use an explicit model name (see above).
- **The PDF or `config.toml` differs.** A different `[limits] chunk_tokens`, prompt
  or input file is a different request, so it can produce a different list.

The dependencies are pinned in `requirements.txt`, and `pymupdf4llm` pins the `pymupdf`
version it reads PDFs with, so the extracted text itself does not drift between
machines.

## What the output looks like

Both files are JSON objects keyed by citation id (`"r1"`, `"r2"`, ...). One
reference has one key in each file, so the printed entry and its catalogue record
can be compared side by side. Function one writes the printed fields under
`extracted*` names; function two writes what the catalogue says under `lookup*`
names. Neither file repeats the other's values.

Function one copies what the PDF printed, field for field. The field rules are the
`[prompt]` text in `config.toml` (both `system` and `task`) and the `RawCitation`
descriptions in `citation_audit/models.py`; in short: author names keep the given
names and initials they are printed with, the venue is the name alone, and
`extractedRawText` starts at the printed bracketed number when the entry has one,
otherwise at its first printed character, with no Markdown bullet.

Markdown emphasis is handled field by field: `extractedName`, `extractedAuthors`
and `extractedVenue` have it stripped, while `extractedRawText` keeps the entry
exactly as the text view shows it. That is why the example below keeps its
underscores inside `extractedRawText` and has none in the fields above it:

```json
{
  "r1": {
    "extractedName": "How do personality, team processes and task characteristics relate to job satisfaction and software quality?",
    "extractedAuthors": "Silvia T. Acuña, Marta Gómez, Natalia Juristo",
    "extractedYear": "2009",
    "extractedVenue": "Information and Software Technology",
    "extractedSource": "10.1016/j.infsof.2008.08.006",
    "extractedRawText": "[1] Silvia T. Acuña, Marta Gómez, and Natalia Juristo. 2009. How do personality, team processes and task characteristics relate to job satisfaction and software quality? _Information and Software Technology_ 51, 3 (2009), 627-639. doi:10.1016/j.infsof.2008.08.006"
  }
}
```

Function two looks each entry up and writes what the matched record says under the
same key. Every `lookup*` value comes from the catalogue: when nothing matched,
they are all blank (`""`, with `lookupConfidence` null) rather than repeating the
printed values, which are already in the extracted file. `lookupInfo` is the
code-written audit note saying what was checked and what changed:

```json
{
  "r1": {
    "lookupName": "How do personality, team processes and task characteristics relate to job satisfaction and software quality?",
    "lookupAuthors": "Silvia T. Acuña, Marta Gómez, Natalia Juristo",
    "lookupYear": "2009",
    "lookupVenue": "Information and Software Technology",
    "lookupSource": "https://doi.org/10.1016/j.infsof.2008.08.006",
    "lookupInfo": "Verified via crossref-doi (confidence 1.00). Corrections: source corrected to https://doi.org/10.1016/j.infsof.2008.08.006.",
    "lookupDatabase": "Crossref",
    "lookupMethod": "doi",
    "lookupSearch": "10.1016/j.infsof.2008.08.006",
    "lookupConfidence": 1.0,
    "lookupType": "article"
  }
}
```

The six extracted fields:

- `extractedName`, `extractedAuthors`, `extractedYear`, `extractedVenue` and
  `extractedSource` are the printed values. `extractedSource` is the DOI or URL
  exactly as printed; function two is what turns it into a link.
- `extractedRawText` is the entry verbatim, starting at its printed number.
- `extractedYear` is always a string, never a number, so a stray value cannot break
  the file.

The eleven lookup fields:

- `lookupName`, `lookupAuthors`, `lookupYear`, `lookupVenue` and `lookupSource` are
  the record's own values. `lookupVenue` is the record's container or publisher
  name, and `lookupSource` is the record's DOI link, landing page or open-access
  PDF, in that order of preference. All five are blank when nothing matched.
- `lookupInfo` is the audit note: `Verified ...`, `GUESS (not verified) ...`, or
  `Unresolved: ...`, followed by any corrections relative to the printed entry.
- `lookupDatabase` is the catalogue that produced the accepted record: `Crossref`,
  `OpenAlex`, or `OpenLibrary`. Blank when nothing matched.
- `lookupMethod` is how it was found: `doi`, `isbn`, `title`, `bibliographic` or
  `url`. Blank when nothing matched.
- `lookupSearch` is the exact DOI, ISBN or query string sent to the catalogue.
- `lookupConfidence` is the numeric final score, after any venue discount or guess
  penalty; `null` when nothing matched.
- `lookupType` is the record's kind of work: `article`, `conference-paper`, `book`,
  `book-chapter`, `thesis`, `report`, `preprint`, `webpage`, `other` or `unknown`.

The keys are written in bibliography order, but a JSON object has no guaranteed
order, so read the ids rather than relying on position: the `id` inside each key is
`r` plus the number the PDF prints (`r12`). A list with no printed numbers is
numbered in page order (`r1`, `r2`, ...), continuing across requests, so the
numbering stays consistent from page to page. Only numbers actually printed in the
document count: a number the model adds to an unnumbered list is ignored, and the
ids still run `r1`, `r2`, ... If the same number is printed twice, the second entry
keeps its id with a letter suffix (`r12b`) instead of replacing the first.
References are never merged or dropped; the only exception is one entry a page
boundary cut in half, which is put back together as the single reference it is.
The entries read in the order the manuscript prints them: each page's entries are
ordered by their printed number, or by where their text starts when the page prints
no numbers, and the pages keep their document order. This matters because a
two-column page can reach the text column by column, so the printed order is not
always the order the text arrives in.

Being left unresolved is the normal, correct outcome for anything the tool
cannot verify. It never invents a link, because a wrong link is worse than none.

## Guessed matches

Reference lists are often typed from memory, so a citation can misspell a title or
print the wrong year. When the strict pass rejects every candidate, the tool makes
one deliberately forgiving second attempt: a larger candidate pool, a lower
confidence bar, and a much wider tolerance for year disagreements.

Anything that forgiving pass finds is marked in the note instead of passing as
verified: `lookupInfo` starts with `GUESS (not verified)` rather than `Verified`,
together with the confidence and the reason the strict pass let it through. A guess
is a starting point for your own search, not something to cite directly.

## Books

A reference list citing a book is citing something Crossref is not built to describe.
A Crossref search for "Naturalistic Inquiry" returns a 1985 journal article that
reviews the book: same title, same year, wrong work entirely, and a confident-looking
match on every field the resolver checks.

Books are therefore resolved through [OpenLibrary](https://openlibrary.org) instead,
and reported with an ISBN and a link to the right edition. A book is recognised by an
ISBN printed in the entry, or by a publisher's name or edition note in its venue. If
OpenLibrary has nothing, the reference is reported unresolved with the reason, rather
than being allowed to pick up a plausible-looking article DOI.

Turn it off with `[resolution] books = false` only if you would rather everything went
through Crossref. That also switches off the book detector, not just the OpenLibrary
lookup, so a reference list full of books will pick up the very article-about-the-book
matches this section warns about.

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
pool, which has the higher limits. OpenAlex answers anonymous requests; a key set
through `[resolution] openalex_key_env` only raises its daily budget.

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
    llm_client.py           talks to one model, returns schema-enforced JSON
    resolve.py              matches citations against Crossref and OpenAlex
    books.py                resolves books through OpenLibrary, by ISBN
    models.py               the data shapes
    errors.py               the error types
```

The chain: `pdf_text` extracts text, `extract` asks the model for citations as
JSON, `resolve` and `books` check each one against Crossref, OpenAlex or OpenLibrary,
and `verify` folds the answers back into the JSON.

## Troubleshooting

**`Connection error` / `Connection refused` on the first run** — Ollama is not
running, or not on the port `config.toml` expects. Start it with `ollama serve`
(or launch the Ollama app) and check `http://localhost:11434` responds. See
[Install](#install).

**`model "qwen3:4b" not found`** — the model was never pulled. Run
`ollama pull qwen3:4b`, then check it is listed with `ollama list`. Any name shown
there can go in `models` in `config.toml`.

**The run works but is very slow, or fails on a long bibliography** — Ollama is
almost certainly using too small a context. Raise it to `16384` in the Ollama app's
Settings, restart the app, and confirm with `ollama ps` that `CONTEXT` reads `16384`;
see [Install](#install) step 3.

**`ollama ps` shows `CONTEXT 262144` (or another large number), not `16384`** — the
server started before the new setting was in place, and the tray app is what starts
it. Set the value in the app's Settings rather than only in the environment, then
quit and reopen the app; a `setx` on its own is not enough, because the app passes
its own environment to the server. A loaded model keeps the old window until it is
reloaded, so run `ollama stop qwen3:4b` and check again. See
[Install](#install) step 3.

**`config.toml not found`** — the file ships with the project and holds no
secrets, so restore it: `git checkout config.toml`.

**`No usable model in config.toml`** — the environment variable named by a block's
`key_env` is not set, or a block lists no models. Set it, or delete the blocks you
do not need. A local endpoint needs no key. An inline `key` line is rejected on
purpose: keys live in the environment only.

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

**Accents are missing from a few words** — first check the PDF's own text layer: a
damaged font encoding can deliver `Acu�a` before the model is involved. The tool
writes what the layer contains, including `�`, so the loss is visible rather than
hidden. Some endpoints additionally return a NUL where an accent belongs; those
unwritable characters, and any lone surrogate, are stripped and the run reports how
many. Valid accented characters are always written literally, never as `\u` escapes.

**The output is an empty object** — the PDF had no `References` or `Bibliography`
heading, so nothing was sent to the model. If the list is unlabelled, call
`extract_citations_to_json(..., reference_only=False)`. An empty object is not
written just because a model failed on a reference section that prints numbers: that
answer is retried, then split into smaller requests, and finally stops with an error
naming the page instead.

**`Could not reach any configured model endpoint`** — nothing answered. Start the
local server (`ollama serve`) or set the key for another provider; the message lists
the endpoints it tried and the last error.

**`HTTP 429 ... quota`** — you hit a free tier's rate limit or daily quota. The run
moves to the next model by itself; if every model is throttled, wait for the limit
to reset or move to another provider.

**`Every configured model failed to return a usable citation list`** — each model
answered with nothing the tool can use: a reasoning model that spent its whole
`max_completion_tokens` thinking, a refusal, or output that did not match the schema.
The message names the models and the last reason. Raise `max_completion_tokens` for
that provider, remove the model that cannot answer, or add another provider.

## Not in scope

No OCR, no GUI, no batch processing, and no support for reference lists in images.

## License

MIT — see `LICENSE` in the repository root.
