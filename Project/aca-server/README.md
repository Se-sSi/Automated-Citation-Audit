# Instructions for newcomers

Make sure to install the required modules found in "requirement.txt" by running ```pip install -r requirements.txt```.

It is very important that if you install any other modules, make sure to update the requirements.txt by running ```pip freeze > requirements.txt```.

Keep in mind, the server is based on FastAPI, so use that [documentation](https://fastapi.tiangolo.com/). There already exists functionality within the FastAPI module, i.e. for sending and recieving files.

## Starting the server
In order to start the dev server run ```uvicorn main:app --reload```.

After the server has started, it will show the port used. The default address is "http://127.0.0.1:8000".

## Some helpful tips about fastapi
This is the official website: https://fastapi.tiangolo.com/. Here you can find more about the module.

Here is an example. This is how you can use typehints in python with fastapi to check for parameters. You determine the x and y type and it checks for those types in the parameters. 
```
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

These are the HTTP method decorators used in fastapi

```
@app.get("/items")        # Read data
@app.post("/items")       # Create new data
@app.put("/items/{id}")   # Replace/update existing data (whole object)
@app.patch("/items/{id}") # Partially update existing data
@app.delete("/items/{id}")# Remove data
```