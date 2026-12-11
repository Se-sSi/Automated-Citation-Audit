# AGENTS.md — read this first

Tracked briefing for an AI session working on this project: what exists, what the
agreed rules are, how to check a change, and what is still open. Read it end to end,
then read the code — the code is the truth, this file is the map and the memory. The
only human-facing documentation is `README.md`.

A few sections describe this machine rather than the project (the GPU notes, the
test scripts outside the repo, the working-style preferences). They are kept here so
a session on this machine has the full picture; treat them as guidance, not as
requirements a different machine must satisfy.

## What this is

A citation-audit tool (course PA1485). Two public functions, both exported from
`citation_audit/__init__.py` and run in order by `main.py`:

1. **Function one** — `extract_citations_to_json(pdf_path, output_path)` reads a PDF
   and writes every bibliography entry into `extracted.json`, an object keyed by
   citation id, copied exactly as printed. The file is rewritten live after every
   chunk. No invented data, no missed entries.
2. **Function two** — `resolve_single_citation(citation)` takes one of those entries
   and checks it against Crossref / OpenLibrary / OpenAlex — no LLM involved,
   deterministic code only — returning a one-key object for `lookup.json` that holds
   what the matched record says.

Run it: set `PDF_FILE` (plus optionally `RAW_JSON_FILE`, `RESOLVED_JSON_FILE`,
`DEBUG`) at the top of `main.py`, then `python main.py`.

### The JSON files — id-keyed objects, `extracted*` then `lookup*`

Both files are objects keyed by citation id (`"r1"`, `"r2"`, ...), so one reference
has the same key in each and the printed and catalogue views can be compared.

Function one writes six `extracted*` fields and no lookup metadata:

`extractedName, extractedAuthors, extractedYear, extractedVenue, extractedSource, extractedRawText`

Function two writes eleven `lookup*` fields for the same key:

`lookupName, lookupAuthors, lookupYear, lookupVenue, lookupSource, lookupInfo, lookupDatabase, lookupMethod, lookupSearch, lookupConfidence, lookupType`

- Function one puts the entry verbatim in `extractedRawText` and the printed DOI/URL
  verbatim in `extractedSource`.
- Function two fills every `lookup*` field from the matched record and leaves them
  blank (`""`, `lookupConfidence` null) when no record matched. It does not repeat
  the printed values, which are already in `extracted.json`.
- `lookupInfo` is the code-written note (`Verified via ...` /
  `GUESS (not verified) ...` / `Unresolved: ...`) plus any corrections relative to
  the printed entry; the other ten are record data.
- Database is `Crossref`, `OpenAlex` or `OpenLibrary`; method is `doi`, `isbn`,
  `title`, `bibliographic` or `url`; search is the exact DOI/ISBN/query sent;
  confidence is the final post-discount score; type is the record's `article`,
  `conference-paper`, `book`, `book-chapter`, `thesis`, `report`, `preprint`,
  `webpage`, `other` or `unknown`.
- `lookupVenue` is the record's container-title (Crossref), source name (OpenAlex)
  or publisher (OpenLibrary); it is not the printed venue.
- Years are always strings. JSON objects have no guaranteed key order even though
  the writer emits bibliography order, so read the ids rather than relying on
  position.

## Layout

```
main.py                     the two-step runner (its constants are the only CLI)
config.toml                 single tracked config: keys via env, prompts, limits
README.md                   human documentation
Example material/           local example PDFs and the JSON output (gitignored)
citation_audit/
    __init__.py             public exports
    config.py               reads config.toml -> frozen Settings
    extract.py              function one: model loop, merge, atomic live writes
    verify.py               function two: apply_resolution, notes, make_resolvers
    pdf_text.py             PDF text, reference-section slicing, chunking, ligatures
    model_router.py         priority-order failover, switch records
    llm_client.py           one model endpoint, schema-enforced structured output
    resolve.py              Crossref/OpenAlex matching, scoring, strict + guess pass
    books.py                OpenLibrary by ISBN
    models.py               RawCitation, CitationItem (camelCase aliases), Resolution
    errors.py               ConfigurationError, ModelRequestError,
                            RequestTooLargeError, TruncatedResponseError, OutputError,
                            PdfExtractionError
```

