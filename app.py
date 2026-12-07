import os
import sqlite3
from flask import Flask, jsonify
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret")

DB_PATH = "tax_app.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.commit()
    conn.close()


@app.route("/")
def home():
    return "Tax Saving Assistant is running!"


@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "Tax Saving Assistant API",
        "ai_configured": bool(os.getenv("GROQ_API_KEY")),
    })


if __name__ == "__main__":
    init_db()
    app.run(debug=True)