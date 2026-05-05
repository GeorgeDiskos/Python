import csv
'''
????? CSV File
Id,name,age,grade
1,Antonis,25,8
4,Giorgos,23,9
'''
with open("file.csv","r") as file:
    data = csv.reader(file)

for row in data:
    print(row)
#['Id','name','age','grade']
#['1','Antonis','25','8']
#['4','Giorgos','23','9']

with open("file.csv","r") as file:
    data = csv.DictReader(file)

for row in data:
    print(row["Id"],row["name"],row["age"],row["grade"])

# Id name age grade
# 1 Antonis 25 8
# 4 Giorgos 23 9

with open("file.csv","w",newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["Id","name","age","grade"])
    writer.writerow(["1","Antonis","25","8"])
    writer.writerow(["4","Giorgos","23","9"])

data = [
    {"Id":1,"name":"Antonis","age":25,"grade":8},
    {"Id":4,"name":"Giorgos","age":23,"grade":9}
]

with open("file.csv","w",newline="",encoding="utf8") as file:
    writer = csv.DictWriter(file,fieldnames=["Id","name","age","grade"])
    writer.writeheader()
    writer.writerows(data)