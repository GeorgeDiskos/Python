bank_customers = []


def input_customers(bank_list):
    customer = {
        "id": None,
        "name" : "",
        "balance": None
    }

    customer["id"] = int(input("Give the customers id: "))
    customer["name"] = input("Give the name of the customer: ")
    customer["balance"] = float(input("Give the balance: "))

    bank_list.append(customer)
    

    
def find_customer(bank_list, search_id):
    for customer in bank_list:
        if customer["id"] == search_id:
            return customer
    return None

        
def deposit(customer, amount):
    if customer != None:
        customer["balance"] += amount
        print(customer["balance"])
    else:
        print("No customer Found")


def get_rich_customers(bank_list):
    rich_customers = []
    for customer in bank_list:
        if customer["balance"] > 1000:
            rich_customers.append(customer)
            print(f"The customer who is rich is: {customer['name']} and their balance is: {customer['balance']}")

            

for i in range(5):
    print(f"\nRegistering Customer {i+1}:")
    input_customers(bank_customers)



deposit(find_customer(bank_customers, int(input("give the id of the customer: "))), float(input("Give amount")))

get_rich_customers(bank_customers)

