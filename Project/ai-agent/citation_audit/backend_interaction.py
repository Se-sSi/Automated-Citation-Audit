from pathlib import Path
import os
import json
import shutil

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

    output_data = reorganize_output(output_data) ### Not needed after AI-update

    # Fill in existing references with extracted data
    fields_to_transfer = [
        "name",
        "source",
        "authors",
        "year",
        "venue",
        "rawText"
        ]

    # Update already existing references
    for ref_res in result_data["references"]:
        ref_out = output_data.pop(ref_res["id"], "")
        if ref_out == None:
            continue
        for field in fields_to_transfer:

            # Special operations on fields 
            if field == "authors" and ref_out[field]:
                ref_res["genMetaData"][field] = seperate_authors(ref_out[field])

            else: # Default, no change between AI-output and result
                ref_res["genMetaData"][field] = ref_out[field]

    # Create new references with generated data
    for id in output_data:
        ref = get_empty_reference(id)
        for field in fields_to_transfer:

            # Special operations on fields
            if field == "authors" and output_data[id][field]:
                ref["genMetaData"][field] = seperate_authors(output_data[id][field])

            else: # Default, no change between AI-output and result
                ref["genMetaData"][field] = output_data[id][field]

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

    output_data = reorganize_output(output_data) ### Not needed after AI-update

    # Fill in existing references with extracted data
    fields_to_transfer = [
        "source",
        "venue",
        "correctAuthors",
        "correctYear",
        ]

    # Update already existing references
    for ref_res in result_data["references"]:
        ref_out = output_data.pop(ref_res["id"], None)
        if ref_out == None:
            continue

        for field in fields_to_transfer:

            # Special operations on fields 
            if field == "correctAuthors" and ref_out[field]:
                ref_res["genMetaData"][field] = seperate_authors(ref_out[field])

            elif field == "source" and ref_res["genMetaData"][field]:
                continue # Don't override extracted source if existing - Will not be needed after AI-changes

            elif field == "venue" and ref_res["genMetaData"][field]:
                continue # Don't override extracted source if existing - Will not be needed after AI-changes
                
            else: # Default, no change between AI-output and result
                ref_res["genMetaData"][field] = ref_out[field]

    # Set other variables
    refValid = 0
    for ref in result_data["references"]:
        if ref["genMetaData"]["correctAuthors"]:
            ref["genMetaData"]["correctAuthorsBool"] = check_authors(ref["genMetaData"]["authors"], ref["genMetaData"]["correctAuthors"])
        if ref["genMetaData"]["correctYear"]:
            ref["genMetaData"]["correctYearBool"] = ref["genMetaData"]["year"] == ref["genMetaData"]["correctYear"]

        if ref["genMetaData"]["correctAuthorsBool"] and ref["genMetaData"]["correctYearBool"]:
            refValid += 1
            
    result_data["amountRefValidated"] = refValid
    result_data["refValidated"] = True

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result_data, f, indent=4)

def check_authors(extracted_authors: list, lookup_authors: list) -> bool:
    """
    Checks if extracted authors are matching the lookup authors
    """
    # Wrong number of authors
    if len(extracted_authors) != len(lookup_authors):
        return False

    correct = 0
    for ex_author in extracted_authors:
        for lo_author in lookup_authors:
            # I remove dots since it shouldn't be the reason for incorrect - this should be made known to the reviewer
            ex_author = ex_author.replace(".", "")
            lo_author = lo_author.replace(".", "")

            if ex_author == lo_author:
                correct += 1
                break

    return correct == len(extracted_authors)

def seperate_authors(authors: str) -> list:
    """
    Splits the authors into lists, making them easier to compare
    """
    authors = authors.split(",")
    for i in range(len(authors)):
        authors[i] = authors[i].strip()
    return authors
        
# Not needed after AI-update
def reorganize_output(data: list[dict]) -> dict:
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
        ["authors", ""],
        ["correctAuthors", ""],
        ["correctAuthorsBool", None],
        ["year", ""],
        ["correctYear", ""],
        ["correctYearBool", None],
        ["source", ""],
        ["venue", ""],
        ["rawText", ""]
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