#variables
pi = 3.14
x = 10
name = "george"
is_ready = True
print("Variables")
print(pi)

#input
print("Input")
width = int(input("Enter the width: "))

print(width)

#Add

print("add")
num1 = int(input("Give the first Number: "))
num2 = float(input("Give the second Number: "))

print(float(num1 + num2))

#if statements

print("if statements")

if(num1 == x):print("its true")

if(num2 == x):
    print("num 2 is equal to x")
else:
    print("num 2 is different to x")


#loops

#for loop
for i in range(2,7): #step is smaller by 1 by the second number here prints from 2 to 6
    print(i)

print("___________________________________")
#while loop
count = 5

while count > -10:
    print(count)
    count -= 1 #count is -10 in the end of while but prints until is -9 count > -10 not >= -10

print("--------------------------------------------------")

while count < 10:
    print(count)
    count += 1 #count is 10 but while prins until 9 count < 10 not <=

#for in lists

names = ["george", "maria", "dimitris", "helen"]

for onoma in names:
    print(onoma)

#append adds an element in the end of the list

grades = [5 ,4 ,6]
grades.append(10)

print(grades)

#insert adds and element in a specific place with an index

grades2 = [1, 1, 2]
grades2.insert(1,2)
print(grades2)

#extend adds all elements of another list in the end of the first list

list1 = [1, 2, 3]
list2 = [4, 5, 6]

list1.extend(list2)
print(list1)

#remove from lists

#remove(value)

list1.remove(1) #removes the firt of this value that will be found

#pop(index)

deleted_element = list1.pop(0)# remove the value from the list and stores it in the vriable

#del list[index]

del list2[0]#deletes the value of the selected index

#Sorting
#Sorting lists with simple variables
#list1.sort()
newlist = [5, 6, 1, 9, 3 ,3, 0, 201]

newlist.sort()
print("newlist: ", newlist)

#sorting lists with objects in a single value

class Student:
    def __init__(self,name,grade):
        self.name = name
        self.grade = grade
    
    def print_info(self):
        print(f"the name is {self.name} and their grade is {self.grade}")
        
    

first_class = []

s1 = Student("george",10)
s2 = Student("maria",5)
s3 = Student("eric",7)

first_class.append(s1)
first_class.insert(1,s2)
first_class.insert(2,s3)

sorted_li = sorted(first_class, key=lambda s: s.grade, reverse=True)

for student in sorted_li:
    student.print_info()