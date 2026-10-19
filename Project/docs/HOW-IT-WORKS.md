# How it works

What the program does from the moment it starts to the moment it writes the report.

For how to work on the code itself, see [`DEVELOPMENT.md`](DEVELOPMENT.md).

## The shape of it

Two functions do the work, and they are meant to be used in order:

- **`extract_citations_to_json(pdf_path, output_path)`** reads a PDF and writes a
  JSON array of the citations it finds, copied from the document.
- **`resolve_single_citation(citation)`** takes one of those citations, checks it
  against Crossref and OpenLibrary, and returns the same citation with the title and
  source corrected and the correction fields filled in.

Splitting the program in two means the expensive, model-driven reading step runs once.
The lookup step runs one citation at a time, so a caller can cache, retry or spread
those lookups out, and can re-check a citation without reading the PDF again.

```
PDF file
  │
  ├─ pdf_text.py      PDF ──▶ per-page Markdown text
  │                     └─ reference_section(): keep only the bibliography
  │
  ├─ model_router.py  try models in priority order until one answers
  │   └─ llm_client.py    text in ──▶ citations as JSON, schema-enforced
  │
  ├─ extract.py       merge duplicates ──▶ citations.json  (function one)
  │
  └─ verify.py        one citation ──▶ a checked citation (function two)
      ├─ books.py        books  ──▶ OpenLibrary ──▶ ISBN
      └─ resolve.py      works  ──▶ Crossref ──▶ DOI

pipeline.audit_pdf  the older all-in-one: both stages, one text report
report.py           resolved citations ──▶ that text report
```

`pipeline.audit_pdf` is kept so the text report and the existing checks keep working.
It runs the same two stages, unmodified, one after the other. New code should call the
two functions directly.

The single most important property: **the model reads, the code looks up.** The model
is asked only to read references out of the document and structure them. Every link in
the report comes from a real metadata record found by our own code. A language model
asked for a URL will confidently invent one, and a fabricated link is worse than no
link — it costs the user time and teaches them to distrust the report.

## The citation objects

Both functions pass citations as JSON objects with the same nine fields:

```json
{
  "id": "r1",
  "name": "Tidal Rhythms and Memory Consolidation",
  "authors": "Adam Smith, Yellow Stone",
  "correctAuthors": null,
  "year": "2014",
  "correctYear": null,
  "source": "https://arxiv.org/abs/2506.06941",
  "foundSource": true,
  "rawText": "Smith, A., Stone, Y. (2014). Tidal Rhythms. arXiv:2506.06941"
}
```

Function one fills every field from the document and leaves both correction fields
`null`. Nothing is corrected: `name`, `authors` and `year` are what the PDF says, and
`source` is the DOI or URL printed in the entry, copied as printed. `rawText` is the
whole entry, verbatim, so anything the structured fields miss is still there.

Function two fills in the corrections. `name` becomes the verified title and `source`
becomes the verified link; `authors` and `year` keep what the PDF printed, with the
record's own values placed in `correctAuthors` and `correctYear`. `rawText` is
replaced by a short note saying what was verified, what changed, and why anything
could not be resolved. `foundSource` is `true` whenever `source` is non-empty, in
both directions.

## Stage by stage

### 1. Configuration

`config.py` reads `config.toml` and returns one frozen `Settings` object. Anything not
passed to `extract_citations_to_json`, `resolve_single_citation` or the older
`audit_pdf` comes from here.

Five details matter for reliability:

- **Providers with no usable key are skipped, not rejected.** Each provider names an
  environment variable in `key_env`, and the key is read from that variable at load
  time, so secrets never live in `config.toml`. An inline `key` still works as a
  fallback, which suits a local Ollama server whose key is only a placeholder. A
  provider whose variable is unset is skipped, so a file can hold an OpenRouter block
  and a Groq block and use only the one you have a key for. Placeholder values are
  recognised rather than sent to a provider, because a placeholder comes back as an
  authentication error that looks like a wrong key.
- **Order is priority.** Providers first, then each provider's models in the order
  written. `targets` is a flat list in that order, which is exactly what the router
  walks. A provider's optional `extra_body` rides along on each request: OpenRouter
  uses it to refuse routing to providers that store or train on your data. That filter
  and a `:free` model cannot be combined — OpenRouter's free endpoints are precisely
  the ones that accept training, so the pair leaves no endpoint and comes back as
  `404 ... matching your data policy (Free model training)`. The example config
  therefore ships OpenRouter commented out, with paid no-training models ready for
  anyone who wants it.
