from Person import Person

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