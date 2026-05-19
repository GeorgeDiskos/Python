from abc import ABC, abstractmethod

class Person(ABC):
    def __init__(self,name,age):
        self.name = name
        self.age = age
    
    def getname(self):
        return self.name
    
    def getage(self):
        return self.age
    
    @abstractmethod
    def info(self):
        print(self.name,self.age)