from flask import Flask, render_template, jsonify, redirect, request, session
import sqlite3

app = Flask(__name__)
app.secret_key = "123456"  # ΠΟΛΥ ΣΗΜΑΝΤΙΚΟ: Χωρίς secret_key τα sessions δεν δουλεύουν στο Flask!

db = "database.db"

def get_connection():
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    # Δημιουργούμε έναν βασικό πίνακα users για να μην βαράει error το select
    conn.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, password TEXT)")
    conn.commit()
    conn.close()

# Τρέχουμε την αρχικοποίηση της βάσης
init_db()

# ΔΙΟΡΘΩΣΗ 1: Η συνάρτηση επιστρέφει καθαρά True ή False
def is_logged_in():
    return "username" in session

#------------- END POINTS ----------------------
@app.route("/")
def home():
    if is_logged_in():
        return redirect("/dashboard")
    else:
        return "<h1>Αρχική</h1><a href='/login'>Είσοδος</a>"

@app.route("/login", methods=["GET", "POST"])
def login():
    # Αν είναι ήδη συνδεδεμένος, δεν τον αφήνουμε να ξαναμπεί στο login
    if is_logged_in():
        return redirect("/dashboard")

    # ΔΙΟΡΘΩΣΗ 2: Χρησιμοποιούμε request (χωρίς 's')
    if request.method == "POST":
        username = request.form.get("username")
        passwd = request.form.get("password")

        conn = get_connection()
        # Ψάχνουμε αν υπάρχει ο χρήστης στη βάση με αυτό το username και password
        user = conn.execute("SELECT * FROM users WHERE username = ? AND password = ?", (username, passwd)).fetchone()
        conn.close()

        if user:
            # Αν υπάρχει, αποθηκεύουμε το session
            session["username"] = username
            return redirect("/dashboard")
        else:
            return "Λάθος username ή password! <a href='/login'>Ξαναδοκίμασε</a>"

    return render_template("login.html")

@app.route("/dashboard")
def dashboard():
    # Προστασία σελίδας: Αν δεν είναι συνδεδεμένος, τον διώχνουμε στο login
    if not is_logged_in():
        return redirect("/login")
        
    username = session.get("username")
    return f"<h1>Καλωσόρισες στο Dashboard, {username}!</h1><a href='/logout'>Έξοδος</a>"

@app.route("/logout")
def logout():
    session.clear() # Καθαρίζει το session
    return redirect("/login")

if __name__ == "__main__":
    app.run(debug=True)