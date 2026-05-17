import json
def usersjson():
    users = {
        "usernames": ["george","nick","maria"],
        "passwords": [111,222,333]
    }

    with open("users.json","w") as file:
        json.dump(users,file)