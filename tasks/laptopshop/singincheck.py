import json
import users

with open("users.json","r")as file:
    users_list = json.load(file)


def checkinput(given_username,given_password):
    for i in range (len(users_list["usernames"])):
        if  given_username in users_list["usernames"][i] and given_password in users_list["passwords"][i]:
            return True
        
    return False      

        