The repository root holds `LICENSE` and the only `.gitignore`. That file's
`Example material/` rule matches the folder at any depth, so nothing inside it can be
committed no matter which directory it is run from.

## Hard rules — agreed with the user, do not break

- **Model reads, code looks up.** No model output ever becomes a link. Every DOI/URL
  comes from a real metadata record found by our own code.
- **Keys only from environment variables** (`key_env` in `config.toml`), never in any
  file. An inline `key` (or `openalex_key`) is rejected with a `ConfigurationError`;
  a local endpoint with no `key_env` gets a harmless placeholder automatically.
- **Only providers that do not train on user data.** OpenRouter `:free` models are
  excluded by rule — they are served only by training providers; combining the
  documented data-policy `extra_body` with a `:free` model returns
  `404 ... (Free model training)`.
- **Schema-enforced output only.** The model is always asked through
  `chat.completions.parse(response_format=schema)`. There is no JSON-mode fallback:
  a provider that cannot enforce the schema fails with its own error rather than
  being silently downgraded to a hand-written format no test exercises. Ollama and
  Groq both enforce it.
- **No token cap.** `[limits] chunk_tokens` (default 3000) only splits the
  bibliography across requests; `0` means one request. It is not a spending limit —
  an earlier `token_budget` name that suggested otherwise was removed.
- **Cut-off answers recover.** `finish_reason` of `length`/`max_tokens` raises
  `TruncatedResponseError`, the page group halves and retries recursively, so no
  reference is silently lost.
- **Oversized requests split, and unavailable providers fail over.** A size or
  context refusal raises `RequestTooLargeError`, which halves the page group the same
  way; a single page with no reference boundary stops with an explanation instead of
  returning an empty result. A 413 carrying a per-minute token budget is treated as a
  rate limit, not a size problem, because the next model has its own budget. A
  refused connection, a timeout or a rate limit counts as capacity, so the router
  tries the next model; if none answer, the run stops with one message naming the
  endpoints and `ollama serve`.
- **A model that returns nothing usable is skipped too.** A spent completion
  allowance, a refusal or a schema rejection raises `ModelAnswerError`; that is the
  model's fault, so the router tries the next one rather than aborting a run whose
  later models are healthy. Only when every model is exhausted does the run stop,
  with one message naming them and the last reason.
- **No references section means no model request.** With `reference_only` on (the
  default), a PDF with no References/Bibliography heading writes an empty object and
  exits successfully. The old whole-document retry is gone; `reference_only=False`
  remains the explicit whole-document opt-in.
- **An empty answer for numbered pages is retried, never written as empty.** When the
  pages print entry numbers, a model answer with no entries is a lapse, not an empty
  bibliography. The same request is sent once more; if it is still empty the page group
  splits and retries, and a single page with no reference boundary stops with an error
  naming the page. This is what kept a dense two-column bibliography from being written
  as `[]`.
- **Every JSON write is atomic and live** (`write_json_atomic`: temp file +
  `os.replace`) — after each chunk in function one, after each lookup in `main.py`.
- **No reference is merged away, and the id is the printed number.** Every entry the
  model returns is kept; `merge_citations` only concatenates chunk results, except for
  one entry a page boundary cut in half (same printed number, one text a prefix of the
  other). `id` is `r` plus the number the entry prints; an unnumbered list gets `r1`,
  `r2`, ... in page order across chunks; a repeated printed number gets a letter
  suffix (`r12b`) instead of dropping an entry. The numbers are read from the PDF text
  before the model runs (`printed_numbers`), so the ids follow what the document
  prints; a number the model invents for an unnumbered list is ignored.
