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

for i in range (4):
    school_class.append(Student(input("Give the name of the student: "), float(input("Give the gradw of the student: "))))

searching_name = input("Give the student to change their grade: ")

for student in school_class:
    if searching_name == student.name:
        student.grade = float(input("Change the grade: "))


sum = 0
count = 0
for student in school_class:
    sum += student.grade
    count += 1

average_class_grade = sum / count

for student in school_class:
    print(student.status())