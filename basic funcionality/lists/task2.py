stock = [45, 12, 88, 5, 32, 10, 74, 2, 19, 25]

stock.append(50)
print(stock)

stock.append(15)
print(stock)

stock.insert(2,0)
print(stock)

stock.sort()
print(stock)

a = 0

for item in stock:
    a += item

print(f"the sum of the stock is {a}")

print(max(stock))
print(min(stock))

low_stock = []
for item in stock:
    if (item < 10):
        low_stock.append(item)

print(low_stock)