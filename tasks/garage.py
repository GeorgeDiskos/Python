class Car:
    def __init__(self, name, model):
        self.name = name
        self.model = model

    def info(self):
        return f"η μαρκα ειναι {self.name} και το μοντελο ειναι {self.model}"


garage = []

car1 = Car("Nissan", "Skyline")
car2 = Car("Toyota", "Venza")
car3 = Car("Honda", "Civic Type R")

garage.append(car1)
garage.insert(1,car2)
garage.insert(2,car3)

for car in garage :
    print(car.info())