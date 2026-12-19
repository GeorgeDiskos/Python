import socket, json
import mysql.connector
import asyncio #κανει ασυγχρονες τις συναρτησεις με async μπροστα και βαζουμε await μπροστα απο τις εντολες που επικοινωνουν με την βαση

Host = "localhost"
Port = 7000

#db = mysql.connector.connect( 
#    host=Host,
#    port=Port,
#    user="root",
#    password="",
#    database="db1"
#)

db_config={#ασυγχρονος τροπος επικοινωνιας
    "host":"Host",
    "port":"Port",
    "user":"root",
    "password":"",
    "database":"db1"
}



async def ADD(cursor,parts,db):
    #εδω κανω την sql αν ειναι add η εντολη
    await cursor.execute("INSERT INTO cars (brand,model) VALUES (%s,%s)",(parts[1],parts[2]))
    #db.commit ειναι μονο για εισαγωγη, ενημερωση και διαγραφη οχι για select
    await db.commit(cursor,parts)
    #με lastwordid παιρνω την τελευταια εγγραφη που εβαλα στον πινακα cars γιατι ειναι ο κερσορας ακομα μεσα στον πινακα cars
    return f"car {parts[1]} {parts[2]} added with ID {cursor.lastrowid}"

async def UPDATE(cursor,parts,db):
    await cursor.execute("UPDATE cars SET (brand) VALUES (%s) WHERE id = %s",(parts[1],parts[3]))
    await db.commit()
    return f"brand name of first car changed to {parts[1]},rows affected:{cursor.rowcount}"#η rowcount δειχνει το ποσες γραμμες επιρεαστηκαν θα πρεπει να επιστρεφει 

async def SHOW(cursor,parts):
    await cursor.execute("SELECT * FROM cars WHERE id=%s",(parts[1],))
    #fetchone() -> για να μου επιστρεψει μονο μια γραμμη απο την βαση
    #fetchall() -> για να μου επιστρεψει ολα τα δεδομενα απο εναν πινακα η πολλες γραμμες   
    line = await cursor.fetchone()
    line.toString()
    return line if line else "no car found with id: "+ parts[1]

async def DELETE(cursor,parts):
    await cursor.execute("DELETE FROM cars WHERE id = %s",(parts[1]))
    await db.commit()
    return f"car with id: {parts[1]} deleted"



async def crud(command):#command ειναι τα δεδομενα που στελνει ο client απο κατω που τα κανω decode
    #crud -> create, read, update, delete on a db
    parts = command.split(",")#να γινει διαχωρισμος των δεδομενων που ηρθαν
    #parts μια λιστα και καθε ξεχωριστο δεδομενω θα μπαινει κομμα με το split απο τα δεδομενα command του client
    #οριζω εναν κερσορα για να μπορω να διαβασω να ενημερωσω και γενικα τα επεξεργαστω δεδομενα στην βαση
    async with connect(db_config) as db:
        async with await db.cursor() as cursor:
            if parts[0] =="ADD":
                return ADD(cursor,parts,db)
            elif parts[0] == "UPDATE":
                return UPDATE(cursor,parts,db)
            elif parts[0] == "CarShow":
                return SHOW(cursor,parts)
            elif parts[0] == "DELETE":
                return DELETE(cursor,parts)



#ορισμος υποδοχης για επικοινωνια με τους clients
server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
#επικοινωνια με την db
server.bind((Host, Port))
#ακουει τους clients
server.listen()

while True:
    #add
    conn, addr = server.accept()#δεχετε τον client οταν αυτος συνδεθει

    #αποκωδικοποιει οτι μας στελνει ο client εχει μεσα τα δεδομενα που στελνει ο client
    command = conn.recv(1024).decode()
    try:
        reply = crud(command)
    except Exception as e:
        reply = f"ERROR:{str(e)}"

    conn.sendall(reply.encode())
    conn.close()
