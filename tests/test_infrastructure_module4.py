from fastapi.testclient import TestClient

from app.main import app
from app.database import get_database_url
from app.assistant.service import ASSISTANT_TOOLS
from app.assistant.rag import retrieve


client = TestClient(app)


def test_assistant_has_structured_approved_tools():
    names = {tool["function"]["name"] for tool in ASSISTANT_TOOLS}
    assert {"district_lookup", "environmental_statistics", "ml_anomalies", "state_summary", "trend_analysis"} <= names


def test_assistant_conversation_persistence():
    created = client.post(
        "/api/v1/assistant/conversations",
        json={"district": "Kamrup", "month": "2026-06", "user_id": "test-user"},
    )
    assert created.status_code == 200
    conversation_id = created.json()["conversation_id"]

    chat = client.post(
        "/api/v1/assistant/chat",
        json={
            "question": "What is the rainfall in Kamrup?",
            "district": "Kamrup",
            "month": "2026-06",
            "conversation_id": conversation_id,
            "user_id": "test-user",
        },
    )
    assert chat.status_code == 200
    history = client.get(
        f"/api/v1/assistant/conversations/{conversation_id}",
        params={"user_id": "test-user"},
    )
    assert history.status_code == 200
    assert len(history.json()["messages"]) == 2

    deleted = client.delete(
        f"/api/v1/assistant/conversations/{conversation_id}",
        params={"user_id": "test-user"},
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_hybrid_rag_returns_provenance():
    results = retrieve("NDVI methodology and Sentinel-2", limit=3)
    assert isinstance(results, list)
    assert all("source" in item and "section" in item for item in results)


def test_ml_runtime_and_monitoring_endpoints():
    runtime = client.get("/api/v1/ml/runtime")
    assert runtime.status_code == 200
    assert "numpy_fallback" in runtime.json()

    xgboost = client.get(
        "/api/v1/ml/xgboost/evaluation",
        params={"training_rows": 33, "minimum_rows": 500},
    )
    assert xgboost.status_code == 200
    assert xgboost.json()["allowed"] is False

    monitoring = client.get("/api/v1/ml/monitoring")
    assert monitoring.status_code == 200
    assert "active_version" in monitoring.json()


def test_database_url_is_configurable():
    assert isinstance(get_database_url(), str)
    assert get_database_url()
