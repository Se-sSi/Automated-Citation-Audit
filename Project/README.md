# PDF Citation Audit

Give it a PDF. It finds every paper the document cites, finds a real link for each
one, and writes a text report you can read and download from.

The important idea: **the model reads the references, our code finds the links.**
Asking a language model for a URL produces confident, broken links. So the model
only extracts bibliographic metadata, and every link in the report comes from
Crossref's records. Anything we cannot verify is listed separately with no link at
all, because a missing link is better than a wrong one.

## Install

```bash
pip install -r requirements.txt
```

You also need a model API key. Only `OPENAI_API_KEY` is mandatory:

```bash
copy .env.example .env      # Windows
cp .env.example .env        # macOS / Linux
```

Then fill in your key. See [Configuration](#configuration) for the optional bits.

## Use it from Python

This is the main entry point. Three inputs — a PDF path, a prompt, and an API key —
and it returns the path to the report it wrote.

```python
from citation_audit import audit_pdf, DEFAULT_CITATION_PROMPT

report = audit_pdf(
    "papers/thesis.pdf",              # relative path is fine
    DEFAULT_CITATION_PROMPT,          # or write your own prompt
    api_key="sk-...",
)

print(report)   # papers/thesis_citations.txt
```

Your own prompt is passed straight through, so this is not welded to citation
finding. Ask it something else and it will answer that instead:

```python
report = audit_pdf("papers/thesis.pdf", "List every dataset the author used.", key)
```

### Useful options

| Argument | What it does |
| --- | --- |
| `model=` | Trade cost against accuracy. Default `gpt-4o-mini`. |
| `output_path=` | Where to write the report. Default: next to the PDF. |
| `max_pages=` | Only read the first N pages, for a quick trial run. |
| `base_url=` | Any OpenAI-compatible endpoint, e.g. a local model. |
| `provider=` | An SDK provider factory, e.g. `openai.providers.bedrock(...)`. |
| `mailto=` | Your email. Unlocks Crossref's polite pool (higher rate limits). |
| `openalex_api_key=` | Adds open-access PDF download links. |
| `match_threshold=` | How confident a match must be to count as verified. Default `0.75`. |
| `token_budget=` | Max tokens per request. Longer PDFs split automatically. |
| `progress=True` | Print progress while it works. |

## Use it from the command line

```bash
python main.py papers/thesis.pdf
```

The API key comes from `OPENAI_API_KEY`, so with that set the above is the whole command.
Add `-o` to choose where the report goes, `--max-pages 5` for a quick trial, or `-m gpt-4o`
to change model.

```bash
python main.py papers/thesis.pdf -m gpt-4o -o reports/thesis.txt
python main.py papers/thesis.pdf --max-pages 5
```

`python main.py --help` lists everything.

For anything more involved, call `audit_pdf` directly — see above.

## What the report looks like

```
  Source PDF: papers/thesis.pdf
  Model:      gpt-4o-mini
  References: 3 found, 2 resolved, 1 unresolved

SUMMARY
#   Resolved  Year   Title
1   yes       2016   Deep Residual Learning for Image Recognition
2   yes       2017   Attention Is All You Need
3   NO        1987   Some Obscure Regional Journal Article

RESOLVED REFERENCES (2)
========================================
[1] Deep Residual Learning for Image Recognition
  Authors:    Kaiming He, Xiangyu Zhang, Shaoqing Ren, Jian Sun
  Year:       2016
  DOI:        10.1109/cvpr.2016.90  (https://doi.org/10.1109/cvpr.2016.90)
  Confidence: 1.00  (matched on title, authors, year; via crossref-bibliographic)
  Cited on:   pp. 1, 3
  As printed: Kaiming He et al., Deep Residual Learning for Image Recognition, 2016
```

Verified references come first with their links. Unresolved ones get their own
section at the end, with the authors, year, and the reference exactly as printed,
so you can look them up by hand. The two are never mixed together.

## Which models work

The client uses the official OpenAI SDK, so anything that speaks the OpenAI API
works:

```python
audit_pdf("p.pdf", prompt, key)                                   # OpenAI
audit_pdf("p.pdf", prompt, key, base_url="http://localhost:11434/v1")   # Ollama
audit_pdf("p.pdf", prompt, key, base_url="http://localhost:1234/v1")    # LM Studio
audit_pdf("p.pdf", prompt, key, base_url="https://openrouter.ai/api/v1") # OpenRouter
```

Non-OpenAI models can also be reached through the SDK's own provider factories,
for example Claude or Llama running on AWS Bedrock:

```python
from openai.providers import bedrock

audit_pdf("p.pdf", prompt, key, provider=bedrock(region="us-east-1"),
          model="anthropic.claude-3-5-sonnet-20241022-v2:0")
```

Anthropic's own API is not reachable this way. `ChatBackend` in
`citation_audit/llm_client.py` is a one-method interface precisely so that adding
one is a small, contained change.

### Google Gemini, on the free tier

No OpenAI account is needed. Google publishes an OpenAI-compatible endpoint, so
this tool reaches Gemini by changing the base URL and model name. In `.env`:

```bash
GEMINI_API_KEY=your-key-here
CITATION_AUDIT_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
CITATION_AUDIT_MODEL=gemini-3.5-flash
```

Get a key at <https://aistudio.google.com/apikey>. On the free tier both input and
output tokens are free of charge; you are only limited by request rate, which
matters if you audit many long PDFs in a row. `gemini-3.5-flash-lite` is the
cheapest free model if you would rather save on that limit.

`gemini-3.5-flash` is recommended rather than the newest model because the
newer flash models are congested: 3.6, 3.7 and 3.8 all answer most free-tier
requests with HTTP 503 "this model is experiencing high demand", and
`gemini-flash-latest` inherits that because it aliases to the newest one. The
2.5 models answer HTTP 404 "no longer available to new users" on accounts
created after the 2.5 cut-off. Pin an explicit version instead of a `-latest`
alias, and expect to move up once the demand settles.

`OPENAI_API_KEY`, `GEMINI_API_KEY` and `GOOGLE_API_KEY` are all read, in that
order, so the variable name does not have to match the provider. The one thing
that does have to change is `CITATION_AUDIT_BASE_URL` — without it the request
goes to OpenAI and your Google key is rejected.

Note that `gpt-4o-mini` is the default and will not work with a Google key. If
you see an authentication error, check `CITATION_AUDIT_BASE_URL` first.

## Configuration

Everything except the API key is optional and read from the environment.

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | **Required.** Your model API key. |
| `CITATION_AUDIT_MODEL` | Default model, if you don't pass one. |
| `CITATION_AUDIT_BASE_URL` | Default endpoint for non-OpenAI providers. |
| `CITATION_AUDIT_MAILTO` | Your email, for Crossref's polite pool. Strongly recommended. |
| `OPENALEX_API_KEY` | Adds open-access PDF links. Free key from openalex.org. |
| `CITATION_AUDIT_TOKEN_BUDGET` | Max tokens per model request. Default `120000`. |
| `CITATION_AUDIT_MATCH_THRESHOLD` | Confidence needed to count a link as verified. |

Crossref needs no key. OpenAlex began requiring one in early 2026, so it is treated
as a bonus: without it you still get DOIs and publisher links, just not open-access
PDF links.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The default suite needs **no API key and no network**, and it passes on a fresh
clone. It drives the whole pipeline through its public entry point using stand-ins
for the model and for link resolution, so it tests what a user actually receives:
the file that gets written and the errors that get raised.

Live tests against the real APIs are opt-in and excluded by default:

```bash
pytest -m network
```

They skip when credentials are missing, so read the summary — a run where
everything skipped did not actually check anything.

## Troubleshooting

**"No text could be read from this PDF"** — it is a scan, so there is no text
layer. Run OCR on it first, then run the audit again.

**A lot of unresolved references** — usually a heavily formatted or scanned
reference list. Raise `--match-threshold` slightly to accept looser matches, but
check them: the point of the threshold is to stop wrong links being presented as
real ones.

**HTTP 429 from Crossref** — you are going too fast. Set `CITATION_AUDIT_MAILTO` so
your requests go to the polite pool, which has far higher limits.

**"The model returned a response that did not match the expected schema"** — the
model or endpoint has weak structured-output support. Try `gpt-4o` or another
model that supports it.

**Scanned PDFs** — extraction does not run OCR. A PDF with no text layer fails with
"No text could be read from this PDF". Run a dedicated OCR tool on it first, then audit
the result.

## Cost

Per PDF: one model request (a few more only if the document is long), plus one or
two free metadata lookups per unique reference. `gpt-4o-mini` on a typical
10-page paper is a fraction of a cent.

## How it fits together

```
main.py                    CLI, calls audit_pdf
citation_audit/
  pipeline.py              audit_pdf: the one public function
  pdf_text.py              PDF to Markdown, per page, plus chunking
  llm_client.py            ChatBackend protocol + the OpenAI implementation
  resolve.py               Crossref/OpenAlex, match scoring, caching, throttling
  report.py                renders the text report
  models.py                Pydantic schemas
  config.py                environment variables
```

The spec this was built from, including the reasoning behind each decision, is in
`specs/pdf-citation-audit.md`.

## Not in scope

Downloading the papers themselves and caching results between runs are deliberately
left out. This is a library and a command line tool; there is no server or UI here.