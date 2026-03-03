selection = int(input("Give the selection: "))

a = int(input("Give a: "))
b = int(input("Give b: "))

match selection:
    case 1: c = a + b 
    case 2: c = a - b
    case 3: c = a * b
    case 4: 
        if b != 0:
            c = a / b
        else: 
            c = "b is 0"
    case _: print("not avaliable selection")

print(c)

'''string1 = "Welcome"
string2 = "Python"
print("str1:",string1,"str2:",string2)
print(string1,string2)
print(f"Str1: {string1}  str2: {string2} END")
string3 = f"Str1: {string1}  str2: {string2} END"
print(string3) '''
       