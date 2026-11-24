"""RT-005: прогон тестов каркаса. /health не требует БД (lifespan устойчив к её отсутствию)."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "backend"}


def test_openapi_available() -> None:
    """OpenAPI-схема обязательна (стек: FastAPI → TS-типы фронта)."""
    res = client.get("/openapi.json")
    assert res.status_code == 200
    schema = res.json()
    assert set(schema["paths"]) >= {"/health", "/api/shipments/{barcode}", "/api/containers"}
    assert "вымышленные" in schema["info"]["description"]  # BR-014
