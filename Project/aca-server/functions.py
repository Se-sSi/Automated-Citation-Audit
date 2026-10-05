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
        if file[:-len(END)] in filenames:
            exist_files.append(file)

    # Reads the json file and adds to a list
    for file in exist_files:
        with open(f"{RESULT_DIR}/{file}", "r", encoding="utf-8") as fh:
            result.append(json.load(fh))

    return result