"""Extract the citations from one PDF, then check each one.

The program runs in two steps:

1. ``extract_citations_to_json`` reads PDF_FILE and writes every citation it finds,
   copied from the document, to RAW_JSON_FILE.
2. ``resolve_single_citation`` checks each of those citations against Crossref, OpenAlex
   and OpenLibrary, one at a time, and the corrected list is written to
   RESOLVED_JSON_FILE.

Change PDF_FILE to the document you want to check, then run:

    python main.py

Everything else comes from config.toml.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from citation_audit import (
    CitationAuditError,
    extract_citations_to_json,
    load,
    resolve_single_citation,
)
from citation_audit.extract import write_json_atomic
from citation_audit.verify import make_resolvers

# Windows consoles default to a legacy encoding, which renders accented author names
# and paper titles as mojibake while the run happens. The JSON files are always
# written as UTF-8 regardless of this.
for _stream in (sys.stdout, sys.stderr):
    _reconfigure = getattr(_stream, "reconfigure", None)
    if _reconfigure is not None:
        _reconfigure(encoding="utf-8", errors="replace")

# The PDF to audit, as a path relative to the folder this is run from. Forward slashes
# so one value works on Windows, macOS and Linux alike; Windows accepts them too, and a
# backslash here would be an invalid escape sequence rather than a path separator.
PDF_FILE = "Example material/example-manuscript-1.pdf"

# Step one writes the raw citations here: name, authors, year, venue, source and the
# entry text, exactly as the PDF prints them. Missing folders are created automatically.
RAW_JSON_FILE = "Example material/citations.json"

# Step two writes the checked citations here: the same fields, with the title and
# source corrected and correctAuthors/correctYear filled in from the record that was
# found. rawText becomes a note describing what was verified and what changed.
RESOLVED_JSON_FILE = "Example material/citations_resolved.json"

# Print extra detail while the run happens: the model priority order from config.toml,
# which model answered each chunk, and every model switch with its reason.
DEBUG = True


def main() -> None:
    """Extract PDF_FILE's citations, check them, and print where each file was written."""
    # Surface why a configured provider was skipped (usually an environment variable
    # that is not set) and every model switch. Without this, the logging calls in the
    # package have nowhere to go.
    logging.basicConfig(
        level=logging.INFO if DEBUG else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    # The SDK and its HTTP layers log every retry at INFO, which with DEBUG on buries
    # the model switches and the one error that matters under a stream of attempts.
    for noisy in ("httpx", "httpcore", "openai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        raw_path = extract_citations_to_json(
            PDF_FILE, RAW_JSON_FILE, progress=True, debug=DEBUG
        )
        raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise CitationAuditError("the extraction did not produce a JSON array")

        target = Path(RESOLVED_JSON_FILE)
        if not raw:
            # No references heading, or a bibliography with no entries. Write the
            # empty result so a stale file from an earlier run cannot be mistaken for
            # this run's output, and skip the lookup network entirely.
            write_json_atomic(target, [])
            print("No references were found; wrote empty citation lists.")
        else:
            # Load the settings and build the resolvers once. Reusing them across the
            # whole list shares the lookup caches and throttles requests to the public
            # APIs, instead of starting over for every citation.
            settings = load()
            link_resolver, book_resolver = make_resolvers(settings)
            resolved = []
            for position, citation in enumerate(raw, start=1):
                resolved.append(
                    resolve_single_citation(
                        citation,
                        settings=settings,
                        link_resolver=link_resolver,
                        book_resolver=book_resolver,
                        progress=True,
                    )
                )
                # Rewrite the file after every citation, so a lookup that fails or a
                # run that is interrupted still leaves everything found so far on
                # disk. The write goes through a temporary file first, so the JSON in
                # the target is never half-written no matter when it is opened.
                write_json_atomic(target, resolved)
                print(f"  [{position}/{len(raw)}] wrote {target.name}")
    except CitationAuditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        sys.exit(130)

    print(f"\nExtracted citations: {raw_path}")
    print(f"Resolved citations:  {target}")


if __name__ == "__main__":
    main()
