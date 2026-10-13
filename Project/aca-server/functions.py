import os
import json

def get_results(filenames: list[str]) -> list[dict]:
    # Error checks
    if type(filenames) != list:
        raise ValueError("input does not have the correct format")
    if len(filenames) == 0:
        return []

    # Initial variables
    END = "_result.json" # Standard extension added to files. Are built as {original_filename} + "_result.json".
    RESULT_DIR = "./results"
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