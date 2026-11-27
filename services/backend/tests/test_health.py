"""RT-005: прогон тестов каркаса. /health не требует БД (lifespan устойчив к её отсутствию)."""

from fastapi.testclient import TestClient

from app.db import schema_state
from app.main import app

client = TestClient(app)


def test_health_ok() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    # Схема сигнализирует о готовности (ревью PR #19): TestClient без lifespan —
    # «unknown»; при живом старте миграция переводит в ready/not_ready
    assert res.json() == {"status": "ok", "service": "backend", "schema": schema_state["state"]}


def test_health_alias_behind_proxy() -> None:
    """Issue #12: /api/health — тот же сигнал через прокси фронта (nginx /api)."""
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "backend", "schema": schema_state["state"]}


def test_schema_state_ready_after_successful_migration(tmp_path) -> None:
    """Ревью PR #19: успешная миграция → схема готова (сигнал в /health).
    Индекс инварианта проверен в test_db_migration; здесь — сигнал состояния."""
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.db import ensure_schema_columns

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 's.db'}")
    asyncio.run(ensure_schema_columns(engine))
    asyncio.run(engine.dispose())

    assert schema_state["state"] == "ready"


def test_openapi_available() -> None:
    """OpenAPI-схема обязательна (стек: FastAPI → TS-типы фронта)."""
    res = client.get("/openapi.json")
    assert res.status_code == 200
    schema = res.json()
    assert set(schema["paths"]) >= {
        "/health",
        "/api/health",
        "/api/shipments/{barcode}",
        "/api/containers",
    }
    assert "вымышленные" in schema["info"]["description"]  # BR-014
