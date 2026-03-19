print("Insert names for the first list")
list1 = [input("Give 1rst name: "),input("Give the 2nd name: ")]

print("\nInsert names for the second list")
list2 = [input("Give 1rst name: "),input("Give the 2nd name: ")]

set1 = set(list1)
set2 = set(list2)

set3 = set1.union(set2)

print("the union of 2 sets: ")
print(set3)