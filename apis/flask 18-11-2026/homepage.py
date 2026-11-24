from flask import Flask


app = Flask(__name__)

db = "database.db"

def get_connection():
    conn 