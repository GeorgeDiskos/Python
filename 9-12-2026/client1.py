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
    case "4":
        pass
    case _:
        print("Invalid command")

client.close()










from mysql.connector.aio import connect
import asyncio

Host = "localhost" #IP:127.0.0.1
Port = 7000

DB_Config={
    "host":Host,
    "port":Port,
    "user":"root",
    "password":"",
    "database":"db1"
}

async def add(cursor,parts,db):
    await cursor.execute("INSERT INTO cars (brand,model) VALUES (%s,%s)", (parts[1], parts[2]))
    await db.commit()  # Χρησιμοποιειται μονο σε INSERT, UPDATE, DELETE
    return f"Car {parts[1]} {parts[2]} added successfully with ID {cursor.lastrowid}"  # lastrowid->επιστρεφει το id της τελευταιας εγγραφης

async def update(cursor,parts,db):
    await cursor.execute("UPDATE cars SET (brand,model) VALUES (%s,%s) WHERE id=%s", (parts[1], parts[2], parts[3]))
    await db.commit()
    return f"Car {parts[1]} {parts[2]} updated successfully with ID {parts[3]},Rows affected:{cursor.rowcount}"  # rowcount->Επιστρεφει αριθμο γραμμων που επηρεαστηκαν

async def carshow(cursor,parts):
    await cursor.execute("SELECT * FROM cars WHERE id=%s", (parts[1],))
    line = await cursor.fetchone()# fetchone()->Χρησιμοποιειται αν τα επιστρεφομενα δεδομενα = 1 γραμμή # fetchall()->Χρησιμοποιειται αν τα επιστρεφομενα δεδομενα > 1 γραμμή
    line.toString()
    return line if line else "No car found with ID: " + parts[1]

async def crud(command):
    #CRUD -> Create , Read , Update , Delete
    parts = command.split(",")
    async with connect(DB_Config) as db:
        async with await db.cursor() as cursor:
            if parts[0] == "ADD":
                return await add(cursor,parts,db)
            elif parts[0] == "UPDATE":
                return await update(cursor,parts,db)
            elif parts[0] == "CarShow":
                return await carshow(cursor,parts)
            elif parts[0] == "DELETE":
                pass #Homework for you guys
            else:
                return "Invalid command"

async def handle_client(reader,writer):
    try:
        data = await 
reader.read
(1024)
        try:
            reply = await crud(data.decode())
        except Exception as e:
            reply = f'{e}'
        writer.write(reply.encode())
        await writer.drain() #Περιμένει να φυγουν τα δεδομενα
    except ConnectionError as e:
        print(f'ConnectionError: {e}')
    finally:
        writer.close()

async def main():
    server = await asyncio.start_server(handle_client, Host, Port)
    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    
asyncio.run
(main()) 
