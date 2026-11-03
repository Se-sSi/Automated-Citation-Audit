import json 


with open("citation.json", "r", encoding="utf-8") as f:
    data = json.load(f)

with open("test.json", "r", encoding="utf-8") as f:
    test_data = json.load(f)

# Save the data in a new json file with the correct format for the reference list
formatted = test_data["references"]
existing_ids = {ref["id"] for ref in formatted}

for item in data:
    # Get name, authors and year from the original reference list

    if item.get("id") in existing_ids:
        for ref in formatted:
            if ref["id"] == item.get("id"):
                 ref["genMetaData"] = {
                    "name" : item.get("name",""),
                    "authors" : item.get("authors",""),
                    "correctAuthors" : None,
                    "year" : str(item.get("year","")),
                    "correctYear" : None,
                    "source" : (""),
                    }
                 break

    else:        
        ref = {
            "id": item.get("id"),
            "metaData": {
                "name" : (""),
                "authors" : (""),
                "correctAuthors" : None,
                "year" : (""),
                "correctYear" : None,
                "source" : (""),
            },
            "genMetaData": {
                "name" : item.get("name",""),
                "authors" : item.get("authors",""),
                "correctAuthors" : None,
                "year" : str(item.get("year","")),
                "correctYear" : None,
                "source" : (""),
            }
        }
        formatted.append(ref)

test_data["references"] = formatted

# Save the data 
with open("test.json", "w", encoding="utf-8") as f:
    json.dump(test_data, f, indent=4)

print("klar")