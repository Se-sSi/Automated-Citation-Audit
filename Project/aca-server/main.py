from fastapi import FastAPI, UploadFile
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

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
async def upload_file(file: UploadFile):
    print(file)
    return {"message": "Server is running"}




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

