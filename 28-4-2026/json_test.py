import json

products={
    "acer_model1":{"cpu":"ryzen 5","storage":"128GB","ram":"16GB"},
    "hp_model1":{"cpu":"ryzen 7","storage":"256GB","ram":"8GB"},
    "lenovo_model1":{"cpu":"i3","storage":"1tb","ram":"128GB"}
}

with open("filej1.json","w") as file:
    json.dump(products,file)

with open("filej1.json","r") as file:
    content = json.load(file)

print(content["acer_model1"]["cpu"])

users = {
    "maria": "user",
    "george": "user",
    "dimitris": "owner"
}

with open("file2.json","w") as file:
    json.dump(users,file)