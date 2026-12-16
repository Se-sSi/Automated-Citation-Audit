from pathlib import Path
import os
import json
import shutil
import re
from urllib.parse import urlparse

RESULT_END = "_result.json"

def get_unprocessed_filename(unprocessedDir: str) -> str:
    """
    Gets one unprocessed pdf's name and returns it
    """

    files = os.listdir(unprocessedDir)
    files.remove(".gitignore")

    if len(files) == 0:
        return ""
    return files[0]

def move_unprocessed_file(filename: str, unprocessedDir: str, processedDir: str) -> None:
    """
    Moves a file from unprocessed to processed after the AI-agent is done with it
    """

    shutil.move(f"{unprocessedDir}/{filename}", f"{processedDir}/{filename}")

def tell_started(filename: str, result_dir: str) -> None:
    """
    Updates a certains pdfs status to started
    """
    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result = json.load(f)

    result["startedWork"] = True

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)

def update_reference_list(filename: str, result_dir: str, output_dir: str) -> None:
    """
    Updates results with extracted references output from the AI-agent
    """
    reference_filename = f"{Path(filename).stem}_references.json"

    with open(f"{output_dir}/{reference_filename}", "r", encoding="utf-8") as f:
        output_data = json.load(f)

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result_data = json.load(f)

    # Fill in existing references with extracted data, indexed 
    fields_to_transfer = [
    # [AI-output name, result.json name]
        ["extractedName", "name"],
        ["extractedSource", "source"],
        ["extractedAuthors", "authors"],
        ["extractedYear", "year"],
        ["extractedVenue", "venue"],
        ["extractedRawText", "rawText"],
        ]

    # Update already existing references
    for ref_res in result_data["references"]:
        ref_out = output_data.pop(ref_res["id"], None)
        if ref_out == None:
            continue
        for field in fields_to_transfer:
            if not ref_out[field[0]]: ## Dont know if still needed
                continue

            # Special operations on fields 
            if field[0] == "extractedAuthors":
                ref_res["genMetaData"][field[1]] = seperate_authors(ref_out[field[0]])

            else: # Default, no change between AI-output and result
                ref_res["genMetaData"][field[1]] = ref_out[field[0]]

    # Create new references with generated data
    for id in output_data:
        ref = get_empty_reference(id)
        for field in fields_to_transfer:
            if not output_data[id][field[0]]:
                continue

            # Special operations on fields
            if field[0] == "extractedAuthors":
                ref["genMetaData"][field[1]] = seperate_authors(output_data[id][field[0]])

            else: # Default, no change between AI-output and result
                ref["genMetaData"][field[1]] = output_data[id][field[0]]

        result_data["references"].append(ref)

    # Set other variables
    result_data["refListCreated"] = True

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result_data, f, indent=4)

def update_reference_resolved(filename: str, result_dir: str, output_dir: str) -> None:
    """
    Updates results with lookup references output from the AI-agent
    """
    reference_filename = f"{Path(filename).stem}_references_resolved.json"

    with open(f"{output_dir}/{reference_filename}", "r", encoding="utf-8") as f:
        output_data = json.load(f)

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result_data = json.load(f)

    # Fill in existing references with extracted data
    fields_to_transfer = [
    # [AI-output name, result.json name]
        ["lookupSource", "lookupSource"],
        ["lookupVenue", "venue"],
        ["lookupAuthors", "correctAuthors"],
        ["lookupYear", "correctYear"],
        ["lookupName", "lookupName"],
        ["lookupInfo", "lookupInfo"],
        ["lookupDatabase", "lookupDatabase"],
        ["lookupMethod", "lookupMethod"],
        ["lookupSearch", "lookupSearch"],
        ["lookupConfidence", "lookupConfidence"],
        ["lookupType", "lookupType"],
        ]

    # Update already existing references
    for ref_res in result_data["references"]:
        ref_out = output_data.pop(ref_res["id"], None)
        if ref_out == None:
            continue

        for field in fields_to_transfer:
            if not ref_out[field[0]]:
                continue

            # Special operations on fields 
            if field[0] == "lookupAuthors":
                ref_res["genMetaData"][field[1]] = seperate_authors(ref_out[field[0]])

            elif field[0] == "lookupSource" and ref_res["genMetaData"][field[1]]:
                continue # Don't override extracted source if existing - Will not be needed after AI-changes

            else: # Default, no change between AI-output and result
                ref_res["genMetaData"][field[1]] = ref_out[field[0]]

    # Set other variables
    refValid = 0
    for ref in result_data["references"]:
        if ref["genMetaData"]["correctAuthors"]:
            ref["genMetaData"]["correctAuthorsBool"] = check_authors(ref["genMetaData"]["authors"], ref["genMetaData"]["correctAuthors"])
        if ref["genMetaData"]["correctYear"]:
            ref["genMetaData"]["correctYearBool"] = ref["genMetaData"]["year"] == ref["genMetaData"]["correctYear"]
        if ref["genMetaData"]["source"] or ref["genMetaData"]["lookupSource"]:
            ref["genMetaData"]["correctSource"] = check_source_status(ref["genMetaData"]["source"], ref["genMetaData"]["lookupSource"])

        if ref["genMetaData"]["correctAuthorsBool"] and ref["genMetaData"]["correctYearBool"]:
            refValid += 1
            
    result_data["amountRefValidated"] = refValid
    result_data["refValidated"] = True

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result_data, f, indent=4)

