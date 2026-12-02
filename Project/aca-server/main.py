from fastapi import FastAPI, UploadFile, status, Response, Form
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, UploadFile, File, Query
from fastapi.responses import JSONResponse
from functions import save_files, get_results, get_status, save_references
from uvicorn import run
import os

# Global variables
from config import UNPROCESSED_DIR

# Setup
SIG = "/api"

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API calls
@app.post(SIG + "/upload")
async def upload_file(files: list[UploadFile] = File(...)):
    result = save_files(files)
    return result

@app.get(SIG + "/check-results")
def check_results(filenames: list[str] = Query(...)):
    result = get_results(filenames)
    return result

@app.get(SIG + "/check-status")
def check_status():
    result = get_status()
    return result

@app.get(SIG)
def root():
    return {"message": "Server is running"}

@app.post(SIG + "/save-reference-list", status_code=status.HTTP_200_OK)
def save_reference_list(pdf: str = Form(...), reference_list: str = Form(...), amountRefValidated: str = Form(...)):
    result = save_references(pdf, reference_list, amountRefValidated)
    if result != "":
        return Response(status_code=status.HTTP_200_OK)
    return Response(status_code=status.HTTP_304_NOT_MODIFIED)

# EXAMPLE FOR TESTING
class ComputeRequest(BaseModel):
    x: float
    y: float

@app.post(SIG + "/compute")
def compute(req: ComputeRequest):
    result = req.x ** req.y 
    return {"result": result}

if __name__ == "__main__":
    try:
        os.chdir("aca-server")
    except:
        pass
    directory_name = UNPROCESSED_DIR
    try:
        os.mkdir(directory_name)
        print(f"Directory '{directory_name}' created successfully.")
    except FileExistsError:
        print(f"Directory '{directory_name}' already exists.")
    run(app, host="0.0.0.0", port=8000)