- **A request has a timeout, except on this machine.** Each target carries a `timeout`
  in seconds, taken from the provider's own `timeout` setting (0 means never time out).
  Left unset, a remote provider waits up to 120 seconds so a hung request cannot stall
  a run, while a server on this machine — a `localhost` or `127.0.0.1` address such as
  Ollama — is given no timeout at all. A small local model can take minutes on a long
  document, and cutting it off mid-answer would be wrong.
- **A reasoning model needs a stated answer allowance.** A provider's own default for
  how much a model may write is small, and a model that reasons first can spend all of
  it thinking, returning nothing. The endpoint then reports an empty generation and the
  failure arrives as a `400 json_validate_failed`, blaming the prompt for an answer
  that never started. `max_completion_tokens` on a provider fixes this, and a backend
  with no budget set retries once with room to finish if a provider reports the cap was
  hit: 16384 on Groq's `openai/gpt-oss-120b` answered a three-page bibliography in
  about 13000 tokens.
- **Thinking can be turned off when it buys nothing.** `reasoning_effort = "none"` on a
  provider block is sent with every request. Copying entries verbatim gains nothing
  from a chain of thought, and on a local GPU every reasoning token is wall-clock time
  spent producing text the program discards — which is why the Ollama block sets it.

Invalid settings fail here with a message naming the fix, before any network call.

### 2. Text extraction

`pdf_text.py` turns the PDF into per-page Markdown. `pymupdf4llm` does the work, with
`pypdf` as a fallback; the first extractor that returns pages wins.

Markdown rather than plain text, because Markdown preserves the structure of a
reference list — headings, numbering, table structure — and that structure is what
makes extraction reliable. Per-page chunks carry page numbers, so the report can say
where a reference appeared.

**Ligature repair.** Many academic PDFs draw `fi`, `fl`, `ff` and `ffi` as single
glyphs with their own character codes. Extractors decode those against the font's base
encoding, so the ligatures surface as punctuation: `bene!ts` for *benefits*,
`re#exive` for *reflexive*.

This is handled by reading the PDF a second time in `rawdict` mode, span by span,
where the font of each character is still known:

1. Read each font's `/Differences` array to learn what its codes mean.
2. Decode each span with its own font, giving correct words.
3. Use those words as a vocabulary to repair the converted Markdown.

Two properties make this safe:

- **The mapping is per font.** In a typical document, code 33 is `fi` in the roman
  face and `ff` in the italic one. `bene!ts` and `a!ect` are both correct as
  extracted, so no single substitution table can fix both. Every meaning a page's
  fonts give a code is kept as a candidate, and the reading that produces a word the
  document actually contains is the one written.
- **Only a code with a letter on each side is touched.** That is what separates a
  ligature from punctuation sharing the character: a `#` opening a heading and a `|`
  holding a table together have no letter beside them, so they survive.

Repairing the converted text rather than replacing it keeps the headings, tables and
emphasis the converter produced. A word whose reading cannot be confirmed is left as
extracted, since a wrong repair is worse than a visible defect.

### 3. Chunking

The document is split into requests of `[limits] chunk_tokens` tokens (default 3000,
roughly four pages). Two things depend on it. A free tier measures each request
against its tokens-per-minute cap, so one enormous request can be rejected where
several small ones pass. And a model asked to copy a long reference list in a single
answer tends to skip entries in the middle of it: a short list per request is both
more complete and quicker to finish. Pages are counted with `tiktoken` when available
and a character heuristic otherwise. Either way no page is split or truncated: a page
larger than the chunk is kept whole, and a document is only broken at page
boundaries, so no reference entry is ever cut in two by a chunk boundary.

If an answer still runs out of output tokens mid-list, the truncated result is
detected and rejected rather than saved: the same pages are then requested as two
smaller halves, recursively until the list fits. Nothing is ever written without a
second attempt at the part that was cut off.

The report records when a document was split, since cross-page context is lost at the
boundary.

**Sending only the bibliography.** Before chunking, function one looks for the
reference-list heading — `References`, `Bibliography`, `Works Cited` and the like — and
keeps only the pages from there to the end. Body text cannot produce a citation, so
sending it is slower, costs tokens, and invites the model to invent an entry from a
sentence that merely mentions a work.

