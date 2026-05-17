import json
import users
import laptops
import singincheck

users.usersjson()
laptops.laptopsjson()

with open("laptops.json","r") as file:
    laptops_list = json.load(file)



with open("users.json","r")as file:
    users_list = json.load(file)

username = input("Give username: ")
password = input("Give password: ")

singincheck.checkinput(username,password)

if True:
    