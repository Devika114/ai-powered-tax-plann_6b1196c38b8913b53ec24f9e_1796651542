import json, urllib.request

data = json.dumps({"salary": 1500000, "section_80c": 150000}).encode()
req = urllib.request.Request("http://127.0.0.1:5000/api/calculate", data=data,
                             headers={"Content-Type": "application/json"})
print(json.dumps(json.load(urllib.request.urlopen(req)), indent=2))