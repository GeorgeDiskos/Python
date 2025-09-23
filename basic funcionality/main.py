IS_HOT = True
is_cold = False
if is_cold or IS_HOT:
    print("It's cold outside.")
elif IS_HOT:
    print("It's hot outside.")

num = int(input("Enter a number: "))
while(num <= 5):
    print(num)
    num = num + 1

numbers = [5, 2, 5, 6, 2]

for n in numbers:
    print(n * "x")