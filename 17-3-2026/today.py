
list = []

for i in range(3):
    row = []
    for j in range(4):
        val = int(input("give a value: "))
        row.append(val)
    list.append(row)

for i in range(3):
    for j in range(4):
       print(list[i][j],end = "")
    print(" ",end = "\n")


  

