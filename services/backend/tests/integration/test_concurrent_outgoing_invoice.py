"""Интеграционная регрессия issue #32 (RS-012): два одновременных POST
первичной печати одинаковой ф.23а создают одну сохранённую версию.

SQLite не воспроизводит гонку независимых транзакций, поэтому проверка выполняется
на PostgreSQL (RT-010). Барьер гарантирует, что оба запроса увидели отсутствие
снимка до INSERT; уникальный snapshot_hash и обработка IntegrityError возвращают
обоим операторам один и тот же документ вместо дубля или HTTP 500.
"""

import asyncio

from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.db import get_session
from app.main import app
from app.models import OutgoingInvoice
from app.routers import documents as documents_router

pytestmark = pytest.mark.integration


@pytest.fixture()
async def http_client(pg_session_factory):
    """HTTP-клиент поверх приложения: каждый POST получает свою сессию."""

    async def override_session():
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        yield AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    finally:
        app.dependency_overrides.clear()


class _ScriptedDatetime(datetime):
    """Даёт параллельным запросам разное время, чтобы проверить единую дату."""

    calls = 0

    @classmethod
    def now(cls) -> datetime:
        _ScriptedDatetime.calls += 1
        return datetime(2026, 11, 30, 14, 0, _ScriptedDatetime.calls)


@pytest.mark.asyncio
async def test_parallel_identical_invoice_prints_return_one_saved_version(
    pg_session_factory, http_client, monkeypatch
) -> None:
    monkeypatch.setattr(documents_router, "datetime", _ScriptedDatetime)
    _ScriptedDatetime.calls = 0

    checked_barrier = asyncio.Barrier(2)

    async def _wait_both_checked(snapshot_hash: str) -> None:
        await asyncio.wait_for(checked_barrier.wait(), timeout=5)

    monkeypatch.setattr(
        documents_router,
        "_after_invoice_snapshot_checked",
        _wait_both_checked,
    )

    responses = await asyncio.gather(
        http_client.post("/api/documents/outgoing-invoice"),
        http_client.post("/api/documents/outgoing-invoice"),
    )

    assert all(response.status_code == 200 for response in responses)
    assert responses[0].text == responses[1].text

    async with pg_session_factory() as session:
        invoices = (await session.execute(select(OutgoingInvoice))).scalars().all()

    assert len(invoices) == 1
    invoice = invoices[0]
    assert invoice.number is not None
    assert invoice.number in responses[0].text
    # Печатная форма имеет точность до минуты; секунды остаются в БД, но не в HTML.
    assert invoice.formed_at.strftime("%d.%m.%Y %H:%M") in responses[0].text

    listed = await http_client.get(
        "/api/documents", params={"q": invoice.number}
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["invoice_id"] == invoice.id
