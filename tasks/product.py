class Product:
    def __init__(self,name,price):
        self.name = name
        self.price = price

    def print_info(self):
        print(f"the name of the product is {self.name} and their price is {self.price}")


stock = []
for i in range (4):
    stock.append(Product(input("Give name for the product"), float(input("Give the price of the product:"))))

