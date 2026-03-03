a = int(input("give an input: "))
b = int(input("give an input: "))

a = a**b

if a > 0:
    print("its possitive")
    if a > 100:
        print("the number is greater than 100")
        if a < 200:
            print("the number is greater than 100 but smaller than 200")
        elif a > 200:
             print("the number is greater than 200")
    else:
        print("a is smaller than 100")
else:
    print("negative or zero")