- **Entries stay in the manuscript's page order.** `_document_order` groups a
  request's citations by the page whose text contains them, sorts each page by the
  numbers it prints (or by text position when it prints none), and keeps the pages in
  document order. A two-column bibliography page can arrive column by column — the
  example manuscript's page 10 text starts with [7]-[14], then [1]-[6], then
  [15]-[30] — so copying the text in order would put the entries out of manuscript
  order. One entry the page text cannot place leaves the model's order alone, because
  a partial sort can be worse than none.
- **Matching stays conservative**: `score_match` threshold 0.75 with vetoes and an
  ambiguity guard; anything from the forgiving second pass is labelled
  `GUESS (not verified)` in the note, never "Verified". Unresolved is a normal,
  correct outcome; a wrong link is worse than no link.
- **OpenAlex is a real fallback.** A printed DOI missing from Crossref is tried in
  OpenAlex; a strict Crossref search with no match is followed by an OpenAlex search,
  then the forgiving Crossref pass; a book goes OpenLibrary → OpenAlex → strict
  Crossref. Anonymous requests are used unless `OPENALEX_API_KEY` is set.
- **Catalogue text is decoded, not copied raw.** Crossref records can hold HTML
  escapes, sometimes escaped twice, and inline markup such as `<i>`. Every record
  title, author and venue goes through `plain_record_text` before it is scored or
  shown, so the output never carries `&amp;#x201C;` or `<sub>` in place of the real
  character. A real less-than sign (`x < y`) is left alone.
- `config.toml` is the single config — tracked, no secrets, comments one line only;
  longer instructions belong in README. Its `[prompt] task` **is** the instruction:
  there is no hardcoded fallback prompt, so it is required and must list exactly the
  fields of `RawCitation`.
- **Field rules live in the prompt, not in code**: authors are the names exactly as
  printed (given names and initials, no surname-only lists, no invented names, no
  `et al.`); `venue` is the name only (no volume/issue/pages/year); `rawText` starts
  at the printed bracketed number when the entry has one (`[1] ...`, never `- [1]` or
  `> [1]`), otherwise at the entry's first printed character with no invented number,
  and keeps the text view's emphasis markers, while title/authors/venue carry no
  Markdown emphasis. The same rules are repeated in `RawCitation`'s field
  descriptions because those go out with the response schema.

## Working on the code

**Environment**

- Windows + PowerShell: use `;` as the command separator, never `&&`.
- Active provider is local `ollama/qwen3:4b`; `OLLAMA_CONTEXT_LENGTH=16384` is set
  via `setx`. `GROQ_API_KEY` and `OPENROUTER_API_KEY` are set in the environment —
  Groq is what live checks use.
- **Local Ollama must load with a 16k context.** At the model's native 262144 the
  KV cache is ~36 GB, only ~5 GB fits in the 8 GB GTX 1080, and generation drops to
  ~5 tok/s on the CPU (87% CPU / 13% GPU). With 16k it is 100% GPU at ~54 tok/s
  (measured 2026-10-20). Check with `ollama ps`: the CONTEXT column must say 16384
  and PROCESSOR must be `100% GPU`. The desktop tray app starts the server with its
  own environment, so a `setx` value alone is ignored on restart; set the context in
  the app's Settings (README Install step 3). If it still loads 262144, stop
  `ollama`/`ollama app` and start `ollama.exe serve` from a shell that has the
  variable set. Also kill leftover `llama-server.exe` processes: they survive a
  killed server and keep GBs of VRAM occupied, forcing a partial CPU offload.
- **Never open the example PDFs in chat** (user rule); running the program on them is
  fine. They live in `Example material/` inside `Project/`, which is gitignored as a
  whole, and `main.py` points at `Example material/example-manuscript-1.pdf`.

**Check a change, in this order** (fast first, live run last)

