import json

products={
    "acer_model1":{"cpu":"ryzen 5","storage":"128GB","ram":"16GB"},
    "hp_model1":{"cpu":"ryzen 7","storage":"256GB","ram":"8GB"},
    "lenovo_model1":{"cpu":"i3","storage":"1tb","ram":"128GB"}
}


try:
    with open("file1.json","w") as file:
        json.dump(products,file)
except Exception:
    print(Exception)

try:
    with open("file1.json","r") as file:
        data = json.load(file)
        print(data)
except Exception:
    print(Exception)


