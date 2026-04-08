black_list = ["george", "manolis" , "maria", "nikoleta"]


def entry(name, black_list):
    if name in black_list:
        print(f"Aceess Denied to {name}!!!!!!!!")
    else:
        print(f"Welocome {name}")



person = (input("Give Name for Check: "))

entry(person, black_list)