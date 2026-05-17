import json
def laptopsjson():
    laptops = {
        "dell": {
            "cpu": "i5 42fr", 
            "ram": "16gb", 
            "hard drive": "255gb"
        },
        "apple_macbook": {
            "cpu": "M3", 
            "ram": "8gb", 
            "hard drive": "512gb"
        },
        "hp_pavilion": {
            "cpu": "Ryzen 5 5600H", 
            "ram": "16gb", 
            "hard drive": "512gb"
        },
        "lenovo_thinkpad": {
            "cpu": "i7 1260P", 
            "ram": "32gb", 
            "hard drive": "1tb"
        },
        "asus_rog": {
            "cpu": "Ryzen 9 7940HS", 
            "ram": "32gb", 
            "hard drive": "2tb"
        }
    }

    with open("laptops.json","w") as file:
        json.dump(laptops,file)