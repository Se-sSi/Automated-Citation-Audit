# PDF Citation Audit

Give it a PDF. It finds every work the document cites, looks each one up in
Crossref or OpenLibrary, and writes a plain-text report saying which references it
could verify and which it could not.

```
python main.py
```

Set `PDF_FILE` at the top of `main.py` first. To send the report somewhere else,
set `OUTPUT_FILE` next to it, or `[output] path` in `config.toml`. Left alone,
the report is written next to the PDF as `thesis_citations.txt`.

## Install

Python 3.11 or newer.

```bash
pip install -r requirements.txt
```

## Setup

Everything is configured in one file, `config.toml`.

```bash
copy config.example.toml config.toml     # Windows
cp config.example.toml config.toml       # macOS or Linux
```

Then open `config.toml` and paste your key into the first `[[providers]]` block.
Get a free Gemini key at <https://aistudio.google.com/apikey>.

`config.toml` is in `.gitignore`, so your key is never committed.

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

That is the whole program. `main.py` calls `audit_pdf` and prints where the
report was written, next to the PDF as `<name>_citations.txt`.

Anything you would otherwise pass on a command line is an argument to
`audit_pdf`:

```python
from citation_audit import audit_pdf

report = audit_pdf(
    "thesis.pdf",
    output_path="out.txt",   # where to write the report
    max_pages=3,             # quick trial run on a long document
    debug=True,              # show model order and any switching
)
```

Anything you would otherwise put in an environment variable belongs in
`config.toml` instead, and applies to every call.

`audit_pdf` reads `config.toml` for everything. You can still override the model
or the endpoint per call with `model=` and `base_url=`.

## The config file

Everything lives in `config.toml`. The models you have keys for go in a list of
`[[providers]]` blocks, each with its models in priority order.

| Setting | What it does |
| --- | --- |
| `[[providers]] name` | Label for this service, shown in logs and reports. |
| `[[providers]] key` | **Required to use the block.** A blank key skips the block. |
| `[[providers]] base_url` | Endpoint. Any OpenAI-compatible URL. |
| `[[providers]] models` | That service's models, best first. |
| `[prompt] system` | Sent as the system message. How the model should answer. |
| `[prompt] task` | Sent with the document. What to look for. **Edit this one.** |
| `[limits] chunk_tokens` | Text per request, in tokens. Default `3000`; `0` = one request. |
| `[limits] match_threshold` | Confidence needed to call a link verified. Default `0.75`. |
| `[resolution] mailto` | Your email. Unlocks Crossref's polite pool. Recommended. |
| `[resolution] openalex_key` | Optional. Adds open-access PDF links. |
| `[resolution] books` | Resolve books through OpenLibrary. Default `true`. |
| `[output] path` | Where to write the report. Empty means next to the PDF. |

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
- **A record from the wrong venue is demoted.** Two papers by the same team a year
  apart can share a title and an author list, and only the venue tells them apart.
- **Two references cannot keep the same DOI.** If a conference paper and its journal
  version both claim one DOI, the weaker match is flagged and told which reference it
  collided with.

## Choosing where the report goes

Three places, in order of precedence:

1. `audit_pdf(..., output_path=...)` when you call it from Python
2. `OUTPUT_FILE` at the top of `main.py`
3. `[output] path` in `config.toml`

If none of them is set, the report is written next to the PDF, named after it:
`thesis.pdf` becomes `thesis_citations.txt`.

```python
report = audit_pdf("thesis.pdf", output_path="reports/thesis.txt")
```

```toml
[output]
path = "reports/thesis_citations.txt"
```

Relative paths are resolved from the folder you run `python` from, the same as
`PDF_FILE`, and any missing folders are created for you. The name is used exactly
as written, so keep the `.txt`. The tool prints the full path it wrote to when it
finishes, so there is never any doubt where the file ended up.

## Automatic model switching

Free tiers run out. Rather than fail, the tool walks your list: it starts on the
first model and, when one reports it is rate limited, out of quota or temporarily
overloaded (HTTP 429 or 503), moves to the next model in that block, then to the
next block.