The heading is matched as a whole line, and the **last** match wins, because a table of
contents also lists "References" long before the section itself. The wording has to be
the entire line — "as the references show" never counts. If no heading is found, every
page is used, and if the narrowed pages produce no citations at all, the whole document
is tried once. A layout the detector does not understand therefore costs a little time,
never a missed reference.

This is controlled by `reference_only`, which is on by default. `audit_pdf` never
narrows, so its report is unchanged.

### 4. Asking the model

`model_router.py` walks the priority list. `llm_client.py` talks to whichever model is
current.

Requests use **schema-enforced structured output**: the response is parsed straight
into a Pydantic model, so explanatory prose cannot leak into the data and JSON parsing
cannot fail. A model that refuses to answer is reported as such rather than parsed.

Some OpenAI-compatible servers reject schema enforcement. That specific failure is
detected from the response detail — a bad key also arrives as an HTTP 400, so the
wording is what separates them — and the request is retried once in JSON mode with the
schema written into the prompt, still validating through Pydantic. If the endpoint
supports neither, the run stops with that fact stated. Any other error surfaces
immediately.

The same detail-reading catches a model that ran out of allowance before it could
answer: a 400 whose body says the completion cap was reached is retried once with room
to finish, rather than being reported as a bad prompt. A provider that reports the cap
even after the raise has its own `max_completion_tokens` raised in `config.toml`, which
the error names.

**Capacity errors move to the next model; configuration errors stop the run.** This
distinction is the point of the router. A rate limit, exhausted quota or congested
endpoint means *try someone else*, so the router advances to the next model, then the
next provider. A rejected key or unknown model name means *switching cannot help*, so
it raises instead of quietly degrading every later chunk.

Two subtleties in that classification:

- **Switching is forward-only.** A model that reported itself out of capacity is not
  asked again for the rest of the run, so the failure is paid once per run rather than
  once per chunk.
- **Status codes are matched as whole numbers, never as loose substrings.** A quota
  error can carry a retry delay such as `'retryDelay': '40346s'`, and a substring
  search for `403` finds it there — classifying a genuine 429 as a configuration fault
  and refusing to fail over from a run that could have continued.

Every switch is recorded and always appears in the report, whether or not `DEBUG` is
on. Different models notice different things, so a switched run should never be
mistaken for a clean one.

### 5. What the model returns

`RawCitation`, one per reference: the number as printed, title, authors, year, venue,
any printed DOI, any printed URL, the entry text verbatim, and the pages it appeared
on. Plus `CitationList`, the whole answer for one chunk.

`RawCitation.reference_number` strips surrounding punctuation, so `[12]`, `12.` and
`[3]:` all become `12`. A value too long to be a label was a misread sentence and is
dropped.

Control characters are stripped afterwards. Some OpenAI-compatible endpoints
intermittently return a NUL where an accented character belongs, so the letter is lost
before the code sees it; the run reports how many were dropped.

### 6. Merging

A reference cited on several pages, or found in several chunks, becomes one entry.
`merge_citations` folds duplicates on normalized title plus year, falling back to DOI,
filling in whichever field was missing and unioning the page numbers.

### 7. Resolution

This is where the correctness work lives. Each citation is looked up in a real
metadata API, and every result is either a link backed by a record or an explanation
of why there isn't one.

**Routing.** Books go to OpenLibrary first. Crossref is built for articles, so a
search for a book title tends to return an article *about* the book — same title, same
year, wrong work, and a convincing-looking match on every field checked. A citation is
treated as a book when its venue carries a publisher or edition word, or the entry
prints an ISBN. If OpenLibrary has nothing, Crossref gets one turn, but only a
confident one: its forgiving pass always returns *something* for a book title, and that
something is usually an article about the book.

**A printed DOI is checked, not trusted.** A DOI in a reference list is usually right,
but reference lists carry typos, and a mistyped DOI can resolve perfectly well to a
paper by other authors on a related subject. So the record the DOI points at is
compared with the citation first. Three outcomes:

| Outcome | Result |
| --- | --- |
| Crossref has no such record | No link, and the search still runs |
| The record is a dataset, peer review or similar | No link, named as not a citable work, search still runs |
| The record scores below `PRINTED_DOI_MIN_SCORE` | No link, named as a different work with its real title, search still runs |
| The record agrees | Used, with `doi` added to the fields that matched |

