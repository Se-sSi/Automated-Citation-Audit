from pathlib import Path
import json

def create_result_json(filename) -> None:
    RESULT_DIR = "../aca-server/results"

    start_dic = {
        "name": Path(filename).stem,
        "refValidated": False,
        "amountRefValidated": 0,
        "references": []
        }
    
    with open(f"{RESULT_DIR}/{Path(filename).stem}_result.json", "w") as fh:
        fh.write(json.dumps(start_dic, indent=4))

def update_reference_list(filename):
    RESULT_DIR = "../aca-server/results"
    RESULT_END = "_result.json"
    OUTPUT_DIR = "./output"
    REFERENCES_FILENAME = f"{Path(filename).stem}_references.json"

    with open(f"{OUTPUT_DIR}/{REFERENCES_FILENAME}", "r", encoding="utf-8") as f:
        data = json.load(f)

    with open(f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result = json.load(f)

    # Save the data in a new json file with the correct format for the reference list
    formatted = []

    for item in data:
        # Get name, authors and year from the original reference list
        ref = {
            "id": item.get("id"),
            "genMetaData": {
                "name" : item.get("name",""),
                "authors" : item.get("authors",""),
                "correctAuthors" : None,
                "year" : str(item.get("year","")),
                "correctYear" : None,
                "source" : None,
            }
        }
        formatted.append(ref)

    result["references"] = formatted

    # Save the data 
    with open(f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)


def update_reference_resolved(filename):
    RESULT_DIR = "../aca-server/results"
    RESULT_END = "_result.json"
    OUTPUT_DIR = "./output"
    REFERENCES_RESOLVED_FILENAME = f"{Path(filename).stem}_references_resolved.json"

    with open(f"{OUTPUT_DIR}/{REFERENCES_RESOLVED_FILENAME}", "r", encoding="utf-8") as f:
        data = json.load(f)

    with open(f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}", "r", encoding="utf-8") as f:
        result = json.load(f)

    formatted = []
    # How many references are correctly validated 
    validated = 0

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

        if orginal_year == correct_year:    
            year_validation = True
            
        # Add the copunt for correctli validated references 
        if author_authenttication and year_validation:
            validated += 1

        ref = {
            "id": item.get("id"),
            "genMetaData": {
                "name" : item.get("name",""),
                "authors" : item.get("authors",""),
                "correctAuthors" : author_authenttication,
                "year" : str(item.get("year","")),
                "correctYear" : year_validation,
                "source" : item.get("source", None),
            }
        }
        formatted.append(ref)

    result["references"] = formatted
    result["amountRefValidated"] = validated
    result["refValidated"] = True


    with open(f"{RESULT_DIR}/{Path(filename).stem}{RESULT_END}", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=4)