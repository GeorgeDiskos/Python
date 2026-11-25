
from flask import Flask,render_template
import sqlite3




app = Flask(__name__)

db = "test_db.db"

def get_connection():
    connection = sqlite3.connect(db)
    connection.row_factory = sqlite3.Row
    return connection

def init_db():
    connection = get_connection()


@app.route("/")
def basic_message():
    return "basic Message"



if __name__ == "__main__":
    app.run(debug=True)