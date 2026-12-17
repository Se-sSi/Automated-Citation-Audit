# Instructions for newcomers
 
## Installing dependencies
 
Install the required packages listed in `requirements.txt` by running:
 
```bash
pip install -r requirements.txt
```
 
**Important:** if you install any new packages, update `requirements.txt` by running:
 
```bash
pip freeze > requirements.txt
```
 
## Starting the server
 
Start the development server by running:

```bash
uvicorn main:app --reload
```

Alternatively, run `start.bat`, which starts all three branches.
 
Once the server has started, the terminal shows the address it is running on. The default is http://127.0.0.1:8000.
 
## Helpful tips about FastAPI
 
The server is built on FastAPI, so use the [official documentation](https://fastapi.tiangolo.com/) to learn more. FastAPI already has built-in functionality for many tasks, such as sending and receiving files.
 
### Type hints and validation
 
FastAPI uses Python type hints to validate incoming data. In this example, `x` and `y` are declared as floats, and FastAPI checks that the request body matches:
 
```python
from fastapi import FastAPI
from pydantic import BaseModel
 
app = FastAPI()
 
class ComputeRequest(BaseModel):
    x: float
    y: float
 
@app.post("/compute")
def compute(req: ComputeRequest):
    result = req.x ** req.y
    return {"result": result}
```
 
### HTTP method decorators
 
These are the HTTP method decorators used in FastAPI:
 
```python
@app.get("/items")          # Read data
@app.post("/items")         # Create new data
@app.put("/items/{id}")     # Replace/update existing data (whole object)
@app.patch("/items/{id}")   # Partially update existing data
@app.delete("/items/{id}")  # Remove data
```