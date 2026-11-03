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
import time

from citation_audit import (
    CitationAuditError,
    extract_citations_to_json,
    load,
    resolve_single_citation,
)

from citation_audit.backend_interaction import (
    get_unprocessed_filename,
    update_reference_list,
    update_reference_resolved,
    move_unprocessed_file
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

RESULT_DIR = "../aca-server/results"
UNPROCESSED_DIR = "../aca-server/unprocessed_pdfs"
PROCESSED_DIR = "../aca-server/processed_pdfs"
OUTPUT_DIR = "./output"
SLEEP_TIMER = 5

# FILENAME = "example-manuscript-1.pdf"
# REFERENCES_FILENAME = f"{Path(FILENAME).stem}_references.json"
# REFERENCES_RESOLVED_FILENAME = f"{Path(FILENAME).stem}_references_resolved.json"

# # The PDF to audit, as a path relative to the folder this is run from. Forward slashes
# # so one value works on Windows, macOS and Linux alike; Windows accepts them too, and a
# # backslash here would be an invalid escape sequence rather than a path separator.
# PDF_FILE = f"{UNPROCESSED_DIR}/{FILENAME}"

# # Step one writes the raw citations here: name, authors, year, venue, source and the
# # entry text, exactly as the PDF prints them. Missing folders are created automatically.
# RAW_JSON_FILE = f"{OUTPUT_DIR}/{REFERENCES_FILENAME}"

# # Step two writes the checked citations here: the same fields, with the title and
# # source corrected and correctAuthors/correctYear filled in from the record that was
# # found. rawText becomes a note describing what was verified and what changed.
# RESOLVED_JSON_FILE = f"{OUTPUT_DIR}/{REFERENCES_RESOLVED_FILENAME}"

# Print extra detail while the run happens: the model priority order from config.toml,
# which model answered each chunk, and every model switch with its reason.
DEBUG = True

def main() -> None:
    while True:
        filename = get_unprocessed_filename(UNPROCESSED_DIR)

        if filename != "":
            print(f"Found file. Working with file: {filename}")

            references_filename = f"{Path(filename).stem}_references.json"
            references_resolved_filename = f"{Path(filename).stem}_references_resolved.json"

            pdf_file = f"{UNPROCESSED_DIR}/{filename}"
            raw_json_file = f"{OUTPUT_DIR}/{references_filename}"
            resolved_json_file = f"{OUTPUT_DIR}/{references_resolved_filename}"

            agent_work(filename, pdf_file, raw_json_file, resolved_json_file)

            move_unprocessed_file(filename, UNPROCESSED_DIR, PROCESSED_DIR)

        else:
            print(f"Did not find file. Sleeping {SLEEP_TIMER} seconds")

            time.sleep(SLEEP_TIMER)


def agent_work(filename, pdf_file, raw_json_file, resolved_json_file):
    """Extract PDF_FILE's citations, check them, and print where each file was written."""
    # Surface why a configured provider was skipped (usually an environment variable
    # that is not set) and every model switch. Without this, the logging calls in the
    # package have nowhere to go.

    logging.basicConfig(
        level=logging.INFO if DEBUG else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    try:
        raw_path = extract_citations_to_json(
            pdf_file, raw_json_file, progress=True, debug=DEBUG
        )
        raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise CitationAuditError("the extraction did not produce a JSON array")

        # Load the settings and build the resolvers once. Reusing them across the whole
        # list shares the lookup caches and throttles requests to the public APIs,
        # instead of starting over for every citation.
        settings = load()
        link_resolver, book_resolver = make_resolvers(settings)
        resolved = []
        target = Path(resolved_json_file)

        update_reference_list(filename, RESULT_DIR, OUTPUT_DIR)
        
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
            # Rewrite the file after every citation, so a lookup that fails or a run
            # that is interrupted still leaves everything found so far on disk. The
            # write goes through a temporary file first, so the JSON in the target is
            # never half-written no matter when it is opened.
            write_json_atomic(target, resolved)
            print(f"  [{position}/{len(raw)}] wrote {target.name}")

        update_reference_resolved(filename, RESULT_DIR, OUTPUT_DIR)

    except CitationAuditError as exc:
        sys.exit(f"error: {exc}")

    print(f"\nExtracted citations: {raw_path}")
    print(f"Resolved citations:  {target}")

if __name__ == "__main__":
    main()
