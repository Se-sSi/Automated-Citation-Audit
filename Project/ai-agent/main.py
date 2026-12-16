"""Queue worker for the combined project's ACA server.

This is the copy to put in the combined project at::

    Project/ai-agent/main.py

Run from the ``ai-agent`` folder (``start.bat`` does this):

    python main.py

It is not used by this repository; ``Project/main.py`` is the standalone runner for
the example PDFs.

The package writes its audit files as objects keyed by citation id, with
``extracted*`` / ``lookup*`` fields: ``output/<stem>_references.json`` for the printed
entries and ``output/<stem>_references_resolved.json`` for the lookup values. Those
are the files the backend reads, and that is the only shape this file produces once
``backend_interaction.py`` reads them itself. Until then a single marked block below
translates them to the older flat record names.

The server leaves a PDF in ``unprocessed_pdfs`` and reads
``results/<stem>_result.json``. For each queued PDF this file extracts the citations,
looks them up, keeps the result file in step, and moves the PDF to
``processed_pdfs``.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

from citation_audit import (
    CitationAuditError,
    extract_citations_to_json,
    load,
    resolve_single_citation,
)
from citation_audit.backend_interaction import (
    get_unprocessed_filename,
    move_unprocessed_file,
    tell_started,
    update_reference_list,
    update_reference_resolved,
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

# Print extra detail while the run happens: the model priority order from config.toml,
# which model answered each chunk, and every model switch with its reason.
DEBUG = True

# ---------------------------------------------------------------------------
# TEMPORARY: `backend_interaction.py` still reads the records under their old flat
# names ("name", "authors", "correctAuthors", ...), while the package writes the
# `extracted*` / `lookup*` names. This block renames the fields in the two audit
# files so the current backend can read them.
#
# When `backend_interaction.py` is updated to read the keyed files, delete this whole
# block and the `_rewrite_as_legacy_input(...)` calls in `agent_work`. The file
# paths and the backend calls are already the ones that will still be used.
# ---------------------------------------------------------------------------
_BACKEND_FIELD_NAMES = {
    "extracted": {
        "name": "extractedName",
        "authors": "extractedAuthors",
        "year": "extractedYear",
        "venue": "extractedVenue",
        "source": "extractedSource",
        "rawText": "extractedRawText",
    },
    "lookup": {
        "correctAuthors": "lookupAuthors",
        "correctYear": "lookupYear",
        "venue": "lookupVenue",
        "source": "lookupSource",
    },
}


def _rewrite_as_legacy_input(path: Path, names: dict[str, str]) -> None:
    """Rename the fields of one id-keyed audit file to the backend's flat names."""
    keyed = json.loads(Path(path).read_text(encoding="utf-8"))
    records = [
        {"id": citation_id, **{flat: item.get(keys, "") for flat, keys in names.items()}}
        for citation_id, item in keyed.items()
    ]
    write_json_atomic(path, records)


def main() -> None:
    """Audit every PDF the server queues, then move it out of the queue."""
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

    while True:
        filename = get_unprocessed_filename(UNPROCESSED_DIR)

        if filename == "":
            print(f"Did not find file. Sleeping {SLEEP_TIMER} seconds")
            time.sleep(SLEEP_TIMER)
            continue

        print(f"Found file. Working with file: {filename}")
        stem = Path(filename).stem

        pdf_file = f"{UNPROCESSED_DIR}/{filename}"
        raw_json_file = f"{OUTPUT_DIR}/{stem}_references.json"
        resolved_json_file = f"{OUTPUT_DIR}/{stem}_references_resolved.json"

        agent_work(filename, pdf_file, raw_json_file, resolved_json_file)

        move_unprocessed_file(filename, UNPROCESSED_DIR, PROCESSED_DIR)


def agent_work(filename, pdf_file, raw_json_file, resolved_json_file):
    """Extract PDF_FILE's citations, check them, and update the server's report."""
    tell_started(filename, RESULT_DIR)

    raw_path = None
    target = Path(resolved_json_file)
    try:
        raw_path = extract_citations_to_json(
            pdf_file, raw_json_file, progress=True, debug=DEBUG
        )
        raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise CitationAuditError("the extraction did not produce a JSON object")

        # # TEMPORARY: rename the fields for the current backend.
        # _rewrite_as_legacy_input(Path(raw_path), _BACKEND_FIELD_NAMES["extracted"])

        # The reference list exists as soon as extraction finishes, so the website can
        # show the printed entries while the lookups are still running.
        update_reference_list(filename, RESULT_DIR, OUTPUT_DIR)

        if not raw:
            # No references heading, or a bibliography with no entries. Write the
            # empty result so a stale file from an earlier run cannot be mistaken for
            # this run's output, and skip the lookup network entirely.
            write_json_atomic(target, {})
            # # TEMPORARY: rename the fields for the current backend.
            # _rewrite_as_legacy_input(target, _BACKEND_FIELD_NAMES["lookup"])
            update_reference_resolved(filename, RESULT_DIR, OUTPUT_DIR)
            print("No references were found; wrote an empty object.")
        else:
            # Load the settings and build the resolvers once. Reusing them across the
            # whole list shares the lookup caches and throttles requests to the public
            # APIs, instead of starting over for every citation.
            settings = load()
            link_resolver, book_resolver = make_resolvers(settings)
            resolved: dict[str, object] = {}
            for position, (citation_id, extracted) in enumerate(raw.items(), start=1):
                resolved.update(
                    resolve_single_citation(
                        {**extracted, "id": citation_id},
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
                # # TEMPORARY: rename the fields for the current backend.
                # _rewrite_as_legacy_input(target, _BACKEND_FIELD_NAMES["lookup"])
                print(f"  [{position}/{len(raw)}] wrote {target.name}")

                update_reference_resolved(filename, RESULT_DIR, OUTPUT_DIR)

    except CitationAuditError as exc:
        sys.exit(f"error: {exc}")

    print(f"\nExtracted citations: {raw_path}")
    print(f"Resolved citations:  {target}")


if __name__ == "__main__":
    main()
