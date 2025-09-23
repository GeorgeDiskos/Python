is_hot = True
is_cold = False
if is_cold or is_hot:
    print("It's cold outside.")
elif is_hot:
    print("It's hot outside.")

num = input("Enter a number: ")
while(int(num) <= 5):
    print(num)
    int(num) + 1 