```toml
[[providers]]
name = "gemini"
base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
key = "your-key"
models = ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]

[[providers]]
name = "ollama"
base_url = "http://localhost:11434/v1"
key = "ollama"
models = ["llama3.1"]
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

`audit_pdf` takes `debug=True`, and `main.py` has a `DEBUG` toggle at the top:

```
DEBUG = True
```

That prints the priority order, which model answered each chunk, and every switch
with the provider's own reason:

```
  model priority order: gemini/gemini-3.6-flash -> gemini/gemini-3.5-flash
  [1/2] asking gemini/gemini-3.6-flash
  !! model switch: gemini/gemini-3.6-flash -> gemini/gemini-3.5-flash
     reason: Quota exceeded for metric: generate_content_free_tier_requests
```

The report records it too, whether or not `DEBUG` is on, so a switched run is never
mistaken for a clean one:

```
MODEL SWITCHES (1)
------------------------------------------------------------------------------
The model configured first ran out of capacity during this run, so a
lower-priority model answered instead. Different models notice different
things, so check the result against the PDF.

  Priority:   gemini/gemini-3.6-flash -> gemini/gemini-3.5-flash

  Switched:   gemini/gemini-3.6-flash -> gemini/gemini-3.5-flash
  Reason:     Quota exceeded for metric: generate_content_free_tier_requests
```

## Choosing models

The default list is `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`,
best first. The ordering principle is: a recent flash model for quality, an
established flash model for reliability, and a smaller model as a last resort, so
a busy model costs a little accuracy rather than the whole run.

Availability on a free tier changes as providers rotate model versions, so treat
the specific names in `config.example.toml` as a starting point rather than a
guarantee. Two rules keep the list working over time:

- **Pin an explicit version, not a `-latest` alias.** An alias resolves to whatever
  is newest at request time, so it inherits that version's congestion and can
  change under you mid-run.
- **Keep at least two fallbacks after your first choice.** Models become
  unavailable, and a single-entry list has nowhere to fall back to.

To use a different service, set its `base_url` and model names in a
`[[providers]]` block. Any OpenAI-compatible endpoint works. For OpenAI itself,
set `base_url = ""` and name a model such as `gpt-4o-mini`.

A model that returns HTTP 404 is not on your account's tier, and one that returns
HTTP 503 is congested rather than unusable. Both are worth swapping out of the
list when you see them consistently.

## What the report looks like

```
==============================================================================
PDF CITATION AUDIT
==============================================================================
  Source PDF: C:\papers\thesis.pdf
  Model:      gemini-3.5-flash
  Pages:      1 of 1 read
  References: 2 found, 1 resolved, 1 unresolved

SUMMARY
------------------------------------------------------------------------------
#    Match    Year   Title
12   yes      2016   Deep Residual Learning
13   NO       2017   Attention Is All You Need

# is the number printed in the PDF's reference list, kept as printed.
Match column: yes = verified, GUESS = best effort, NO = not found.

