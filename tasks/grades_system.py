class Student:
    def __init__(self,name,grade):
        self.name = name
        self.grade = grade


    def status(self):
        if self.grade >= 5:
            return "pass"
        else: 
            return "fail"
        
school_class = []


        