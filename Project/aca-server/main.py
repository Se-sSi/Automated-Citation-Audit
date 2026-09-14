from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware

# Setup
app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Define the shape of incoming request data
class ComputeRequest(BaseModel):
    x: float
    y: float

@app.get("/api/")
def root():
    return {"message": "Server is running"}

@app.post("/compute")
def compute(req: ComputeRequest):
    result = req.x ** req.y 
    return {"result": result}