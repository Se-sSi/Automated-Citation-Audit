import json 

with open("citation_resolved.json", "r", encoding="utf-8") as f:
    data = json.load(f)

with open("test.json", "r", encoding="utf-8") as f:
    test_data = json.load(f)

formatted = []
# How many references are correctly validated 
validated = 0

for item in data:
    # Check if the author and year is true or false 
    orginal_authors = item.get("authors", None)
    correct_authors = item.get("correctAuthors", None)  

    orginal_year =str(item.get("year", None))
    correct_year =str(item.get("correctYear", None))

    author_authenttication = False
    year_validation = False

    if orginal_authors == correct_authors and orginal_authors is not None:
        author_authenttication = True

    if orginal_year == correct_year:    
        year_validation = True
        
    # Add the copunt for correctli validated references 
    if author_authenttication and year_validation:
        validated += 1

    ref = {
        "id": item.get("id"),
        "metaData": {
            "name" : item.get("name",""),
            "authors" : item.get("authors",""),
            "correctAuthors" : author_authenttication,
            "year" : str(item.get("year","")),
            "correctYear" : year_validation,
            "source" : item.get("source", None),
        },
         "genMetaData": {
            "name" : item.get("name",""),
            "authors" : item.get("authors",""),
            "correctAuthors" : author_authenttication,
            "year" : str(item.get("year","")),
            "correctYear" : year_validation,
            "source" : item.get("source", None),
         }
    }
    formatted.append(ref)

test_data["references"] = formatted
test_data["amountRefValidated"] = validated
test_data["refValidated"] = True


with open("test.json", "w", encoding="utf-8") as f:
    json.dump(test_data, f, indent=4)


print("klar")