cart = [
    {"product": "Mouse", "price": 25.0, "quantity": 2},
    {"product": "Keyboard", "price": 45.0, "quantity": 1},
    {"product": "Monitor", "price": 150.0, "quantity": 2}
]

def add_to_cart(cart,name,price,qty):
    for item in cart:
        if item["name"] == name:
            item["qty"] += qty
        else:
            item = {
                "name" : name,
                "price" : price,
                "quantity" : qty
            }

            cart.append(item)

def apply_coupon(cart,dicount_per):
    for item in cart:
        item["price"] = item["price"] - (item["price"] * (dicount_per / 100))

def calculate_grand_total(cart):
    for item in cart:
        grand_total += item["price"] * item["quantity"]

    return grand_total