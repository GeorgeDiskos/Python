grades = [12, 19, 8, 15, 6, 20, 10, 4, 7, 15]

passed = []
failed = []
passed_count= 0
failed_count = 0
average = 0
sum = 0

for i in range(len(grades)):
    if(grades[i] >= 10):
        passed.append(grades[i])
        passed_count += 1
    else:
        failed.append(grades[i]) 
        failed_count += 1

print(f"from class {passed_count} passed and {failed_count} failed")

for x in grades:
    sum += x

average = sum / len(grades)

print(f"the average grade of the class is {average}")