def _is_url(source: str | None) -> bool:
    if not source:  # None or empty string
        return False

    source = source.strip()
    if any(char.isspace() for char in source):
        return False

    try:
        parsed = urlparse(source)
        host = parsed.hostname
    except ValueError:  # malformed URL, e.g. "http://[abc"
        return False

    return (
        parsed.scheme in ("http", "https")
        and host is not None
        and "." in host.strip(".")
    )

def check_source_status(extracted_source: str, lookup_source: str):
    return _is_url(extracted_source) or _is_url(lookup_source)

def check_authors(extracted_authors: list, lookup_authors: list) -> bool:
    """
    Checks if extracted authors are matching the lookup authors
    """
    remaining = lookup_authors.copy()

    # Wrong number of authors
    if len(extracted_authors) != len(lookup_authors):
        return False

    correct = 0
    for ex_author in extracted_authors:
        for lo_author in remaining:
            if compare_2_authors(ex_author, lo_author):
                correct += 1
                remaining.remove(lo_author)
                break

    return correct == len(extracted_authors)

def compare_2_authors(name1: str, name2: str) -> bool:
    """
    Compares two author names part by part. A single-letter part is
    treated as an initial and matches any part starting with that letter.

    The parts of name2 are rotated, so the surname can be first in one
    name and last in the other. Periods, commas and extra spaces are
    ignored. Comparison is case-sensitive.
    """
    parts1 = name1.replace(".", " ").replace(",", " ").split()
    parts2 = name2.replace(".", " ").replace(",", " ").split()

    if not parts1 or len(parts1) != len(parts2):
        return False

    for i in range(len(parts2)):
        # Move the first i parts to the end
        rotated = parts2[i:] + parts2[:i]

        if all(parts_match(a, b) for a, b in zip(parts1, rotated)):
            return True

    return False

def parts_match(a: str, b: str) -> bool:
    """
    True if the parts are equal, or one is an initial of the other.
    """
    return a == b or (min(len(a), len(b)) == 1 and a[0] == b[0])

def seperate_authors(authors: str) -> list:
    """
    Splits the authors into lists, making them easier to compare
    """
    # Only apply if the string starts with "Surname, X."
    if re.match(r"\s*[^,.]{2,},\s*[^\W\d_]\.", authors):
        authors = re.sub(r"([^\W\d_]{2,}),\s*(?=[^\W\d_]\.)", r"\1 ", authors)

    # Changed: split on ",", "&" and "and", and drop empty entries
    parts = re.split(r",|&|\band\b", authors)
    return [part.strip() for part in parts if part.strip()]
        
# Not needed after AI-update
def _legacy_reorganize_output(data: list[dict]) -> dict:
    data = data.copy()
    org_dict = {}
    for ref in data:
        id = ref.pop("id", )
        org_dict[id] = ref

    return org_dict

def get_empty_reference(id: str) -> dict:
    """
    Creates an empty reference with set default values
    """

    # pairs of [field name, default value]
    fields = [
        ["name", ""],
        ["correctSource", None],
        ["authors", []],
        ["correctAuthors", []],
        ["correctAuthorsBool", None],
        ["year", ""],
        ["correctYear", ""],
        ["correctYearBool", None],
        ["source", ""],
        ["venue", ""],
        ["rawText", ""],
        ["lookupName", ""],
        ["lookupSource", ""],
        ["lookupInfo", ""],
        ["lookupDatabase", ""],
        ["lookupMethod", ""],
        ["lookupSearch", ""],
        ["lookupConfidence", None],
        ["lookupType", ""],
    ]

    # Outer shell of a reference
    empty_ref = {
        "id": id,
        "metaData": {},
        "genMetaData": {}
    }

    # Filling metaData and genMetaData with default values
    for field in fields:
        empty_ref["metaData"][field[0]] = field[1]
        empty_ref["genMetaData"][field[0]] = field[1]

    return empty_ref

if __name__ == "__main__": # TEST
    update_reference_list("example-manuscript-1", "../aca-server/results", "./output")
    update_reference_resolved("example-manuscript-1", "../aca-server/results", "./output")
    update_reference_list("example-manuscript-2", "../aca-server/results", "./output")
    update_reference_resolved("example-manuscript-2", "../aca-server/results", "./output")
    update_reference_list("example-manuscript-3", "../aca-server/results", "./output")
    update_reference_resolved("example-manuscript-3", "../aca-server/results", "./output")
    update_reference_list("example-manuscript-4", "../aca-server/results", "./output")
    update_reference_resolved("example-manuscript-4", "../aca-server/results", "./output")