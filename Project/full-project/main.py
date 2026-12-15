"""Queue worker for the combined project's ACA server.

This is the copy to put in the combined project at::

    Project/ai-agent/main.py

Run from the ``ai-agent`` folder (``start.bat`` does this):

    python main.py

It is not used by this repository; ``Project/main.py`` is the standalone runner for
the example PDFs. This file keeps the server bridge inside it, so copying this one
file over is enough — it does not import ``citation_audit.backend_interaction``.

The server leaves a PDF in ``unprocessed_pdfs`` and reads
``results/<stem>_result.json``. For each queued PDF this file extracts the citations
to ``output/<stem>_references.json``, looks them up into
``output/<stem>_references_resolved.json``, keeps the result file in step, and moves
the PDF to ``processed_pdfs``. Both audit files are objects keyed by citation id: the
extraction file holds the printed ``extracted*`` values, the lookup file holds the
record's ``lookup*`` values, blank when nothing matched.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import time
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

RESULT_DIR = "../aca-server/results"
UNPROCESSED_DIR = "../aca-server/unprocessed_pdfs"
PROCESSED_DIR = "../aca-server/processed_pdfs"
OUTPUT_DIR = "./output"
SLEEP_TIMER = 5

# The result file the server creates when a PDF is uploaded and the website reads back.
RESULT_END = "_result.json"

# The keys the website reads in both `metaData` (manual input) and `genMetaData`
# (what the tool generated). Keeping the same keys in both blocks is required:
# `referencesOutput.jsx` walks the generated keys and reads the manual one for each.
# Authors are lists, because `AuthorsText` calls `.map` on them; a string there is
# what raises "(intermediate value).map is not a function".
EMPTY_META = {
    "name": "",
    "correctStatus": None,
    "authors": [],
    "correctAuthors": [],
    "correctAuthorsBool": None,
    "year": "",
    "correctYear": "",
    "correctYearBool": None,
    "source": "",
    "venue": "",
    "rawText": "",
}

def empty_meta() -> dict:
    """A fresh metadata block; lists are copied so no two references share one."""
    return {
        key: list(value) if isinstance(value, list) else value
        for key, value in EMPTY_META.items()
    }


# Print extra detail while the run happens: the model priority order from config.toml,
# which model answered each chunk, and every model switch with its reason.
DEBUG = True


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

    # An earlier version of this file wrote author strings into the result files;
    # repairing them once at startup keeps those manuscripts readable.
    normalize_saved_results()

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

        move_unprocessed_file(filename)


def agent_work(filename, pdf_file, raw_json_file, resolved_json_file):
    """Extract PDF_FILE's citations, check them, and update the server's report."""
    tell_started(filename)

    raw_path = None
    target = Path(resolved_json_file)
    try:
        raw_path = extract_citations_to_json(
            pdf_file, raw_json_file, progress=True, debug=DEBUG
        )
        raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise CitationAuditError("the extraction did not produce a JSON object")

        # The reference list exists as soon as extraction finishes, so the website can
        # show the printed entries while the lookups are still running.
        update_reference_list(filename)

        if not raw:
            # No references heading, or a bibliography with no entries. Write the
            # empty result so a stale file from an earlier run cannot be mistaken for
            # this run's output, and skip the lookup network entirely.
            write_json_atomic(target, {})
            print("No references were found; wrote an empty object.")
            update_reference_resolved(filename)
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
                print(f"  [{position}/{len(raw)}] wrote {target.name}")

                update_reference_resolved(filename)

    except CitationAuditError as exc:
        sys.exit(f"error: {exc}")

    print(f"\nExtracted citations: {raw_path}")
    print(f"Resolved citations:  {target}")


def get_unprocessed_filename(folder) -> str:
    """The first queued PDF's name, or an empty string when the queue is empty."""
    files = [name for name in os.listdir(folder) if name != ".gitignore"]
    return files[0] if files else ""


def move_unprocessed_file(filename) -> None:
    """Move a finished PDF from the queue to the processed folder."""
    shutil.move(f"{UNPROCESSED_DIR}/{filename}", f"{PROCESSED_DIR}/{filename}")


def tell_started(filename) -> None:
    """Mark the uploaded PDF as being worked on, so the website shows progress."""
    path = f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}"
    with open(path, encoding="utf-8") as f:
        result = json.load(f)

    result["startedWork"] = True

    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)


def separate_authors(authors) -> list[str]:
    """Split one printed author string into the list the website renders.

    An extraction field holds the printed author sentence as one string; the
    website stores and compares authors as a list.
    """
    if isinstance(authors, list):
        return [str(name).strip() for name in authors if str(name).strip()]
    return [name.strip() for name in str(authors or "").split(",") if name.strip()]


def compare_author_names(name1: str, name2: str) -> bool:
    """True when two printed names agree, treating a one-letter part as an initial.

    This is the same comparison `referencesOutput.jsx` uses to highlight authors,
    so the flag the tool writes and the marks the page draws never disagree.
    """
    parts1 = name1.replace(".", "").split(" ")
    parts2 = name2.replace(".", "").split(" ")
    if len(parts1) != len(parts2):
        return False
    if "" in parts1 or "" in parts2:
        return False

    for left, right in zip(parts1, parts2, strict=True):
        if left == right:
            continue
        if (len(left) == 1 or len(right) == 1) and left[0] == right[0]:
            continue
        return False
    return True