Falling through to a search in every failing case matters: a broken printed DOI does not
make the citation unresolvable. The third row names the title the DOI actually points
at, because a reader staring at the same wrong title in a reference list can check that
for themselves faster than they can re-search.

**Scoring.** Title carries the most weight, then authors, then year, and the specific
fields that agreed are reported. Candidates are ranked best-first, with duplicates
collapsed by DOI so a repeated record cannot look like a rival.

Candidates are rejected before scoring in two cases: records Crossref classifies as
something never cited as a work (datasets, peer reviews, standards), and records whose
type cannot stand in for a book when the citation is one.

**Year conflicts.** A candidate whose year is too far from the citation's is discarded.
If that removes every candidate, the reason names the years that were seen, since
"every candidate has the wrong year" is actionable in a way "no link" is not. A year the
citation got wrong pushes the right record down Crossref's own ranking, so only the
strict pass sends a year into the query.

**Ambiguity.** Two candidates within `AMBIGUITY_DELTA` of each other, disagreeing on
DOI, mean the evidence cannot identify one work. That is reported as unresolved rather
than decided by a coin flip.

**Venue conflict.** A record published somewhere the reference list never mentions is
evidence against it. Two papers by the same team a year apart can share their title's
main clause and their whole author list, and title similarity genuinely ranks the wrong
one higher — the venue is what separates them. A low overlap demotes the match to a
guess and names the mismatch. It never discards the candidate, because venue strings
in reference lists are unreliable and the correct record is still the best-ranked one;
only the claim about it is weakened. A venue printed entirely as an abbreviation is
excluded from the comparison, since it cannot be compared honestly.

**The forgiving second pass.** When the strict pass finds nothing good enough, one
deliberately lenient attempt runs: larger candidate pool, lower threshold, wider year
tolerance, no year in the query. Reference lists are often mistyped, and this finds
papers the strict pass rejects. Anything it produces is **always** reported as a guess,
never as verified — marked `GUESS` in the summary, repeated in its own section, and
carrying the reason it is only a guess.

**Two references cannot keep one DOI.** A conference paper and its journal version
differ by a single word, so the weaker match can take the stronger one's DOI and be
reported at full confidence. Titles are compared exactly rather than by similarity
precisely to catch that pair; the lower-scoring entry is demoted and told which
reference it collided with. A reference list citing the same work twice is legitimate,
so identical titles are left alone.

**Politeness.** Requests to Crossref and OpenLibrary are throttled, retried with
exponential backoff on 429 and 5xx, honouring `Retry-After`, and cached in memory so
a repeated reference costs nothing. Setting `[resolution] mailto` opts into Crossref's
polite pool.

**Open access PDFs.** Setting `[resolution] openalex_key` enables one extra lookup per
resolved DOI, which can add a direct link to an open-access copy of the paper. It adds
a link to the report; it never affects whether a reference counts as resolved.

A lookup that fails on one citation does not end the run. The error is recorded against
that reference and the rest of the report is written, so one network hiccup costs one
reference rather than the whole audit.

**Books specifically.** A book is matched more loosely than an article
(`BOOK_MATCH_THRESHOLD` 0.55, three years of slack), because a printed year for a book
is often the year of a particular printing rather than the first publication. The title
is searched with its subtitle, then again without it, since OpenLibrary matches title
phrases and a record with no subtitle is not found under one. An ISBN printed in the
entry wins outright over any inferred from a catalogue record. The link points at
OpenLibrary's `/isbn/` page, which resolves to the specific edition and offers lending.

### 8. Corrections and notes

This is where function two turns a resolution into the corrected citation, and it is
the last stage that differs from `audit_pdf`.

The record a lookup matched carries its own title, authors, year and venue, kept
alongside the citation rather than replacing it. That is what makes a correction
possible: the two are compared, and the difference is reported. It also means
`audit_pdf` can print the record's year while the citation keeps its own.

- `name` takes the verified title, because the object has no `correctName` slot.
- `source` takes the verified link. When nothing was found, a source the PDF printed
  is kept instead, and a bare DOI is turned into a `https://doi.org/...` link so it is
  at least clickable.
- `authors` and `year` keep what the PDF printed. The record's own values go to
  `correctAuthors` and `correctYear`, filled whenever a record was matched and `null`
  otherwise.
