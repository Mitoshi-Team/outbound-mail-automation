"""Интеграционная регрессия ревью PR #29 (реворк, P2): два параллельных POST
первичной печати не должны перетирать дату формирования ярлыка.

Сценарий ревьюера: оба POST успевали прочитать label_formed_at = NULL до COMMIT
(снимок READ COMMITTED) — второй setattr перезаписывал дату в БД, первый ярлык
показывал своё время, а БД и перепечатка — второе. Фикс: атомарный
UPDATE ... COALESCE ... RETURNING — второй запрос ждёт блокировку строки и
получает зафиксированное значение первого.

SQLite (unit-набор) не воспроизводит гонку двух соединений — тест на PostgreSQL
(RT-010).
"""

import asyncio
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import get_session
from app.main import app
from app.models import Container
from app.routers import documents as documents_router

pytestmark = pytest.mark.integration


@pytest.fixture()
async def http_client(pg_session_factory):
    """HTTP-клиент поверх приложения: каждый POST — своя сессия (как в проде)."""

    async def override_session():
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        yield AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    finally:
        app.dependency_overrides.clear()


class _ScriptedDatetime(datetime):
    """datetime.now() в роутере документов возвращает различные значения
    (10:00:01, 10:00:02, …) — гонка воспроизводится даже в одну секунду."""

    calls = 0

    @classmethod
    def now(cls) -> datetime:
        _ScriptedDatetime.calls += 1
        return datetime(2026, 11, 29, 10, 0, _ScriptedDatetime.calls)


async def _seed_container(factory) -> int:
    """Ёмкость без вложений: label_formed_at = NULL до первой печати."""
    async with factory() as session:
        container = Container(
            container_kind="ящик",
            content_kind="С рег. отправлениями",
            tara_model="П-II-01",
            status="open",
        )
        session.add(container)
        await session.commit()
        assert container.label_formed_at is None
        return container.id


async def _formation_date(factory, container_id: int) -> datetime:
    async with factory() as session:
        container = await session.get(Container, container_id)
        return container.label_formed_at


@pytest.mark.asyncio
async def test_parallel_first_prints_share_formation_date(
    pg_session_factory, http_client, monkeypatch
) -> None:
    """RS-012/RS-018: гонка первой печати — оба ярлыка и перепечатка показывают
    одно значение, сохранённое в БД.

    Детерминированное воспроизведение (сценарий ревьюера): барьер отпирается,
    только когда ОБА POST прочитали label_formed_at = NULL, — после этого оба
    пишут, и без атомарного COALESCE второй setattr перетирает дату первым
    значением. Скриптированный datetime.now() даёт разные значения (10:00:01,
    10:00:02), чтобы различие ловилось в любую секунду.
    """
    monkeypatch.setattr(documents_router, "datetime", _ScriptedDatetime)
    _ScriptedDatetime.calls = 0
    container_id = await _seed_container(pg_session_factory)

    # Явная синхронизация вместо sleep (ревью PR #29): барьер с таймаутом —
    # оба POST гарантированно прочитали NULL до того, как кому-то разрешена запись
    loaded_barrier = asyncio.Barrier(2)

    async def _wait_both_loaded(container_id: int) -> None:
        await asyncio.wait_for(loaded_barrier.wait(), timeout=5)

    monkeypatch.setattr(documents_router, "_after_container_loaded", _wait_both_loaded)

    responses = await asyncio.gather(
        http_client.post(f"/api/documents/containers/{container_id}/label"),
        http_client.post(f"/api/documents/containers/{container_id}/label"),
    )
    assert all(response.status_code == 200 for response in responses)

    db_date = await _formation_date(pg_session_factory, container_id)
    assert db_date is not None
    expected = db_date.strftime("%d.%m.%Yг. %H:%M:%S")

    # Оба ярлыка (оба POST) — ровно время, сохранённое в БД
    for index, response in enumerate(responses):
        assert expected in response.text, (
            f"POST #{index + 1} показывает не сохранённую дату формирования"
        )

    # Последующий GET (перепечатка) — то же значение из БД
    reprint = await http_client.get(f"/api/documents/containers/{container_id}/label")
    assert expected in reprint.text
