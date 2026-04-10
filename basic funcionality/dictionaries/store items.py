def show_expensive_items(store_items):
    for item in store_items:
        if item["price"] > 50:
            print(f"the expensive item is: {item['name']}")

store_items = []


for x in range(3):
    store_items.append({"name": input("Give product name"), "price": float(input("give price"))})

show_expensive_items(store_items)