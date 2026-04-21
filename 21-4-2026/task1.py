def set_Absences(dict1):
    for data in dict1.values():
        data["absences"] = int(input("Give the amount of absences: "))
        

    



students = {
    "george" : {"age" : 25 , "grades" : [7,9,7] , "email" : "george@mail.com"},
    "maria" : {"age" : 28 , "grades" : [5,7,2] , "email" : "maria@mail.com"},
    "antonis" : {"age" : 22 , "grades" : [6,8,4] , "email" : "antonis@mail.com"}
}


count = 0
sum = 0

set_Absences(students)
print(students["maria"])



