inventory = []

inventory.append(["Laptop", 10, 800])
inventory.append(["Mouse", 50, 25])
inventory.append(["Monitor", 20, 150])   

inventory[0][1] -= 2
inventory[2][1] += 10

inventory.append(["Keyboard", 30, 45]) 
x = 0

for item in inventory:
    name = item[0]
    quantity = item[1]
    price = item[2]
    
    value = quantity * price
    x += value
    print(f"Item name: {name}| item stock: {quantity}| item price: {price}")

    
print(f"the total value of the inventory is: {x}")