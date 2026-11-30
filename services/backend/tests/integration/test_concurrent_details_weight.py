"""Интеграционная регрессия ревью PR #19 (п.1): параллельные правка тары и
вложение не должны терять брутто — единая блокировка строки (FOR UPDATE)
делает мутации ёмкости сериализуемыми.

SQLite (unit-набор) не рендерит FOR UPDATE — воспроизведение возможно только
на PostgreSQL (RT-010). Сценарий ревьюера: исходно 7 кг вложений; правка тары
на 2 кг и вложение 2 кг по разным снимкам давали записанное 9 при фактических
11 > лимита 10.
"""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db import get_session
from app.main import app
from app.models import Container, ContainerItem, Shipment

pytestmark = pytest.mark.integration


@pytest.fixture()
async def http_client(pg_session_factory):
    """HTTP-клиент поверх приложения: каждая мутация — своя сессия (как в проде),
    чтобы гонка шла между соединениями, а не внутри одного."""

    async def override_session():
        async with pg_session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        yield AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    finally:
        app.dependency_overrides.clear()


async def _seed_container(factory: async_sessionmaker) -> int:
    """Ёмкость с 7 кг вложений, лимит 10 кг (сценарий ревьюера)."""
    async with factory() as session:
        container = Container(
            category="заказная",
            container_kind="ящик",
            content_kind="С рег. отправлениями",
            tara_model="П-II-01",
            tara_weight_g=0,
            weight_g=7_000,
            max_weight_g=10_000,
            status="open",
        )
        session.add(container)
        session.add_all(
            [
                Shipment(
                    origin_flag="Возврат",
                    barcode=f"IN26111600000{number}",
                    mail_kind="Письмо",
                    category="Заказное",
                    weight_g=1_000,
                )
                for number in (1, 2)
            ]
        )
        await session.flush()
        session.add(
            ContainerItem(container_id=container.id, shipment_barcode="IN261116000001", weight_g=7_000)
        )
        await session.commit()
        return container.id


async def _final_state(factory: async_sessionmaker, container_id: int) -> tuple[int, int, int]:
    async with factory() as session:
        container = await session.get(Container, container_id)
        items_weight = sum(
            (
                await session.execute(
                    select(ContainerItem.weight_g).where(
                        ContainerItem.container_id == container_id
                    )
                )
            ).scalars().all()
        )
        return container.weight_g, container.tara_weight_g, items_weight


@pytest.mark.asyncio
async def test_parallel_tara_edit_and_add_keep_gross_weight_consistent(
    pg_session_factory, http_client
) -> None:
    """BR-003/BR-015: детерминированная гонка — транзакция A держит строку
    ёмкости с незакоммиченной правкой тары; вложение B обязано дождаться её
    фиксации (FOR UPDATE) и считать брутто по актуальному весу, а не по снимку
    до A. Без блокировки B читал 7 кг, писал 9, а фактически 11 > лимита."""
    container_id = await _seed_container(pg_session_factory)

    async with pg_session_factory() as session_a:
        # A — «правка тары»: строка заблокирована, изменение не закоммичено
        container_a = (
            await session_a.execute(
                select(Container).where(Container.id == container_id).with_for_update()
            )
        ).scalar_one()
        container_a.tara_weight_g = 2_000
        container_a.weight_g = 9_000
        await session_a.flush()

        # B — параллельное вложение: блокируется на строке, пока A не commit
        add_task = asyncio.create_task(
            http_client.post(
                f"/api/containers/{container_id}/items",
                json={"shipment_barcode": "IN261116000002", "weight_g": 2_000},
            )
        )
        await asyncio.sleep(0.2)  # B успевает дойти до блокировки (или после — тоже корректно)
        await session_a.commit()  # A фиксируется — B разблокируется
        add_status = (await add_task).status_code

    gross, tara, items_weight = await _final_state(pg_session_factory, container_id)

    # Брутто сходится с составом: без блокировки записывалось 9 при фактических 11
    assert gross == tara + items_weight, (gross, tara, items_weight)
    # Лимит не нарушен: вложение поверх правленой тары (11 кг) отклонено 409
    assert add_status == 409
    assert gross <= 10_000
