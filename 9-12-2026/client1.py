import socket

print("1--> ADD , 2-->UPDATE , 3-->CarShow , 4-->DELETE")

command = input("Enter command:")

client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(("localhost",7000))


match command:
    case "1":
        brand = input("Enter brand: ")
        model = input("Enter model: ")
        client.send(f"ADD,{brand},{model}".encode())#αυτα εινβαι τα parts[1] parts[2] κτλ που εγραφα στον server
        #γινετε και σε 2 βηματα πρωτα να κανω το string και μετα να τα στειλω
        string = f"ADD,{brand},{model}"
        client.sendall(string.encode())
        print(client.recv(1024).decode())#κανω print αυτα τα return που κανω απο τον server μεσα στα elif
    case "2":
        brand = input("Enter brand: ")
        model = input("Enter model: ")
        id = input("Enter id: ")
        client.send(f"UPDATE,{brand},{model},{id}".encode())
        print(client.recv(1024).decode())
    case "3":
        id = input("Enter id: ")
        client.sendall(f"SHOW,{id}".encode())
        print(client.recv(1024).decode())#επιδη ειναι μια γραμμη κανω print αμεσως

