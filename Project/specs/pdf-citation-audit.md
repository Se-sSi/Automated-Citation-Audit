# Spec: PDF Citation Audit

Status: agreed
Scope: the Python library and its CLI only. The FastAPI endpoint and frontend are excluded.

## Problem Statement

We have academic PDFs and no reliable way to find where the papers they cite actually live. A
reference list gives you authors, a title fragment, maybe a journal name — but to download a paper
you need a DOI or a direct PDF URL, and neither is present in most citation entries. Today that
means manually searching Google Scholar for every reference in every paper, which does not scale
and produces inconsistent, unverified results.

We want to hand a PDF to a tool and get back a text file listing every cited source with a working
link, so the papers can actually be downloaded and read.

## Solution

A single Python function takes a relative path to a PDF, a prompt, and an API key. It converts the
PDF to text, combines that text with the prompt, sends it to a language model, and receives
structured citation data back. Each citation is then looked up against public academic metadata
APIs to find a verified link. The result is written to a text file and its path is returned.

The lookup step is deliberately **not** delegated to the model. The model only *reads* references
and structures them; our own code finds the links. This matters because a language model asked for
a URL will confidently invent one, and a fabricated link that 404s is worse than no link at all — it
costs the user time and destroys trust in the report. Every link in the output is either resolved
from a real metadata record or explicitly marked unverified.

## User Stories

**Using the tool**

1. As a researcher, I want to pass a relative path to a PDF, so that I don't have to deal with
   absolute paths or working-directory confusion.
2. As a researcher, I want to pass my own prompt as a string, so that I can ask something other
   than the built-in citation question.
3. As a researcher, I want to supply my API key as a parameter, so that no key is hardcoded in the
   source.
4. As a researcher, I want the function to return the path to the written report, so that I can open
   it or pass it on to something else.
5. As a researcher, I want the report written next to my PDF by default, so that I find it where I
   expect it.
6. As a researcher, I want to override the output location, so that I can collect reports in one
   folder.
7. As a researcher, I want to choose the model, so that I can trade cost against extraction quality.
8. As a researcher, I want to point the tool at a non-OpenAI-compatible endpoint, so that I can use a
   local or cheaper model.

**Getting citations out**

9. As a researcher, I want every reference in the PDF's reference list captured, so that nothing is
   missed.
10. As a researcher, I want in-text citations resolved to their full reference entries, so that I get
    the complete metadata rather than a bare "[3]" marker.
11. As a researcher, I want the page number where each reference appeared, so that I can verify the
    extraction against the original.
12. As a researcher, I want references that appear in multiple chunks reported once, so that I don't
    get duplicates.
13. As a researcher, I want the raw reference text preserved verbatim, so that I can see exactly what
    the PDF said.
14. As a researcher, I want references with no identifiable metadata handled gracefully, so that one
    bad entry doesn't lose the other fifty.
15. As a researcher, I want to know when the PDF yielded no text at all, so that I understand why the
    report is empty instead of assuming the tool is broken.

**Getting trustworthy links**

16. As a researcher, I want each citation resolved to a DOI, so that I get a permanent, citable
    identifier.
17. As a researcher, I want a direct download link to an open-access PDF where one exists, so that I
    can get the paper without a paywall.
18. As a researcher, I want a link to the publisher's landing page as a fallback, so that I have
    something to work with when no free PDF exists.
19. As a researcher, I want a DOI already printed in the PDF used directly, so that the most reliable
    identifier available is preferred.
20. As a researcher, I want low-confidence matches flagged rather than presented as fact, so that a
    wrong match never masquerades as a right one.
21. As a researcher, I want unresolved references collected in their own section, so that I know what
    still needs manual work.
22. As a researcher, I want to see how each match was confirmed, so that I can judge the confidence
    myself.
23. As a researcher, I want to know which source provided each link, so that I can trace any entry
    back to its origin.
24. As a researcher, I want each reference looked up only once even if it appears repeatedly, so that
    I do not hammer a free public API.
25. As a researcher, I want the tool to slow down rather than fail when rate-limited, so that a large
    PDF still completes.

**Report quality**

26. As a researcher, I want a summary header, so that I know which PDF, model, and timestamp the
    report came from.
27. As a researcher, I want counts of found, resolved, and unresolved references, so that I can judge
    completeness at a glance.
28. As a researcher, I want one clearly delimited block per citation, so that I can scan and copy
    entries individually.
29. As a researcher, I want a compact summary table, so that I can see the whole list without
    scrolling.
30. As a researcher, I want the report to be readable as plain text in any editor, so that I am not
    dependent on Markdown rendering.
31. As a researcher, I want the report to note when the PDF was too long and had to be processed in
    pieces, so that I understand any loss of cross-page context.
32. As a researcher, I want UTF-8 output, so that author names with accents survive.

**Errors and edge cases**

33. As a researcher, I want a clear error when the file does not exist, so that I know my path is
    wrong.
