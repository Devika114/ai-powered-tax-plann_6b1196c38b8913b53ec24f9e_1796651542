import io
import logging
import os
import sqlite3

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_file

from ai_advisor import chat as ai_chat
from ai_advisor import generate_insights
from recommendations import get_recommendations
from report import generate_pdf
from tax_engine import compare_regimes

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret")
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024  # 1 MB request limit

DB_PATH = "tax_app.db"


# ---------------------------------------------------------------------------
# Database (users table is used from Milestone 3)
# ---------------------------------------------------------------------------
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


init_db()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def ok(data, status=200):
    return jsonify({"success": True, "data": data}), status


def fail(message, status=400):
    return jsonify({"success": False, "error": message}), status


def get_payload():
    """Read the JSON body. Returns a dict or raises ValueError."""
    payload = request.get_json(silent=True)
    if payload is None:
        raise ValueError("Request body must be valid JSON "
                         "(send header Content-Type: application/json).")
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object.")
    return payload


def tax_inputs(payload):
    """Accept either a flat dict or {"inputs": {...}}."""
    inner = payload.get("inputs")
    return inner if isinstance(inner, dict) else payload


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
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


@app.route("/api/calculate", methods=["POST"])
def api_calculate():
    """Old vs New regime comparison."""
    try:
        result = compare_regimes(tax_inputs(get_payload()))
        return ok(result)
    except ValueError as exc:
        return fail(str(exc))


@app.route("/api/recommendations", methods=["POST"])
def api_recommendations():
    """Unused deduction limits and estimated savings."""
    try:
        return ok(get_recommendations(tax_inputs(get_payload())))
    except ValueError as exc:
        return fail(str(exc))


@app.route("/api/ai-insights", methods=["POST"])
def api_ai_insights():
    """Personalised AI insights based on the user's calculation."""
    try:
        inputs = tax_inputs(get_payload())
        comparison = compare_regimes(inputs)
        recs = get_recommendations(inputs)
        result = generate_insights(comparison, recs)
        result["comparison_summary"] = comparison["message"]
        return ok(result)
    except ValueError as exc:
        return fail(str(exc))


@app.route("/api/chat", methods=["POST"])
def api_chat():
    """Chatbot. Body: {"message": "...", "inputs": {...}, "history": [...]}"""
    try:
        payload = get_payload()
        inputs = payload.get("inputs")
        comparison = recs = None
        if isinstance(inputs, dict) and inputs:
            comparison = compare_regimes(inputs)
            recs = get_recommendations(inputs)
        result = ai_chat(payload.get("message"), comparison, recs,
                         payload.get("history"))
        return ok(result)
    except ValueError as exc:
        return fail(str(exc))


@app.route("/api/report", methods=["POST"])
def api_report():
    """Download the PDF summary. Body: tax inputs (+ optional "name")."""
    try:
        payload = get_payload()
        inputs = tax_inputs(payload)
        name = str(payload.get("name") or "Taxpayer")[:60]
        comparison = compare_regimes(inputs)
        recs = get_recommendations(inputs)
        pdf_bytes = generate_pdf(comparison, recs, name)
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=True,
            download_name="tax_summary_FY2025-26.pdf",
        )
    except ValueError as exc:
        return fail(str(exc))


# ---------------------------------------------------------------------------
# Error handlers (always return JSON for /api/ paths)
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_):
    if request.path.startswith("/api/"):
        return fail("Endpoint not found.", 404)
    return "Page not found", 404


@app.errorhandler(405)
def method_not_allowed(_):
    return fail("Method not allowed for this endpoint.", 405)


@app.errorhandler(413)
def too_large(_):
    return fail("Request is too large.", 413)


@app.errorhandler(500)
def server_error(exc):
    log.exception("Server error: %s", exc)
    return fail("Internal server error.", 500)


if __name__ == "__main__":
    app.run(debug=True)