RESOLVED REFERENCES (1)
==============================================================================
[1] Deep Residual Learning
------------------------------------------------------------------------------
  Venue:      CVPR
  DOI:        10.1109/cvpr.2016.90  (https://doi.org/10.1109/cvpr.2016.90)
  Confidence: 0.80  (matched on authors, year; via crossref-bibliographic)
  As printed: [1] He K, Zhang X. Deep Residual Learning. CVPR 2016.

UNRESOLVED REFERENCES (1)
==============================================================================
[2] Attention Is All You Need
              reason: Every candidate has the wrong publication year
                      (record years: 2025, citation says 2017).
```

Being listed as unresolved is the normal, correct outcome for anything the tool
cannot verify. It never invents a link, because a wrong link is worse than none.

## Reference numbers

Each entry is numbered with the number printed in the PDF's own reference list, not
by its position in this report, so `[12]` here is `[12]` in your document and you
can go straight to it. Brackets and trailing punctuation are dropped, so `[12]`,
`12.` and `[12]:` all read as `12`.

If the reference list is not numbered, or the model could not read a number, that
entry falls back to its position in the report. Nothing is renumbered to make a
sequence look tidy: if the PDF skips numbers, or starts at 1 and the report is
missing reference 7, both are shown as they are.

## Guessed matches

Reference lists are often typed from memory, so a citation can misspell a title or
print the wrong year. When the strict pass rejects every candidate, the tool makes
one deliberately forgiving second attempt: a larger candidate pool, a lower
confidence bar, and a much wider tolerance for year disagreements.

Anything that forgiving pass finds is reported as a **guess**, never as a verified
match:

- the summary `Match` column reads `GUESS` instead of `yes`
- a `GUESSES` line in the header counts them
- a dedicated `GUESSED MATCHES` section repeats each one with its DOI, confidence
  and the reason it is only a guess
- the entry in `RESOLVED REFERENCES` carries `Match: GUESS`

A guess is a starting point for your own search, not something to cite directly.

## Books

A reference list citing a book is citing something Crossref is not built to describe.
A Crossref search for "Naturalistic Inquiry" returns a 1985 journal article that
reviews the book: same title, same year, wrong work entirely, and a confident-looking
match on every field the resolver checks.

Books are therefore resolved through [OpenLibrary](https://openlibrary.org) instead,
and reported with an ISBN and a link to the right edition. A book is recognised by a
publisher or edition word in its venue, or by an ISBN in the entry. If OpenLibrary has
nothing, the reference is reported unresolved with the reason, rather than being
allowed to pick up a plausible-looking article DOI.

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

Free. Gemini's free tier does not charge for input or output tokens; you are
limited by request rate. Crossref and OpenAlex are free too. Sending your email
as `[resolution] mailto` gets you into Crossref's polite pool, which has the
higher limits.

## How it fits together

```
main.py                     sets PDF_FILE and calls audit_pdf
config.toml                 your key, model, prompts and settings
citation_audit/
    config.py               reads config.toml
    pipeline.py             audit_pdf, the one function that does the work
    pdf_text.py             reads the PDF, splits it into chunks, repairs ligatures
    model_router.py         tries models in priority order, records every switch
    llm_client.py           talks to one model, forces structured JSON back
    resolve.py              matches citations against Crossref and OpenAlex
    books.py                resolves books through OpenLibrary, by ISBN
    report.py               writes the text report
    models.py               the data shapes
    errors.py               the error types
```

The chain: `pdf_text` extracts text, `model_router` and `llm_client` ask the model
for citations as JSON, `resolve` and `books` check each one against Crossref or
OpenLibrary, `report` writes the result.

Two documents go deeper:

- [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md) walks the whole run step by step,
  including the resolution rules and why each one exists.
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) covers working on the project: how to
  run it, how to check a change, and the conventions the code follows.

## Troubleshooting

**`config.toml not found`** — copy `config.example.toml` to `config.toml`.

**`No usable model in config.toml`** — every `[[providers]]` block has a blank
key, or lists no models. Paste a real key into the block you want to use, or delete
the blocks you do not need.

**`HTTP 400 ... Please pass a valid API key`** — Google rejected the key. Check
you pasted the whole thing with no spaces, and that `base_url` is Google's.

**`HTTP 503 ... high demand`** — the model is congested rather than broken. The run
moves to the next model in the list by itself; check the `MODEL SWITCHES` section of
the report to see whether that happened. To stop it happening, reorder `models` so a
less busy model comes first.

**`HTTP 404` on a model name** — the model is not available on your account's tier.
Replace it with one that is; see `config.example.toml`.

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
letter is lost before the tool ever sees it. Damaged characters are stripped so the
report stays readable, and the run reports how many were dropped. Re-running is
usually enough, since it is intermittent. Names are read from the PDF by the model,
so accents are otherwise preserved correctly.

**`HTTP 429 ... quota`** — you hit Gemini's free daily request limit (20 per day
per model). Wait for the limit to reset or switch to `gemini-3.5-flash-lite`.

## Further reading

- [`docs/HOW-IT-WORKS.md`](docs/HOW-IT-WORKS.md) — the whole run, step by step.
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — working on the project.
- [`specs/pdf-citation-audit.md`](specs/pdf-citation-audit.md) — the original
  specification, including the decisions behind the design.

## Not in scope

No OCR, no PDF export of the report, no GUI, no batch processing, and no support
for reference lists in images.
