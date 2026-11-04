import os
import json

RESULT_DIR = "./results"
UPLOADED_DIR = "./pdfs"

def get_results(filenames: list[str]) -> list[dict]:
    # Initial variables
    END = "_result.json"
    # Error checks
    if type(filenames) != list:
        raise ValueError("input does not have the correct format")
    if len(filenames) == 0:
        return []
    files = os.listdir(RESULT_DIR)
    exist_files = []
    result = []
    
    # Checks for existing files in result folder
    for file in files:
        if file[:-len(END)] + ".pdf" in filenames:
            exist_files.append(file)

    # Reads the json file and adds to a list
    for file in exist_files:
        with open(f"{RESULT_DIR}/{file}", "r", encoding="utf-8") as fh:
            result.append(json.load(fh))
    return result



def get_status() -> list[dict]:
    # Initial variables
    END = ".pdf"
    uploaded_files = os.listdir(UPLOADED_DIR)
    uploaded_files.remove(".gitignore")
    result_files = os.listdir(RESULT_DIR)
    result_files.remove(".gitignore")
    result_list = []

    for file in uploaded_files:
        # If the file is uploaded but no _result.json for that file has been created, it does not have a reference list
        if file[:-len(END)] + "_result.json" not in result_files:
            result_list.append({
                    "name": file,
                    "status":"Waiting to start...",
                    "statusColor": "red",
                    "complete": False
                })
            continue

        with open(f"{RESULT_DIR}/{file[:-len(END)] + '_result.json'}", "r") as fh:
            data = json.load(fh)
            # If the file is uploaded and has _result.json, and has refValidated true, then the references have been validated
            if data["refValidated"]:
                result_list.append({
                    "name": file,
                    "status": f"{data['amountRefValidated']}/{len(data['references'])}",
                    "statusColor": "black",
                    "complete": True,
                })

            # If the file is uploaded and has _result.json, but has refValidated false, then the references have not been validated
            else:
                result_list.append({
                    "name": file,
                    "status": "Has created the reference list...",
                    "statusColor": "orange",
                    "complete": False
                })

    return result_list

def save_file(file):
    if file.content_type != "application/pdf":
        raise Exception("ERROR: file is not a pdf")
    existing_files = os.listdir("pdfs")
    if file.filename in existing_files:
        return ""
    data =  file.file.read()
    with open(f"pdfs/{file.filename}", "wb") as f:
        f.write(data)
    return file.filename

def save_files(files: list):
    filenames = []
    for file in files:        
        saved_name = save_file(file)
        if saved_name != "":
            filenames.append(saved_name)
    return {"filenames": [filenames]}

def save_references(pdf: str, reference_list: str):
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
            fh.seek(0)
            fh.write(json.dumps(content, indent=4))
            fh.truncate()
        return "reference added"
    except ValueError:
        return ""