- `rawText` becomes the note.

The note is one line, written by code and not by the model: whether the match is
verified or only a guess and with what confidence, then each field that was corrected
or filled in, then the resolver's own explanation. An unresolved citation with a
printed source keeps that source and says so; one with nothing printable ends up with
an empty `source` and `foundSource` false.

Corrections are only reported when a record was actually matched. Nothing is
"corrected" from a lookup that failed.

### 9. Reporting

`report.py` builds the text. The model never writes a word of it, which is what makes
the format consistent across runs and lets verified links be distinguished from
unverified ones.

```
==============================================================================
PDF CITATION AUDIT
==============================================================================
  Source PDF: Example material\Example papers\example-manuscript-1.pdf
  Model:      gemini/gemini-3.6-flash
              then gemini/gemini-3.5-flash
  Generated:  2026-10-05 15:26 UTC
  Pages:      11 of 11 read
  Chunks:     1 model request(s)
  References: 55 found, 42 resolved, 13 unresolved
  Guesses:    9 of the resolved ones are a GUESS, not a verified match

MODEL SWITCHES (2)
------------------------------------------------------------------------------
The model configured first ran out of capacity during this run, so a
lower-priority model answered instead. Different models notice different
things, so check the result against the PDF.

  Priority:   gemini/gemini-3.6-flash -> gemini/gemini-3.5-flash
  Switched:   gemini/gemini-3.6-flash -> gemini/gemini-3.5-flash
  Reason:     You exceeded your current quota, please check your plan...

SUMMARY
------------------------------------------------------------------------------
#    Match    Year   Title
1    yes      2009   How do personality, team processes and task characteristic
4    yes      2001   Extreme Programming Explained: Embrace Change
18   GUESS    2021   The Effect of Determining Pair Programming Groups Accordin
21   yes      2017   Introducing qualitative research in psychology
22   yes      2019   The social dynamics of pair programming

RESOLVED REFERENCES (42)
==============================================================================
[1] How do personality, team processes and task characteristics relate to job
    satisfaction and software quality?
------------------------------------------------------------------------------
  Authors:    Acuña, Gómez, Juristo
  Year:       2009
  Venue:      Information and Software Technology
  DOI:        10.1016/j.infsof.2008.08.006  (https://doi.org/10.1016/j.infsof.2008.08.006)
  Landing:    https://doi.org/10.1016/j.infsof.2008.08.006
  Confidence: 1.00  (matched on title, authors, year, doi; via crossref-doi)
  Cited on:   pp. 7, 9
  As printed: [1] Silvia T. Acuña, Marta Gómez, and Natalia Juristo. 2009. ...

GUESSED MATCHES (9)
==============================================================================
These were matched by a deliberately forgiving second pass, because the
strict pass rejected them. Each one is our best guess at the paper the
author meant, NOT a confirmed match. Verify the title, authors and year
yourself before you rely on the link.

[18] The Effect of Determining Pair Programming Groups According to ...
              guessed DOI: 10.1177/0735633120949787
              link: https://doi.org/10.1177/0735633120949787
              confidence: 0.60
              why: This is the closest record Crossref has, but it is published
              in Journal of Educational Computing Research, and your reference
              list says 2021 International Conference on Computer Science and
              Engineering (UBMK). IEEE. It is probably a different work...

UNRESOLVED REFERENCES (13)
==============================================================================
These could not be matched to a record with enough confidence. No link is
shown because an unverified link is worse than none. Look them up by hand.

[6] Abordagem interpretativista e método qualitativo na pesquisa documental...
              authors: Borges, Ribeiro, Picalho, Cunico
              year: 2022
              best match scored 0.29, agreed on year
```

Titles in the summary are truncated to fit a column; the full title is in the entry
below it.

Ordering is deliberate: resolved first, then the guesses among them, then everything
still unresolved. Verified and unverified data are never mixed.

Each entry carries its number **as printed in the PDF**, so `[21]` in the report is
`[21]` in the document and the reader can go straight to it. Nothing is renumbered to
make a sequence look tidy: if the PDF skips numbers or the report is missing one, both
show as they are. Position is a fallback only for references with no readable number.

Where a reference was resolved, the report also shows `As printed`, the entry text
copied from the PDF, so a reader can check the match against the source without
opening the document. Unresolved entries show it too, under `as printed`.

