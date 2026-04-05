shoping_list = []
stop = ""

while stop != "n":
    product = input("Give a product: ")
    
    if product == "delete":
        if len(shoping_list) > 0:
            shoping_list.pop()
            print("Last item removed.")
        else:
            print("The shopping list is already empty.")
    else:
        shoping_list.append(product)
    
    stop = input("Add more products? y-n: ")

shoping_list.sort()

print(f"\nThe amount of products are {len(shoping_list)}")

for i in range(len(shoping_list)):
    print(f"Product no.{i+1} is {shoping_list[i]}")