def authors_match(printed: list[str], record: list[str]) -> bool:
    """True when the record lists the same authors as the printed entry, in any order."""
    if len(printed) != len(record):
        return False

    remaining = list(record)
    for name in printed:
        for index, candidate in enumerate(remaining):
            if compare_author_names(name, candidate):
                remaining.pop(index)
                break
        else:
            return False
    return True


def normalize_saved_results() -> None:
    """Turn author strings in existing result files into the lists the website reads."""
    for path in Path(RESULT_DIR).glob(f"*{RESULT_END}"):
        try:
            with open(path, encoding="utf-8") as f:
                result = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"warning: could not read {path.name}: {exc}")
            continue

        changed = False
        for ref in result.get("references", []):
            for block in ("metaData", "genMetaData"):
                meta = ref.get(block)
                if not isinstance(meta, dict):
                    continue
                for field, default in EMPTY_META.items():
                    if field not in meta:
                        meta[field] = list(default) if isinstance(default, list) else default
                        changed = True
                for field in ("authors", "correctAuthors"):
                    value = meta.get(field)
                    if not isinstance(value, list):
                        meta[field] = separate_authors(value)
                        changed = True

        if changed:
            write_json_atomic(path, result)


def update_reference_list(filename) -> None:
    """Copy the printed entries from the extraction file into the result file."""
    path = f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}"
    with open(
        f"{OUTPUT_DIR}/{Path(filename).stem}_references.json", encoding="utf-8"
    ) as f:
        extracted = json.load(f)

    with open(path, encoding="utf-8") as f:
        result = json.load(f)

    formatted = result["references"]
    existing_ids = {ref["id"] for ref in formatted}

    for citation_id, item in extracted.items():
        generated = {
            "name": item.get("extractedName", ""),
            "authors": separate_authors(item.get("extractedAuthors", "")),
            "year": str(item.get("extractedYear", "")),
            "venue": item.get("extractedVenue", ""),
            "source": item.get("extractedSource", ""),
            "rawText": item.get("extractedRawText", ""),
        }
        # If the reference already exists only refresh the generated block; the record
        # values are filled in later, one citation at a time.
        if citation_id in existing_ids:
            for ref in formatted:
                if ref["id"] == citation_id:
                    ref["genMetaData"] = {**empty_meta(), **generated}
                    break
        else:
            formatted.append(
                {
                    "id": citation_id,
                    "metaData": empty_meta(),
                    "genMetaData": {**empty_meta(), **generated},
                }
            )

    # Outside the loop: an extraction with no entries must still mark the list as
    # created, or the server reports the file as waiting forever.
    result["references"] = formatted
    result["refListCreated"] = True

    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)


def update_reference_resolved(filename) -> None:
    """Copy the catalogue values from the lookup file into the result file."""
    path = f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}"
    with open(
        f"{OUTPUT_DIR}/{Path(filename).stem}_references_resolved.json", encoding="utf-8"
    ) as f:
        lookup = json.load(f)

    with open(path, encoding="utf-8") as f:
        result = json.load(f)

    formatted = result["references"]
    by_id = {ref["id"]: ref for ref in formatted}
    # How many references are correctly validated
    validated = 0

    for citation_id, item in lookup.items():
        ref = by_id.get(citation_id)
        if ref is None:
            # The lookup should never invent an id, but a new entry is cheaper than
            # dropping what the record found.
            ref = {
                "id": citation_id,
                "metaData": empty_meta(),
                "genMetaData": empty_meta(),
            }
            formatted.append(ref)
            by_id[citation_id] = ref

        meta = ref["genMetaData"]
        # Result files written before authors were lists hold a string here; convert
        # it so one stale entry cannot crash the page on its next render.
        printed_authors = separate_authors(meta.get("authors", []))
        meta["authors"] = printed_authors
        printed_year = str(meta.get("year", ""))
        lookup_authors = separate_authors(item.get("lookupAuthors", ""))
        lookup_year = str(item.get("lookupYear", ""))

        # The title and link are corrected outright when a record matched; the author
        # and year keep the printed value and flag whether the record agrees with it.
        meta["name"] = item.get("lookupName") or meta.get("name", "")
        meta["correctAuthors"] = lookup_authors
        # A blank record field means nothing was checked, so the flag stays null
        # rather than claiming the printed value is wrong.
        meta["correctAuthorsBool"] = (
            authors_match(printed_authors, lookup_authors) if lookup_authors else None
        )
        meta["correctYear"] = lookup_year
        meta["correctYearBool"] = (
            lookup_year == printed_year if lookup_year else None
        )
        meta["correctStatus"] = (
            bool(meta["correctAuthorsBool"] and meta["correctYearBool"])
            if meta["correctAuthorsBool"] is not None
            and meta["correctYearBool"] is not None
            else None
        )
        meta["source"] = item.get("lookupSource") or meta.get("source", "")

        if meta["correctAuthorsBool"] and meta["correctYearBool"]:
            validated += 1

    result["references"] = formatted
    result["amountRefValidated"] = validated
    result["refValidated"] = True

    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)


if __name__ == "__main__":
    main()
