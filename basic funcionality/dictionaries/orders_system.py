cart = [
    {"product": "Mouse", "price": 25.0, "qty": 2},
    {"product": "Keyboard", "price": 45.0, "qty": 1},
    {"product": "Monitor", "price": 150.0, "qty": 2}
]

def add_to_cart(cart,name,price,qty):
    for item in cart:
        if item["product"] == name:
            item["qty"] += qty
            return
       
    item = {
        "product" : name,
        "price" : price,
        "qty" : qty
    }
    cart.append(item)

def delete_from_cart(cart,name):
    for item in cart:
        if item["product"] == name:
            cart.remove(item)
            print(f"Product {name} removed from cart.")
            return
    print(f"Product {name} not found in cart.")

def apply_coupon(cart,discount_per):

    for item in cart:
        item["price"] = item["price"] - (item["price"] * discount_per)

def display_cart(cart):
    if not cart:
        print("Cart is empty")
    else:
        print("---------------------------------")
        for item in cart:
            print(f"Name: {item['product']}")
            print(f"Price: {item['price']} €")
            print(f"Quantity: {item['qty']}")
            print("---------------------------------")

def calculate_grand_total(cart):
    grand_total = 0

    for item in cart:
        grand_total += item["price"] * item["qty"]

    return grand_total

flag = True
choice = 0
print("1 - Add Product to cart")
print("2 - Delete Product")
print("3 - Add Coupon")
print("4 - Total Price")
print("5 - Display Cart")
print("6 - Exit")

while flag :

    choice = int(input("give choice from 1 to 6: "))

    if choice == 1:
        print("Add Product-->")
        product_name = input("Give name for the product: ")
        product_price = float(input("Give price for the product: "))
        product_qty = int(input("Give product quantity: "))
        add_to_cart(cart,product_name,product_price,product_qty)

    elif choice == 2:
        deleted_item = input("Give the name of the product you want to delete: ")
        delete_from_cart(cart,deleted_item)

    elif choice == 3:
        coupon_code = input("Give discount code: ")

        while True:
            if coupon_code == "Coupon 20":
                discount = 0.2
                apply_coupon(cart, discount)
                break
            elif coupon_code == "Coupon 50":
                discount = 0.5
                apply_coupon(cart, discount)
                break
            elif coupon_code == "Coupon 65":
                discount = 0.65
                apply_coupon(cart, discount)
                break
            elif coupon_code == "Coupon 80":
                discount = 0.8
                apply_coupon(cart, discount)
                break
            else:
                coupon_code = input("Wrong Code try again: ")
    
    elif choice == 4:
        total = calculate_grand_total(cart)
        if total != 0:
            print(f"The total is: {total}") 
        else:
            print("Your Cart is empty")

    elif choice == 5:
       display_cart(cart)
    
    elif choice == 6:
        print("Exiting the program")  
        break

    else:
        print("Wrong code try again")