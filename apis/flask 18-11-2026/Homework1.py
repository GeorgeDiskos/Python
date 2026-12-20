import sqlite3
from flask import Flask,jsonify,render_template

app = Flask(__name__)
app.secret_key = "qwert1234"

db1 = "dbfile.db"

def get_connection():
    conn = sqlite3.connect(db1)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    conn.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT ,message TEXT)")

    count  = conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()["cnt"]
    if count == 0:
        conn.execute(
            "INSERT INTO messages (message) VALUES (?)",("demo message",),
        )
    conn.commit()
    conn.close()

init_db()

@app.route("/")
def home():
    return "connected"


@app.route("/api/word")
def get_word():
    conn = get_connection()
    row = conn.execute("SELECT message FROM messages ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()

    if row is None:
        return jsonify({"message": "Δεν υπάρχει μήνυμα ακόμα"})
    return jsonify({"message": row["message"]})

@app.route("/api/form", methods=["POST"])
def post_word():
    

if __name__ == "__main__":
    app.run(debug=True)
