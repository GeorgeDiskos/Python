garden = [
    ["Ντομάτα", "Πιπεριά", "Αγγούρι"],  
    ["Φράουλα", "Σμέουρο"],              
    ["Μαϊντανός", "Άνηθος", "Βασιλικός"]
]

garden[1].append("Καρπούζι")

print(garden[2][2])

for row in garden:
    for plant in row:
        print(f"There is {plant} in the garden")