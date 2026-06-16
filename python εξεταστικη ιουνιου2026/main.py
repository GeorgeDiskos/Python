import json
from abc import ABC, abstractmethod  

class Product(ABC):
    
    total_products = 0
    category_counts = {"Laptop": 0, "Printer": 0}

    def __init__(self, name, price, category):
        self.__name = name
        self.__price = price
        self.__category = category
        
        Product.total_products += 1
        if category in Product.category_counts:
            Product.category_counts[category] += 1
        else:
            Product.category_counts[category] = 1

   
    def getname(self):
        return self.__name

    def setname(self, value):
        self.__name = value

    def getprice(self):
        return self.__price

    def setprice(self, value):
        if value >= 0:
            self.__price = value
        else:
            raise ValueError("Give positive value!")

    def getcategory(self):
        return self.__category

    def setcategory(self, value):
        self.__category = value

    def info(self):
        pass

    def save(self):
        pass


class Laptop(Product):
    def __init__(self, name, price, cpu, ram, storage, keyboard_backlit, gpu):
        super().__init__(name, price, "Laptop")
        self.__cpu = cpu
        self.__ram = ram
        self.__storage = storage
        self.__keyboard_backlit = keyboard_backlit
        self.__gpu = gpu

    def getcpu(self):
        return self.__cpu
    def setcpu(self, value):
        self.__cpu = value

    def getram(self):
        return self.__ram
    
    def setram(self, value):
        self.__ram = value

    def getstorage(self):
        return self.__storage
    
    def setstorage(self, value):
        self.__storage = value

    def getkeyboard_backlit(self):
        return self.__keyboard_backlit
    
    def setkeyboard_backlit(self, value):
        self.__keyboard_backlit = value

    def getgpu(self):
        return self.__gpu
    
    def setgpu(self, value):
        self.__gpu = value

    def info(self):
     
        print(f"--- Laptop Info ---")
        print(f"Name: {self.getname()} | Price: {self.getprice()}€ | Category: {self.getcategory()}")
        print(f"CPU: {self.getcpu()} | RAM: {self.getram()}GB | Storage: {self.getstorage()}")

        if self.getkeyboard_backlit():
            print(f"Backlit Keyboard: Yes | GPU: {self.getgpu()}")
        else:
            print(f"Backlit Keyboard: No | GPU: {self.getgpu()}")
        print("-" * 20)

    def save(self):
       
        filename = f"{self.getname().replace(' ', '_').lower()}.json"
        data = {
            "name": self.getname(),
            "price": self.getprice(),
            "category": self.getcategory(),
            "cpu": self.getcpu(),
            "ram": self.getram(),
            "storage": self.getstorage(),
            "keyboard_backlit": self.getkeyboard_backlit(),
            "gpu": self.getgpu()
        }
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        print(f"Laptop saved to file: {filename}")


class Printer(Product):
    def __init__(self, name, price, type_p, color, speed):
        super().__init__(name, price, "Printer")
        self.__type = type_p
        self.__color = color
        self.__speed = speed
    
    def gettype_p(self):
        return self.__type
    
    def settype_p(self, value):
        self.__type = value

    def getcolor(self):
        return self.__color
    
    def setcolor(self, value):
        self.__color = value

    def getspeed(self):
        return self.__speed
    
    def setspeed(self, value):
        self.__speed = value

    def info(self):
      
        print(f"--- Printer Info ---")
        print(f"Name: {self.getname()} | Price: {self.getprice()}€ | Category: {self.getcategory()}")
        
        is_color = "Yes" if self.getcolor() else "No"
        print(f"Type: {self.gettype_p()} | Color: {is_color} | Speed: {self.getspeed()}")
        print("-" * 20)

    def save(self):
       
        filename = f"{self.getname().replace(' ', '_').lower()}.json"
        data = {
            "name": self.getname(),
            "price": self.getprice(),
            "category": self.getcategory(),
            "type": self.gettype_p(),
            "color": self.getcolor(),
            "speed": self.getspeed()
        }
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f)
        print(f"Printer saved to file: {filename}")

if __name__ == "__main__":
  
    laptop1 = Laptop("Asus ROG", 1200.0, "Intel i7", 16, "512GB SSD", True, "RTX 4060")
    laptop2 = Laptop("HP Pavilion", 850.0, "Ryzen 5", 8, "256GB SSD", False, "Integrated")

    printer1 = Printer("HP LaserJet", 150.0, "Laser", False, "20 ppm")
    printer2 = Printer("Epson EcoTank", 250.0, "Inkjet", True, "15 ppm")

    print("---------PRODUCTS INFO---------")
    laptop1.info()
    laptop2.info()
    printer1.info()
    printer2.info()

    print("---------SAVED TO FILES---------")
    laptop1.save()
    printer1.save()

    print("\n---------STATISTICS---------")
    print(f"Total amount of products: {Product.total_products}")
    print(f"Amount per category:")
    for category, count in Product.category_counts.items():
        print(f" - {category}: {count}") 










        