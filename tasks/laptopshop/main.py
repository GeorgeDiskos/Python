import json

with open("laptops.json","r") as file:
    laptops_list = json.load(file)

print(laptops_list)


