import json
from abc import ABC, abstractmethod

class Product(ABC):
   
    total_products = 0
    category_counts = {"Laptop": 0, "Printer": 0}

    def __init__(self, name: str, price: float, category: str):
        self.__name = name
        self.__price = price
        self.__category = category
        
      
        Product.total_products += 1
        if category in Product.category_counts:
            Product.category_counts[category] += 1
        else:
            Product.category_counts[category] = 1

  
    
    def name(self):
        return self.__name

   
    def name(self, value):
        self.__name = value

   
    def price(self):
        return self.__price

   
    def price(self, value):
        if value >= 0:
            self.__price = value
        else:
            raise ValueError("Η τιμή δεν μπορεί να είναι αρνητική.")

   
    def category(self):
        return self.__category

   
    def category(self, value):
        self.__category = value

  
    
    def info(self):
        pass

    
    def save(self):
        pass


class Laptop(Product):
    def __init__(self, name: str, price: float, cpu: str, ram: int, storage: str, keyboard_backlit: bool, gpu: str):
       
        super().__init__(name, price, "Laptop")
        self.__cpu = cpu
        self.__ram = ram
        self.__storage = storage
        self.__keyboard_backlit = keyboard_backlit
        self.__gpu = gpu

  
   
    def cpu(self): return self.__cpu
   
    def cpu(self, value): self.__cpu = value

   
    def ram(self): return self.__ram
   
    def ram(self, value): self.__ram = value

   
    def storage(self): return self.__storage
  
    def storage(self, value): self.__storage = value

  
    def keyboard_backlit(self): return self.__keyboard_backlit
   
    def keyboard_backlit(self, value): self.__keyboard_backlit = value

 
    def gpu(self): return self.__gpu
   
    def gpu(self, value): self.__gpu = value

   
    def info(self):
        print(f"--- Laptop Info ---")
        print(f"Όνομα: {self.name} | Τιμή: {self.price}€ | Κατηγορία: {self.category}")
        print(f"CPU: {self.cpu} | RAM: {self.ram}GB | Storage: {self.storage}")
        print(f"Backlit Keyboard: {'Ναι' if self.keyboard_backlit else 'Όχι'} | GPU: {self.gpu}")
        print("-" * 20)

    
    def save(self):
        filename = f"{self.name.replace(' ', '_').lower()}.json"
        data = {
            "name": self.name,
            "price": self.price,
            "category": self.category,
            "cpu": self.cpu,
            "ram": self.ram,
            "storage": self.storage,
            "keyboard_backlit": self.keyboard_backlit,
            "gpu": self.gpu
        }
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        print(f"Το προϊόν αποθηκεύτηκε επιτυχώς στο αρχείο: {filename}")


class Printer(Product):
    def __init__(self, name: str, price: float, type_p: str, color: bool, speed: str):
      
        super().__init__(name, price, "Printer")
        self.__type = type_p
        self.__color = color
        self.__speed = speed

    
   
    def type_p(self): return self.__type
    
    def type_p(self, value): self.__type = value

   
    def color(self): return self.__color
   
    def color(self, value): self.__color = value

   
    def speed(self): return self.__speed
  
    def speed(self, value): self.__speed = value

  
    def info(self):
        print(f"--- Printer Info ---")
        print(f"Όνομα: {self.name} | Τιμή: {self.price}€ | Κατηγορία: {self.category}")
        print(f"Τύπος: {self.type_p} | Έγχρωμος: {'Ναι' if self.color else 'Όχι'} | Ταχύτητα: {self.speed}")
        print("-" * 20)

  
    def save(self):
        filename = f"{self.name.replace(' ', '_').lower()}.json"
        data = {
            "name": self.name,
            "price": self.price,
            "category": self.category,
            "type": self.type_p,
            "color": self.color,
            "speed": self.speed
        }
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        print(f"Το προϊόν αποθηκεύτηκε επιτυχώς στο αρχείο: {filename}")



if __name__ == "__main__":
    
  
    laptop1 = Laptop("Asus ROG", 1200.0, "Intel i7", 16, "512GB SSD", True, "RTX 4060")
    laptop2 = Laptop("HP Pavilion", 850.0, "Ryzen 5", 8, "256GB SSD", False, "Integrated")

   
    printer1 = Printer("HP LaserJet", 150.0, "Laser", False, "20 ppm")
    printer2 = Printer("Epson EcoTank", 250.0, "Inkjet", True, "15 ppm")

    print("\n--- ΚΛΗΣΗ ΜΕΘΟΔΩΝ INFO ---")
    laptop1.info()
    laptop2.info()
    printer1.info()
    printer2.info()

    print("\n--- ΑΠΟΘΗΚΕΥΣΗ ΣΕ JSON ---")
    laptop1.save()
    printer1.save()

    print("\n--- ΣΤΑΤΙΣΤΙΚΑ ΚΑΤΑΜΕΤΡΗΣΗΣ ---")
    print(f"Συνολικό πλήθος προϊόντων: {Product.total_products}")
    print(f"Πλήθος ανά κατηγορία:")
    for category, count in Product.category_counts.items():
        print(f" - {category}: {count}")