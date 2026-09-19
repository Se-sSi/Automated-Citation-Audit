# Instructions for newcomers
Don't forget to activate the venv and change the python interpreter to the venv interpreter. If you are using VS-Code changing the intepreter can be done my pressing ```CTRL + SHIFT + P``` -> "Python: Select interpreter" -> [Select the correct intepreter, look for a "venv"].

Every python module installed should be installed to the venv.

Keep in mind, the server is based on FastAPI, so use that [documentation](https://fastapi.tiangolo.com/). There already exists functionality within the FastAPI module, i.e. for sending and recieving files. (Tip: USE IT!!)

## Starting the server
In order to start the dev server run ```main:app --reload```.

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