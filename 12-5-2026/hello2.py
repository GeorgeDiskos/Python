class Person:
    def __init__(self,name,age):
        self.name = name
        self.age = age
    
    def getname(self):
        return self.name
    
    def getage(self):
        return self.age
    
    def info(self):
        print(self.name,self.age)

class Student(Person):
    def __init__(self,name,age,grade,course,AM):
        super().__init__(name,age)
        self.grade = grade
        self.course = course
        self.AM = AM

    def getgrade(self):
        return self.grade
    
    def getcourse(self):
        return self.course
    
    def getAM(self):
        return self.AM
    

    def setAM(self,AM):
        if AM.lenght() == 10:
            self.AM = AM
    
    def infoStudent(self):
        print(self.getname(),self.getage(),self.grade,self.course,self.AM)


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