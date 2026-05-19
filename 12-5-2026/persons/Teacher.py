from Person import Person

class Teacher(Person):
    def __init__(self,name,age,paycheck):
        super().__init__(name,age)
        self.paycheck = paycheck

    def getpay(self):
        return self.paycheck
    
    def setpay(self,paycheck):
        if paycheck >= 0:
            self.paycheck = paycheck

    def setteacherage(self,age):
        if age > 18:
            self.age = age

    def infoteacher(self):
        print(self.getname(),self.getage(),self.getpay) 