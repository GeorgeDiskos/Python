from fastapi import FastAPI
from pydantic import BaseModel

#δημιουργω το app
app = FastAPI()

#οριζω τι περιμενω απο την html
class Product(BaseModel):
    name: str
    price: float
    in_stock:bool = True

#endpoint για να διαβασουμε τα δεδομενα
@app.get("api/products")
def get_products():
    #εδω κανονικα μπαινει το sql query αλλα πρς το παρον βαζω να επιστρεφει κατι αλλο πχ ενα json

    return[
        {"id":1, "name":"laptop", "price":100.5},
        {"id":2, "name":"phone", "price":200.4}
    ]

#εδω κανω post ειναι το post endpoint
@app.post("/api/products")
def create_products(product:Product):
    return{
        "name":product.name,
        "price":product.price,
        "in_stock":product.in_stock
    }