import pymupdf


def save_file(file):
    doc = pymupdf.open(file.file)
    texts = []
    for page in doc:
        texts.append(page.get_text())
    full_text = "\n\n".join(texts)
    with open(f"pdfs/{file.filename}.txt", "w", encoding="utf-8") as f:
        f.write(full_text)
    return file.filename
        