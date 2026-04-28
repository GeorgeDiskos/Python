file = open("filep1.txt","w")

file.close()

file = open("filep1.txt","r")
content = file.read()
file.close()


students = {
    "george" : {"age" : 25 , "grades" : [7,9,7] , "email" : "george@mail.com"},
    "maria" : {"age" : 28 , "grades" : [5,7,2] , "email" : "maria@mail.com"},
    "antonis" : {"age" : 22 , "grades" : [6,8,4] , "email" : "antonis@mail.com"}
}

products={
    "acer_model1":{"cpu":"ryzen 5","storage":"128GB","ram":"16GB"},
    "hp_model1":{"cpu":"ryzen 7","storage":"256GB","ram":"8GB"},
    "lenovo_model1":{"cpu":"i3","storage":"1tb","ram":"128GB"}
}

with open("filep1.txt","w") as file:
    file.writelines(str(students))
    file.write("\n")
    file.writelines(str(products))


with open("filep1.txt","r") as file:
    content = file.readlines()

hello = content[0]

print(hello)
