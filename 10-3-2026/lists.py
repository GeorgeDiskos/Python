list = [1,2,3]

list.append(55)

list.insert(0,33)

print(list)

list.pop()# removes the last without specific number    
list.pop(0)

print(list)

numbers = [42, 7, 91, 12, 55, 3, 18, 64, 29, 37]
print(f"the start list: {numbers}")

max_value = max(numbers)
print(f"max is: {max_value}")

numbers.sort()
print(f"sorted the same list: {numbers}")

newlist = sorted(numbers, reverse=True)
print(f"sorted new list: {newlist}")

numbers.insert(1,33)
print(numbers)