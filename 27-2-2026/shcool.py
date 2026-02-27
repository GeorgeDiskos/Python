class Student:
    def __init__(self, name, grade):
        self.name = name
        self.grade = grade

    def pass_check(self):
        if self.grade >= 5:
            return "pass"
        else:
            return "fail"

school_class = []


for i in range (3):
    school_class.append(Student(input("Give name:"), int(input("Give Grade:"))))

for student in school_class:
    print(student.pass_check())
