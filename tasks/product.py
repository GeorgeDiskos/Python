class Product:
    def __init__(self,name,price):
        self.name = name
        self.price = price

    def print_info(self):
        print(f"the name of the product is {self.name} and its price is {self.price}")


stock = []
for i in range (4):
    stock.append(Product(input("Give name for the product: "), float(input("Give the price of the product: "))))

sorted_Stock = sorted(stock, key=lambda p: p.price)
sorted_Stock.pop()
sorted_Stock.insert(0,Product("gift", 0))

for product in sorted_Stock:
    product.print_info()

    