An entry that produced neither a DOI nor an ISBN but did resolve — a publisher page,
for instance — is listed with a landing URL and no identifier.

Two conditions are reported in the header rather than left for the reader to infer.
A document split across several requests gets a note saying references spanning a
boundary may have been missed. Pages that yielded no text are counted, so a document
that was only partly readable does not look whole.

The output path is resolved in order: the `output_path=` argument, then the PDF's own
name with `_citations.json` beside it for function one (and `_citations.txt` for the
`audit_pdf` report). Missing folders are created. The full path is printed when the run
finishes, so there is never doubt where the file went.

## Running it

`main.py` runs both steps in turn: it extracts the citations from `PDF_FILE` to
`RAW_JSON_FILE`, then checks each one and writes `RESOLVED_JSON_FILE`. It holds those
three constants and `DEBUG`; everything else comes from `config.toml`.

Used as a library:

```python
from citation_audit import extract_citations_to_json, resolve_single_citation

# Step one: write every citation, as printed, to JSON.
extract_citations_to_json("thesis.pdf", "citations.json", max_pages=3, debug=True)

# Step two: check one citation at a time.
import json

with open("citations.json", encoding="utf-8") as handle:
    citations = json.load(handle)

checked = [resolve_single_citation(citation) for citation in citations]
```

Building the resolvers once and passing them to every call shares their caches and
throttles, which is faster and kinder to the public APIs than building one per
citation:

```python
from citation_audit import load, resolve_single_citation
from citation_audit.verify import make_resolvers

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

In function one, `max_pages` limits how much of the document is read, which makes a
trial run on a long thesis cheap, and `reference_only` (on by default) sends only the
bibliography. In both functions, `debug` prints the model priority order, which model
answered, and every switch with its reason.

Failures reach the terminal as a single line naming the fix — a missing key, an
encrypted PDF, a PDF that is really a scan, a model that answered with something other
than the expected shape. A run either writes a complete file or says why it could not.

**The output files fill in as the run goes.** Function one rewrites its JSON after
every chunk, and `main.py` rewrites the resolved list after every lookup, so a long
run can be watched — or recovered from — instead of waited out. Each write goes
through a temporary file and replaces the target in one step, so a file opened mid-run
is always a complete snapshot of the citations found so far, never a half-written
one.

## Why the design is this way

**Deliberately picky, because a wrong link that looks right is worse than no link.**
A user can look up an unresolved reference themselves. They cannot easily undo a
confident wrong link — they will cite it. So the bar for "verified" is high, and
anything under it is labelled rather than hidden.

**Being unresolved is a normal outcome, not a failure.** Older venues, non-indexed
journals and unusual citation styles will not resolve. That is information: it tells
the user exactly what needs a human. The tool's job is to make that list accurate.

**Both passes, always labelled.** Strict matching alone would miss mistyped reference
entries; lenient matching alone would present wrong links as fact. Running both, and
marking the lenient results as guesses, gets the benefit of each without the cost.

**Model failures are survivable, silent failures are not.** Rate limits are expected on
free tiers, so the router handles them and records them. Bad credentials are not, so
they stop the run with a message naming the fix.

## Cost

Per PDF: one model request per chunk of the bibliography, plus one or two free
metadata lookups per unique reference. The 11-page example document is 55 references
and resolves in one request; with the reference section sliced out, that request
carries two pages of text instead of eleven. Crossref and OpenLibrary are free;
setting `mailto` raises the request ceiling.

## Known limits

- **Scanned PDFs** depend on an OCR engine being installed. `pymupdf4llm` will OCR pages
  that carry no text layer, but only if Tesseract or a similar engine is available;
  without one the extraction fails rather than silently returning nothing. Even with
  OCR, a low-quality scan extracts poorly. For best results, OCR the document first.
- **A document with no readable text at all** stops the run with that stated, rather
  than reporting zero references as though the document had none.
- **Severely damaged bibliographies** — unusual citation styles, non-English
  references, reference lists set as images — extract less reliably. The unresolved
  section makes this a visible gap rather than a silent omission.
- **Citation correctness is not evaluated.** The tool answers "where is this paper", not
  "is this citation warranted". It does not check whether the source supports the claim.
- **Links are not checked for reachability.** They come from authoritative metadata
  records, but nothing confirms the URL responds at request time.
- **No deduplication across runs.** Each run is independent; nothing is persisted
  between them.
