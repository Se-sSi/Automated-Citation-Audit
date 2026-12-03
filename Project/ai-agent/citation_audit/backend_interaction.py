from pathlib import Path
import os
import json
import shutil

RESULT_END = "_result.json"

def update_reference_list(filename, result_dir, output_dir):
    reference_filename = f"{Path(filename).stem}_references.json"

    with open(f"{output_dir}/{reference_filename}", "r", encoding="utf-8") as f:
        data = json.load(f)

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result = json.load(f)

    # Save the data in a new json file with the correct format for the reference list
    formatted = result["references"]
    existing_ids = {ref["id"] for ref in formatted}

    for item in data:
        # Get name, authors and year from the original reference list
        if item.get("id") in existing_ids:
            for ref in formatted:
                if ref["id"] == item.get("id"):
                    ref["genMetaData"] = {
                        "name" : item.get("name",""),
                        "authors" : item.get("authors",""),
                        "correctAuthors" : (""),
                        "correctAuthorsBool" : None,
                        "year" : str(item.get("year","")),
                        "correctYear" : (""),
                        "correctYearBool" : None,
                        "source" : (""),
                        "venue": item.get("venue",""),
                        "rawText": item.get("rawText",""),
                        }
                    break

        else:        
            ref = {
                "id": item.get("id"),
                "metaData": {
                    "name" : (""),
                    "authors" : (""),
                    "correctAuthors" : (""),
                    "correctAuthorsBool" : None,
                    "year" : (""),
                    "correctYear" : (""),
                    "correctYearBool" : None,
                    "source" : (""),
                    "venue": (""),
                    "rawText": (""),
                },
                "genMetaData": {
                    "name" : item.get("name",""),
                    "authors" : item.get("authors",""),
                    "correctAuthors" : (""),
                    "correctAuthorsBool" : None,
                    "year" : str(item.get("year","")),
                    "correctYear" : (""),
                    "correctYearBool" : None,
                    "source" : (""),
                    "venue": item.get("venue",""),
                    "rawText": item.get("rawText",""),
                }
            }
            formatted.append(ref)

        result["references"] = formatted
        result["refListCreated"] = True

    # Save the data 
    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)


def update_reference_resolved(filename, result_dir, output_dir):
    references_resolved_filename = f"{Path(filename).stem}_references_resolved.json"

    with open(f"{output_dir}/{references_resolved_filename}", "r", encoding="utf-8") as f:
        data = json.load(f)

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result = json.load(f)

    formatted = []
    # How many references are correctly validated 
    validated = 0
    formatted = result["references"]

    existing_ids = {ref["id"] for ref in formatted}

    for item in data:
        # Check if the author and year is true or false 
        orginal_authors = item.get("authors", None)
        correct_authors = item.get("correctAuthors", None)  

        orginal_year =str(item.get("year", None))
        correct_year =str(item.get("correctYear", None))

        author_authenttication = False
        year_validation = False

        if orginal_authors == correct_authors and orginal_authors is not None:
            author_authenttication = True

        if orginal_year == correct_year and orginal_authors != None and correct_authors!= None:    
            year_validation = True
            
        # Add the copunt for correctli validated references 
        if author_authenttication and year_validation:
            validated += 1

        updated_fields = {
            "name" : item.get("name",""),
            "authors" : item.get("authors",""),
            "correctAuthors" : item.get("correctAuthors", ""),
            "correctAuthorsBool" : item.get("correctAuthors", "") == item.get("authors",""),
            "year" : str(item.get("year","")),
            "correctYear" : str(item.get("correctYear","")),
            "correctYearBool" : str(item.get("year","")) == str(item.get("correctYear","")),
            "source" : item.get("source", None),
        }
        # If the reference already exist only change the genMetaData 
        if item.get("id") in existing_ids:
            for ref in formatted:
                if ref["id"] == item.get("id"):
                    ref["genMetaData"].update(updated_fields)
                    break

        # Add new reference to the list if it does not exist
        else:
            ref = {
                "id": item.get("id"),
                "metaData": {
                    "name" : (""),
                    "authors" : (""),
                    "correctAuthors" : (""),
                    "correctAuthorsBool" : None,
                    "year" : (""),
                    "correctYear" : (""),
                    "correctYearBool" : None,
                    "source" : (""),
                    "venue": (""),
                    "rawText": (""),
                },
                "genMetaData": {
                    "venue": "",
                    "rawText": "",
                    **updated_fields
                }
            }
            formatted.append(ref)
        
    result["references"] = formatted
    result["amountRefValidated"] = validated
    result["refValidated"] = True

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)

def get_unprocessed_filename(unprocessedDir) -> str:
    files = os.listdir(unprocessedDir)
    files.remove(".gitignore")

    if len(files) == 0:
        return ""
    return files[0]

def move_unprocessed_file(filename, unprocessedDir, processedDir):
    shutil.move(f"{unprocessedDir}/{filename}", f"{processedDir}/{filename}")

def tell_started(filename, result_dir):
    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result = json.load(f)

    result["startedWork"] = True

    with open(f"{result_dir}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)
