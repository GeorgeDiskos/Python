from flask import Flask, render_template, jsonify, requests, redirect, session

import sqlite3

#SESSIONS -> Χρησιμοποιούνται για απομνημόνευση πληροφοριών χρήστη διαδικτυακά όσο είναι Συνδεμένος (Logged)
#session["username"] = kostas -> Αποθηκεύει το username
#session.get("username") -> Διαβάζει το όνομα χρήστη αν υπάρχει από την session Αν δεν υπάρχει επιστρέφει None.
#session.pop("username") -> Διαγράφει το όνομα χρήστη από την session
#session.clear() -> Διαγράφει όλα τα στοιχεία από την session

app = Flask(__name__)

db = "database.db"

def get_connection():
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn

def init():
    conn = get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS logged_users (username TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()

def insert(username):
    conn = get_connection()
    conn.execute("INSERT INTO logged_users (username) VALUES (?)", (username,))
    conn.commit()
    conn.close()

def is_logged_in():
    username = session.get("username")
    if not username or username == None:
        return False,redirect("/login")
    else:
        return True,redirect("/dashboard")

#------------- END POINTS ----------------------
@app.route("/")
def home():
    if is_logged_in():
        return redirect("/dashboard")
    else:
        return "<h1>Αρχική</h1></a><a href='/login'>Είσοδος</a>"

@app.route("/login", methods=["GET","POST"])
def login():

    if is_logged_in():
        return redirect("/dashboard")

    if requests.method == "POST":
        username = requests.form.get("username")
        passwd = requests.form.get("password")

        database = get_connection()
        insert(username)

        user = database.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        # fetchone()->Χρησιμοποιείται σε queries που επιστρέφουν αποτελέσματα 1 γραμμής
        # fetchall()->Χρησιμοποιείται σε queries που επιστρέφουν αποτελέσματα >1 γραμμή

        if user:
            session["username"] = username
            #return redirect("/dashboard")
            return redirect("https://www.127.0.0.1.com/dashboard")
    return render_template("login.html")

@app.get("/dashboard")
def dashboard():
    return render_template("dashboard.html") 