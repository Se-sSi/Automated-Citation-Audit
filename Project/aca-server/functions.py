def save_file(file):
    data =  file.file.read()
    with open(f"pdfs/{file.filename}", "wb") as f:
        f.write(data)
    return file.filename
        