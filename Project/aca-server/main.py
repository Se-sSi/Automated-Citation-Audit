from fastapi import FastAPI, UploadFile
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, UploadFile, File
import pymupdf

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
    for file in files:
        doc = pymupdf.open(file.file)
        texts = []
        for page in doc:
            texts.append(page.get_text())
        full_text = "\n\n".join(texts)
        with open(f"pdfs/{file.filename}.txt", "w", encoding="utf-8") as f:
            f.write(full_text)
        print(file.file)
    return {"filenames": [file.filename for file in files]}

# EXAMPLE FOR TESTING
class ComputeRequest(BaseModel):
    x: float
    y: float

@app.get(SIG)
def root():
    return {"message": "Server is running"}

@app.post(SIG + "/compute")
def compute(req: ComputeRequest):
    result = req.x ** req.y 
    return {"result": result}