1. `python -m ruff check --isolated --line-length 100 --target-version py311 --select "E,F,I,UP,B,SIM,RUF,RUF100" citation_audit main.py`
2. `python -m compileall -q citation_audit`
3. The test scripts — they live **outside the repo** in `%TEMP%\opencode\`, each a
   plain script printing passed/failed counts (run the ones for the area you touched,
   then all before committing extraction or resolution changes):

   | Script | Covers |
   | --- | --- |
   | `two_function_test.py` | schema, reference-section slicing, corrections/notes |
   | `resolver_regression_test.py` | DOI verification, venue rules, ISBN, forgiving pass |
   | `extract_file_test.py` | function one's JSON output and its default path |
   | `truncation_test.py` | cut-off detection, halve-and-retry |
   | `timeout_test.py` | per-provider timeout defaults and validation |
   | `budget_test.py` | `chunk_tokens` sizing and extra request-body settings |
   | `budget_cap_test.py` | `max_completion_tokens` parsing and clamping |
   | `envconfig_test.py` | `key_env` loading, skipping, ordering |
   | `or_policy_test.py` | OpenRouter data-policy / free-model `404` |
   | `failover_classification_test.py` | model-answer failover, aggregate error text |
   | `prompt_check.py` | live end-to-end extraction via Groq; expects every entry verbatim |

4. `python main.py` for a real end-to-end run.

**Gotcha**: `extract_citations_to_json(model=..., base_url=..., api_key=...)`
overrides bypass the provider's `max_completion_tokens` handling, which makes gpt-oss
return `400 json_validate_failed` (empty generation). For live validation runs against
Groq, use a temporary config file and `settings=load(path)` instead of the overrides.

**Conventions** (carried over from the deleted `DEVELOPMENT.md` — still house style)

- Comments explain *why* — the failure prevented, the constraint worked around — and
  never restate the line below. No time-dependent comments about which model is
  currently overloaded; they rot within weeks.
- One concern per module: `resolve.py` does not read PDFs, `extract.py` does not call
  metadata APIs.
- Errors name the fix; every message surfaces straight to the terminal.
- Commits: one logical change, subject says what, body says why.
- New dependencies go into `requirements.txt` in the same commit, pinned.
  `pymupdf4llm` is the only PDF text extractor; the unused `pypdf` fallback was
  removed, and the encrypted-PDF check lives in `pdf_text._extract_with_pymupdf4llm`.

## Current state and open threads

- **Both output files are id-keyed objects** (2026-12-11): function one writes
  `extracted.json` (`extractedName`, `extractedAuthors`, `extractedYear`,
  `extractedVenue`, `extractedSource`, `extractedRawText`) and function two writes
  `lookup.json` (`lookupName`, `lookupAuthors`, `lookupYear`, `lookupVenue`,
  `lookupSource`, `lookupInfo`, `lookupDatabase`, `lookupMethod`, `lookupSearch`,
  `lookupConfidence`, `lookupType`), both keyed by `r`-id. The lookup file holds only
  record data: an entry that matched nothing has blank fields and a null confidence
  rather than repeating the printed values, which stay in the extracted file. The old
  ten-field/twenty-field array objects, `correctAuthors`, `correctYear`,
  `foundSource`, `lookupTerms`, `referenceType` and `to_dict(lookup=...)` are gone.
- **A model that cannot answer is skipped, not fatal** (2026-12-11): a spent
  completion allowance, a refusal or a provider JSON-schema rejection now raises
  `ModelAnswerError` (a `ModelRequestError` subclass) and the router moves to the next
  model, because the fault is the model's rather than the request's. Previously the
  completion-cap case aborted the run even when a later model was healthy. The SDK no
  longer retries a request internally, so a 429's `Retry-After` cannot stall a run for
  ~40 s before the next model is tried. `_short_reason` keeps a message that contains
  the other quote character, so Groq's `'failed_generation'` note is no longer cut at
  "See". README's "Repeatable results" explains why two runs or two machines can
  differ: the model is the only nondeterministic part, and falling back changes it.
- **Bibliography order follows the printed page** (2026-12-09): function one sorts
  each page's entries by the numbers that page prints (or by text position when it
  prints none) before assigning ids, and keeps pages in document order. This repairs
  a two-column page whose text extraction arrives column by column: manuscript 2's
  page 10 came back as [7]-[14], [1]-[6], [15]-[30] and now comes out r1, r2, ... in
  printed order. A leading Markdown bullet on an entry is ignored when reading its
  number, because a model occasionally leaves one on. An empty answer for pages that
  print numbers is retried and then split, never written as an empty result.
- **Lookup metadata, OpenAlex fallback, no-reference stop, error recovery**
  (2026-12-08): entries gained lookup metadata (restructured to `lookup*` keys on
  2026-12-11). OpenAlex is an anonymous fallback for DOIs, searches and books.
  Extraction writes `{}` and exits 0 when there is no bibliography. Oversized
  requests split (`RequestTooLargeError`), connection failures fail over, and
  `main.py` prints a one-line error with exit code 1 instead of a traceback.
  Catalogue titles, authors and venues are decoded (HTML escapes and inline markup)
  before they are scored or written, so an escaped Crossref title never reaches the
  JSON.
- The text-report flow was **removed entirely** (commit "Remove the text-report flow
  and legacy config shims"): `pipeline.py`, `report.py`, `ResolvedCitation`,
  `reference_number`, `cited_on_pages`, the shared-DOI collision flag, the `[output]`
  config table, the `[model]` single-table shim and the `token_budget` rename warning
  are all gone. The two JSON files are the whole product. Shared-DOI flagging was
  removed **on the user's decision** — do not re-add it unasked.
- **Simplification pass** (2026-10-20, committed): the
  unreachable JSON-mode fallback came out of `llm_client.py` — `_complete_json_mode`,
  `_SCHEMA_HINT`, `_SchemaUnsupported`, `_looks_like_schema_rejection`,
  `_JSON_MODE_MARKERS`, `_schema_text`, and the now-unused `json`/`ValidationError`
  imports (287 -> ~215 lines). `complete()` now calls `_complete_strict` directly, and
  **schema enforcement is a stated hard requirement**: an endpoint that rejects
  `response_format` fails with the provider's own error instead of degrading to JSON
  mode. `OpenAIChatBackend` was dropped from `__all__` in `__init__.py` (it stays a
  module-level class used by `model_router`). `OpenLibraryResolver`'s dead
  `threshold`/`max_candidates` ctor args were removed; the threshold is read from
  `BOOK_MATCH_THRESHOLD` and the row count from the new `_MAX_CANDIDATES` constant,
  the same pattern `resolve.py` uses. `__pycache__/` and `.ruff_cache/` were cleared
  (the bytecode was from the deleted `pipeline`/`report` modules). No behaviour change
  except the schema-only path above.
- **Renamed `AI-CONTEXT.md` to `AGENTS.md`** (2026-10-25) to use the conventional
  agent-instruction filename, and tracked it from then on (user's decision). The
  machine-specific notes it carries — the GPU and context-length details, the test
  scripts under `%TEMP%`, the working-style preferences — are guidance for a session
  on this machine rather than requirements, and are marked as such at the top of the
  file.
- **README covers first-run setup** (commit "Make the README enough to set up on a
  fresh computer"): Install is three steps — Python + `requirements.txt`, install
  Ollama and `ollama pull qwen3:4b`, then set the 16k context. The context step
  leads with the **Ollama app's Settings**, because the tray app passes its own
  environment to the server and ignores a `setx` value, which is what made the
  context silently reset to 262144 after restarts. The env var remains the Linux
  route. Troubleshooting has entries for that reset, for connection refused and for
  a missing model.
- `docs/HOW-IT-WORKS.md`, `docs/DEVELOPMENT.md` and `specs/pdf-citation-audit.md`
  were deleted in favour of this file; git history has them if their content is ever
  needed again.
- **Venue is wired through the JSON flow** (decided by the user 2026-10-19): it is the
  tenth field of the interchange object. Function one fills it, function two passes it
  to `RawCitation`, and the venue-demotion and venue-word book-detection rules now
  fire in the `main.py` flow. Books are recognised by a printed ISBN or a publisher /
  edition word in the venue.
- **Defaults removed** (same decision): there is no hardcoded citation prompt — an
  empty `[prompt] task` is a `ConfigurationError`, and a blank `prompt=` override
  raises before any request. `max_pages` was deleted from both public functions;
  extraction reads the bibliography when `reference_only` is on, and stops before the
  model when the PDF has no such section.
- **Prompt-only field consistency** (decided by the user 2026-10-20): do not add
  deterministic normalization of model output. The `[prompt]` text and `RawCitation`
  descriptions now require full printed author names (no surname-only lists, no
  invented names, no `and`/`&`/`et al.`), a venue name only, and `rawText` starting
  at the printed `[n]`, or at the entry's first printed character when the list is
  unnumbered, with no `-`/`>` marker. Live local runs (`qwen3:4b`, same day) over pages
  9–11 returned all 58 entries (4 + 47 + 7), every `rawText` starting at `[n]`, no
  invented author tokens, no Markdown emphasis in title/authors/venue, and venue
  names without volume/pages — except one Portuguese entry whose venue still folds
  in its place and volume. The 4B still puts `et al.` in `authors` for the four
  entries printed "and et al." despite the explicit rule; a stronger model is
  expected to follow it. This is a model limitation, not a reason to add code
  cleanup.
- **Reference numbering is code-owned** (2026-11-14): the merge no longer folds by
  title, year or DOI, so two printed entries that look alike both survive; ids are
  `r` + the printed number, sequential for unnumbered lists, with a letter suffix on
  a repeated number. Chunk boundaries move past a page that ends mid-reference, so
  the model always sees the whole entry and no numbering context is passed between
  requests. The id rules are structural, not the field normalization the rule above
  rules out. The set of printed numbers comes from the extracted page text, not from
  the model, because `qwen3:4b` adds `[1]`, `[2]`, ... to an unnumbered list and
  restarts at 1 in each chunk; those invented numbers are ignored and the list still
  gets `r1`, `r2`, ... in page order. The prompt tells the model that a `[[page N]]`
  marker is a page break, not the end of an entry, so an entry continuing on the next
  page is copied joined; `gpt-oss-120b` does this, while `qwen3:4b` still returns only
  the part before the marker (a model limitation, not a code path).
- **Example material lives inside `Project/`** (user decision 2026-10-25): the PDFs
  and both output files sit directly in `Example material/`, which the root
  `.gitignore` ignores as a whole, so nothing inside it is tracked and the folder never
  appears in `git status`. `main.py` reaches it with plain relative paths
  (`Example material/...`), since it is run from `Project/`. `Project/.gitignore` was
  deleted in the same change — the root file already carried every pattern it had, and
  two copies could only drift apart.
- Original spec, in one paragraph (the file is gone, this is its substance): entries
  copied verbatim with nothing missing and nothing invented; one fixed JSON schema;
  models from any OpenAI-compatible endpoint, best-first order, no token cap; chunk
  so no reference is cut off; results written to disk as work completes; keys never
  in files; providers that do not train on user data only.

## Working style with this user

- Scope calls are the user's: deleting files, renaming config keys, what ships vs
  what stays. When a decision is ambiguous, offer concrete options instead of
  guessing.
- Prefer deletion over preservation: dead code, dead docs and compatibility shims
  get removed rather than kept "just in case".
- Keep `config.toml` compact; instructions go in README, not config comments.