34. As a researcher, I want a clear error when the file is not a PDF, so that I am told what is wrong
    with my input.
35. As a researcher, I want a clear error when the PDF is encrypted or corrupt, so that I am not left
    guessing.
36. As a researcher, I want a clear error when the API key is missing or rejected, so that I know to
    fix my credentials rather than retry.
37. As a researcher, I want transient network failures retried automatically, so that a brief blip
    does not lose a long run.
38. As a researcher, I want to know when the model refused or returned nothing usable, so that I am
    not handed an empty report that looks like a success.
39. As a researcher, I want to cap how many pages are processed, so that I can do a quick trial run on
    a huge thesis.
40. As a researcher, I want a progress indicator during long extractions, so that I know the tool has
    not hung.

**Team and maintenance**

41. As a team member, I want new dependencies added to the frozen requirements file, so that the
    server keeps installing cleanly.
42. As a team member, I want the language-model client behind a small interface, so that adding a
    different provider later is a contained change.
43. As a team member, I want API keys read from the environment, so that secrets stay out of version
    control.
44. As a team member, I want the model call and the network lookups independently replaceable, so
    that I can develop and test without spending money or hitting live APIs.
45. As a team member, I want tests that need no network and no API key, so that anyone can run the
    suite on a fresh clone.

## Implementation Decisions

**Overall shape.** One orchestration function is the only public entry point. Everything else is an
internal module behind it. The caller needs to learn one signature, not five.

**Orchestration function.** Accepts relative path, prompt, and API key as the three required inputs
the user specified. Optional keyword-only parameters cover model, endpoint override, output path,
page cap, and the contact email used for polite API pools. Returns the written report's path.

**Dependency injection for testability.** The orchestration function constructs its own model client
and link resolver by default, but accepts pre-built ones as optional keyword arguments. This is the
single substitution seam: the public signature stays exactly as the user specified, while tests
inject stand-ins and exercise the whole pipeline without network or credentials.

**PDF text extraction.** Use PyMuPDF4LLM's Markdown conversion with per-page chunking rather than raw
text extraction. Three reasons: Markdown preserves the numbered structure of a reference list, which
is what makes extraction reliable; per-page output gives page numbers, which lets the report cite
where each reference appeared; and it has built-in OCR for scanned documents. Raw `pypdf`/
`pdfplumber` text is retained only as a fallback if Markdown conversion fails. Pages that yield no
text are counted and reported, not silently skipped.

**LLM client.** Wrap the OpenAI Python SDK. Chosen because schema-enforced structured output is the
single biggest reliability win here — it eliminates JSON parsing failures and stops explanatory
prose leaking into the data. It also reaches nearly every model through a configurable base URL
(Ollama, LM Studio, vLLM, llama.cpp, OpenRouter, Groq, Together, Azure). It does **not** reach
Anthropic or Gemini native APIs; isolating it behind an interface keeps that a contained future
change. Default model is a small, cheap, large-context model, overridable per call.

**Structured output, with a fallback path.** Ask for a strict JSON schema and validate the response
through Pydantic. Some OpenAI-compatible servers reject schema enforcement; on that specific
failure, retry once using JSON-mode plus the schema written into the prompt, then validate the
result through Pydantic anyway. Only that specific error triggers the fallback — genuine auth or
rate-limit errors surface immediately.

**Link resolution is ours, not the model's.** The model extracts reference metadata as structured
data only. Real links come from Crossref and OpenAlex. This is the central correctness decision of
the spec.

**Resolution strategy.** When the PDF already contains a DOI, look it up directly — this is the
highest-confidence path. Otherwise query Crossref's bibliographic matcher, which is documented for
exactly this use case and returns its best match first. Request only a small number of candidates
and score them; more candidates are unlikely to be correct and cost more. An optional second pass
through OpenAlex supplies open-access PDF locations. OpenAlex is optional because it began requiring
an API key in early 2026; Crossref alone carries the core function, so a missing OpenAlex key
degrades quality slightly rather than breaking the tool.

**Matching confidence.** Score candidate matches on agreement between title, authors, and year.
Report the score and the specific fields that agreed. Below a threshold, mark the citation
unverified and move it to the unresolved section. Prefer an honest gap over a confident wrong
answer.

**Rate limiting and politeness.** Both free APIs tightened limits recently (Crossref's polite pool
allows roughly three requests per second). Throttle requests, back off exponentially on rate-limit
and server errors, and cache lookups in memory so a repeated reference costs nothing. Include a
contact email when available to use the polite pool. Do not treat rate limiting as fatal.

**Long documents.** Estimate token count and compare against a budget. Most papers fit in one
request. Longer ones are split into page groups, extracted per group, then merged and deduplicated.
Deduplicate on normalized title plus year, falling back to DOI. Normalization strips case,
punctuation, and diacritics so trivial formatting differences do not create phantom duplicates. Note
in the report when splitting occurred, since cross-page context is lost.

