products={
    "acer_model1":{"cpu":"ryzen 5","storage":"128GB","ram":"16GB"},
    "hp_model1":{"cpu":"ryzen 7","storage":"256GB","ram":"8GB"},
    "lenovo_model1":{"cpu":"i3","storage":"1tb","ram":"128GB"}
}

products["acer_model1"]["inches"]=13
products["hp_model1"]["inches"]=16.5
products["lenovo_model1"]["inches"]=15




for info,model in products.items():
    print(info,model)  



print(products["acer_model1"])

products["acer_model1"]["price"]=980
products["hp_model1"]["price"]=1500
products["lenovo_model1"]["price"]=874

for p in products.items():
    del products["inches"]