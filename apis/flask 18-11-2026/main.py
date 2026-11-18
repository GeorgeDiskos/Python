from flask import Flask,jsonify
from flask import render_template

import requests

app = Flask(__name__)

@app.route("/")
def home():
    return "hello world"

@app.route("/about")
def about():
    return render_template("about.html")

@app.get("/info")
def info():
    dict1 ={"name":"python","age":25}
    return jsonify(dict1)

@app.get("/info")
def info():
    dict1 = {"name": "Python","age": 31}
    return jsonify(dict1)#Επιστρέφει σαν απάντηση ένα αρχείο JSON

@app.get("/login")
def login():
    return """
    <form action="/login" method="post">
      <input name="username" placeholder="Όνομα"><br>
      <input name="password" type="password" placeholder="Κωδικός"><br>
      <button>Είσοδος</button>
    </form>
    """

@app.post("/login")
def submit():
    username = requests.form["username"]
    password = requests.form["password"]
    if username == "admin" and password == "1234":
        return "<h1>Είστε συνδεδεμένος</h1>",201
    else:
        return "<h1>Λάθος όνομα ή κωδικός</h1>",401


if __name__  == "__main__":
    #app.run()
    app.run(debug=True)