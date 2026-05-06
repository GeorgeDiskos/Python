grades = [10, 18, 5, 12, 20, 7, 14, 10, 19, 4, 15, 11, 20, 8]

grades.append(13)
grades.append(9)
print(grades)

grades.sort()
print(grades)
grades.reverse()
print(grades)

print(f"greater{grades[0]}")
print(f"smaller{grades[len(grades)-1]}")

print(sum(grades)/len(grades))

