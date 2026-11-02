import json 


with open("citation.json", "r", encoding="utf-8") as f:
    data = json.load(f)

with open("test.json", "r", encoding="utf-8") as f:
    test_data = json.load(f)

# Save the data in a new json file with the correct format for the reference list
formatted = []

for item in data:
    # Get name, authors and year from the original reference list
    ref = {
        "id": item.get("id"),
        "metaData": {
            "name" : item.get("name",""),
            "authors" : item.get("authors",""),
            "correctAuthors" : None,
            "year" : str(item.get("year","")),
            "correctYear" : None,
            "source" : None,
        },
         "genMetaData": {
            "name" : item.get("name",""),
            "authors" : item.get("authors",""),
            "correctAuthors" : None,
            "year" : str(item.get("year","")),
            "correctYear" : None,
            "source" : None,
         }
    }
    formatted.append(ref)

test_data["references"] = formatted

# Save the data 
with open("test.json", "w", encoding="utf-8") as f:
    json.dump(test_data, f, indent=4)

print("klar")