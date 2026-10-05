import os

def save_file(file):
    if file.content_type != "application/pdf":
        raise Exception("ERROR: file is not a pdf")
    existing_files = os.listdir("pdfs")
    if file.filename in existing_files:
        raise Exception("ERROR: file already exists")
    data =  file.file.read()
    with open(f"pdfs/{file.filename}", "wb") as f:
        f.write(data)
    return file.filename
        