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

