"""API tests. The AI service is mocked so no real Groq call is made."""
import pytest

import ai_advisor
from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    return app.test_client()


SAMPLE = {"salary": 15_00_000, "section_80c": 1_50_000}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"


def test_calculate_ok(client):
    r = client.post("/api/calculate", json=SAMPLE)
    body = r.get_json()
    assert r.status_code == 200 and body["success"] is True
    assert body["data"]["new_regime"]["total_tax"] == 97_500


def test_calculate_accepts_inputs_wrapper(client):
    r = client.post("/api/calculate", json={"inputs": SAMPLE})
    assert r.get_json()["data"]["new_regime"]["total_tax"] == 97_500


def test_calculate_negative_value_gives_400(client):
    r = client.post("/api/calculate", json={"salary": -5})
    assert r.status_code == 400
    assert r.get_json()["success"] is False


def test_calculate_without_json_gives_400(client):
    r = client.post("/api/calculate", data="hello")
    assert r.status_code == 400


def test_unknown_api_route_returns_json_404(client):
    r = client.get("/api/nope")
    assert r.status_code == 404
    assert r.get_json()["success"] is False


def test_wrong_method_gives_405(client):
    assert client.get("/api/calculate").status_code == 405


def test_recommendations(client):
    r = client.post("/api/recommendations", json=SAMPLE)
    assert r.status_code == 200
    assert "recommendations" in r.get_json()["data"]


def test_ai_insights_falls_back_when_ai_down(client, monkeypatch):
    def boom(_messages):
        raise ai_advisor.AIUnavailable("test: no key")
    monkeypatch.setattr(ai_advisor, "_call_groq", boom)
    r = client.post("/api/ai-insights", json=SAMPLE)
    data = r.get_json()["data"]
    assert r.status_code == 200
    assert data["source"] == "fallback" and data["insights"]


def test_ai_insights_uses_ai_when_available(client, monkeypatch):
    monkeypatch.setattr(ai_advisor, "_call_groq", lambda m: "AI says hello")
    data = client.post("/api/ai-insights", json=SAMPLE).get_json()["data"]
    assert data["source"] == "ai" and data["insights"] == "AI says hello"


def test_chat_empty_message_gives_400(client):
    r = client.post("/api/chat", json={"message": "   "})
    assert r.status_code == 400


def test_chat_too_long_gives_400(client):
    r = client.post("/api/chat", json={"message": "x" * 5000})
    assert r.status_code == 400


def test_chat_with_context(client, monkeypatch):
    seen = {}
    def fake(messages):
        seen["system"] = messages[0]["content"]
        return "Choose the new regime."
    monkeypatch.setattr(ai_advisor, "_call_groq", fake)
    r = client.post("/api/chat", json={"message": "Which regime?",
                                       "inputs": SAMPLE})
    assert r.get_json()["data"]["reply"] == "Choose the new regime."
    assert "97,500" in seen["system"]          # user's numbers reach the prompt


def test_report_returns_pdf(client):
    r = client.post("/api/report", json={**SAMPLE, "name": "Karthik"})
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data.startswith(b"%PDF")
    assert len(r.data) > 1500


def test_report_invalid_input_gives_400(client):
    assert client.post("/api/report", json={"salary": -1}).status_code == 400

def test_chat_non_text_message_gives_400(client):
    r = client.post("/api/chat", json={"message": 123})
    assert r.status_code == 400


def test_chat_bad_history_is_ignored(client):
    r = client.post("/api/chat", json={"message": "hi", "history": {"a": 1}})
    assert r.status_code == 200