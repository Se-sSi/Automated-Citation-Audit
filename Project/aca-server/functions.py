# Imports
import os
import json
import sys
from pathlib import Path

# Global variables
from config import RESULT_DIR
from config import UNPROCESSED_DIR
from config import PROCESSED_DIR
from config import RESULT_END
from config import AI_OUTPUT_DIR

# Functions for API calls
def get_results(filenames: list[str]) -> list[dict]:
    # Initial variables
    END = "_result.json"
    # Error checks
    if type(filenames) != list:
        raise ValueError("input does not have the correct format")
    if len(filenames) == 0:
        return []

    # Initial variables
    files = os.listdir(RESULT_DIR)
    exist_files = []
    result = []
    
    # Checks for existing files in result folder
    for file in files:
        if file[:-len(RESULT_END)] + ".pdf" in filenames:
            exist_files.append(file)

    # Reads the json file and adds to a list
    for file in exist_files:
        #update_from_ai(file)
        with open(f"{RESULT_DIR}/{file}", "r", encoding="utf-8") as fh:
            result.append(json.load(fh))
                    
    return result

# function to update AI output
def update_from_ai(file:str) -> None:
    stem = file[:-len(RESULT_END)]
    pdf_name = f"{stem}.pdf"
    ref_path = Path(AI_OUTPUT_DIR) / f"{stem}_references.json"
    resolved_path = Path(AI_OUTPUT_DIR) / f"{stem}_references_resolved.json"
    
    if resolved_path.exists():
        update_reference_resolved(pdf_name, RESULT_DIR, AI_OUTPUT_DIR) # Should be imported from AI-agent 
    elif ref_path.exists():
        update_reference_list(pdf_name, RESULT_DIR, AI_OUTPUT_DIR)  # Should be imported from AI-agent


def get_status() -> list[dict]:
    # Status messages
    STATUS_MESSAGE_STARTED = "Working through references..."
    STATUS_MESSAGE_REFERENCES_DONE = "Has created the reference list..."
    STATUS_MESSAGE_WAITING = "Waiting to start..."

    # Status colors
    STATUS_COLOR_STARTED = "orange"
    STATUS_COLOR_REFERENCES_DONE = "orange"
    STATUS_COLOR_WAITING = "red"

    # Initial variables
    END = ".pdf"
    unprocessed_files = os.listdir(UNPROCESSED_DIR)
    unprocessed_files.remove(".gitignore")
    processed_files = os.listdir(PROCESSED_DIR)
    processed_files.remove(".gitignore")
    result_files = os.listdir(RESULT_DIR)
    result_files.remove(".gitignore")
    result_list = []

    for file in processed_files:
        with open(f"{RESULT_DIR}/{file[:-len(END)] + '_result.json'}", "r") as fh:
            data = json.load(fh)
            # If the file has been uploaded, reference list created and references validated then it is fully completed (finished)
            if data["refListCreated"] and data["refValidated"]:
                result_list.append({
                    "name": file,
                    "status": f"{data['amountRefValidated']}/{len(data['references'])}",
                    "statusColor": "black",
                    "complete": True,
                })

    for file in unprocessed_files:
        with open(f"{RESULT_DIR}/{file[:-len(END)] + '_result.json'}", "r") as fh:
            data = json.load(fh)

            # If the file has been uploaded, reference list created but it has not yet been validated (ongoing)
            if data["refListCreated"]:
                result_list.append({
                    "name": file,
                    "status": STATUS_MESSAGE_REFERENCES_DONE,
                    "statusColor": STATUS_COLOR_REFERENCES_DONE,
                    "complete": False
                })

            # If the file has been uploaded, and work has started on the reference list (ongoing)
            elif data["startedWork"]:
                result_list.append({
                    "name": file,
                    "status": STATUS_MESSAGE_STARTED,
                    "statusColor": STATUS_COLOR_STARTED,
                    "complete": False
                })

            # If the file is uploaded, but no reference list has been created yet (in queue)
            else:
                result_list.append({
                        "name": file,
                        "status":STATUS_MESSAGE_WAITING,
                        "statusColor": STATUS_COLOR_WAITING,
                        "complete": False
                    })

    return result_list

def save_file(file):
    if file.content_type != "application/pdf":
        raise Exception("ERROR: file is not a pdf")
    existing_files = os.listdir(UNPROCESSED_DIR)
    if file.filename in existing_files:
        return ""
    data =  file.file.read()
    with open(f"{UNPROCESSED_DIR}/{file.filename}", "wb") as f:
        f.write(data)
    return file.filename

def save_files(files: list):
    filenames = []
    for file in files:        
        saved_name = save_file(file)
        if saved_name != "":
            filenames.append(saved_name)
            create_result_json(file.filename)
    return {"filenames": [filenames]}

def create_result_json(filename) -> None:
    start_dic = {
        "name": Path(filename).stem,
        "startedWork": False,
        "refListCreated": False,
        "refValidated": False,
        "amountRefValidated": 0,
        "references": []
        }
    
    with open(f"{RESULT_DIR}/{Path(filename).stem}_result.json", "w") as fh:
        fh.write(json.dumps(start_dic, indent=4))

def save_references(pdf: str, reference_list: str, amountRefValidated: str):
    END = "_result.json"
    PDF_END = ".pdf"
    files = os.listdir(RESULT_DIR)
    result_name = f"{pdf[:-len(PDF_END)]}{END}"
    try:
        files.index(result_name)
        with open(f"{RESULT_DIR}/{result_name}", "r+", encoding="utf-8") as fh:
            content = json.load(fh)
            new_content = json.loads(reference_list)
            content["references"] = new_content
            content["amountRefValidated"] = amountRefValidated
            fh.seek(0)
            fh.write(json.dumps(content, indent=4))
            fh.truncate()
        return "reference added"
    except ValueError:
        return ""