**Prompt is a parameter, not a hardcoded question.** The caller's prompt is combined with the
extracted text and sent as given. A built-in citation prompt ships as a default constant for the
primary use case, so the tool works out of the box but is not welded to one task.

**Report rendering.** Render a structured Markdown report to a plain-text file. Header carries source
PDF, model, timestamp, and counts. A compact summary table precedes one delimited block per citation
containing title, authors, year, venue, DOI link, open-access PDF link, landing page, match
confidence, and the fields that confirmed it. Unresolved references follow in their own section so
verified and unverified data are never mixed. Output is UTF-8.

**Report is rendered from data, not from model prose.** The model never writes the report. This is
what makes the output consistently formatted across runs and lets verified links be visually
distinguished from unverified ones.

**Secrets and configuration.** The API key is a parameter. Optional extras — OpenAlex key, contact
email, default model, endpoint override — are read from environment variables with sensible
defaults, so a fresh clone runs with only the one required key. A `.env.example` documents the
variables; `.env` itself is ignored.

**Team conventions respected.** The server's README mandates freezing the dependency file whenever a
module is added, so dependency changes go through `pip freeze`. The FastAPI server's route-prefix and
CORS conventions are left untouched.

## Testing Decisions

**What makes a good test here.** Assert on the artifacts a user actually receives: the returned path,
the contents of the written text file, and the errors raised for bad input. Do not assert on internal
function calls, private helpers, or module structure — those change freely and prove nothing about
behavior. Prefer one test that drives the whole pipeline over five that poke at internals.

**The primary seam.** The orchestration function is the highest seam available and the only
substitution point. Tests drive it end to end with a stand-in model client and a stand-in link
resolver. This covers extraction, chunking, merging, deduplication, resolution orchestration, and
rendering in one pass, with no network and no API key. This is the bulk of the suite.

**Genuine network-free testing.** The model stand-in returns recorded citation payloads, including
deliberately messy ones: references with no DOI, references with unusable titles, duplicates that
must merge, and a chunk-split case. Rendering assertions use golden-file comparison against expected
report text.

**Pure logic tested directly.** Title normalization, deduplication keys, confidence scoring, and token
estimation are pure functions with no I/O. They are tested directly and exhaustively, because this
is where the subtle bugs live — a bad normalization shows up as duplicate entries, a bad threshold
shows up as confidently wrong links.

**Error paths.** Missing file, wrong extension, encrypted PDF, corrupt PDF, page yielding no text,
rejected API key, model refusal, empty extraction, and a report directory that does not exist. Each
must raise a message a user can act on.

**Live tests, opt-in and marked.** A small number of tests hit Crossref and the model API for real.
They are marked so the default suite skips them, and they must fail loudly rather than silently when
credentials are absent — a green default run must never mean "we didn't actually check."

**Fixture PDFs.** A short synthetic PDF with a known reference list, and one long PDF to exercise
chunk splitting. Both generated rather than committed as binaries, so the repo stays text-only.

**Runnability.** The suite must pass on a fresh clone with no credentials and no network.

## Out of Scope

- Downloading the papers. The tool produces links; fetching files is a separate concern.
- The FastAPI endpoint. Wiring the function into the existing unimplemented upload route is
  deliberately excluded so the core logic can be finished and tested first. The structured result is
  shaped to be returned from that route later without redesign.
- Frontend work of any kind, including displaying results in the existing upload UI.
- Adding non-OpenAI providers. The interface allows it; no Anthropic or Gemini implementation is
  included.
- Persisting results to a database, caching to disk across runs, or any history of past audits.
- Verifying that a resolved link is reachable at request time. Links come from authoritative metadata
  records, so live link-checking is a possible later addition.
- Evaluating citation *correctness* — whether the source genuinely supports the claim it is cited
  for. This tool answers "where is this paper", not "is this citation warranted".
- Academic-domain extras: author disambiguation, citation-graph expansion, or finding works that
  *should* have been cited.
- Merging this branch with the website/server branches.

## Further Notes

**Why this shape.** The whole design turns on one distinction: the model reads, our code looks up.
Everything else follows from it. Asking the model for links would have been roughly half the code,
and would have produced a report full of plausible, broken URLs.

**Cost profile.** Per PDF: one model request (more if the document is split), plus one or two free
metadata lookups per unique reference. Small by default.

**Known weakness.** Reference lists with severe formatting damage — scanned and OCR'd, unusual
citation styles, or non-English bibliographies — will extract less reliably. The unresolved section
exists so this shows up as a visible gap instead of a silent omission.

**Glossary.** The repo has no existing glossary or ADRs, so this spec establishes the vocabulary:

- *citation* — one reference extracted from the PDF.
- *resolution* — the act of finding that citation's real link in a metadata API.
- *match confidence* — the score deciding whether a candidate is the same work.
- *verified* — resolved above the confidence threshold.
- *unresolved* — no candidate cleared the threshold.

**Open questions.** Report language defaults to English. The default model and page cap are both
overridable and easy to change once real-world accuracy is measured.