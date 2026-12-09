"""``ChangeHub``: repartir los avisos a cada pantalla según lo que puede ver."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from app.application.use_cases.changes import ChangeHub, Notice, NoticeKind
from app.domain.access import AuthUser, Role
from app.domain.changes import Change, ChangeKind
from tests.unit.fake_changes import FakeFeed

pytestmark = pytest.mark.anyio

ANA = AuthUser(5, "ana", "Ana", Role.USER)
PEPE = AuthUser(6, "pepe", "Pepe", Role.USER)
BENJI = AuthUser(1, "benji", "Benji", Role.SUPERUSER)
OF_ANA = Change(ChangeKind.AUDIO, 40, ANA.user_id, stage="queued")
OF_PEPE = Change(ChangeKind.CASE, 3, PEPE.user_id)
# Largo para que no estorbe; las pruebas del ping usan uno corto.
QUIET = 30.0
WAIT = 2.0


async def next_notice(stream: AsyncIterator[Notice]) -> Notice:
    return await asyncio.wait_for(anext(stream), WAIT)


async def running(hub: ChangeHub) -> asyncio.Task[None]:
    task = asyncio.create_task(hub.run())
    await asyncio.sleep(0)
    return task


async def test_primero_ready_y_luego_solo_lo_que_puede_ver() -> None:
    feed = FakeFeed()
    hub = ChangeHub(feed)
    task = await running(hub)
    ana = hub.watch(ANA, None, QUIET)

    ready = await next_notice(ana)
    feed.add(OF_PEPE)
    feed.add(OF_ANA)
    change = await next_notice(ana)

    assert ready == Notice(NoticeKind.READY, "0-0")
    # El de Pepe no le llega a Ana: el siguiente ya es el suyo.
    assert change == Notice(NoticeKind.CHANGE, "2-0", OF_ANA)
    await ana.aclose()
    assert hub.watchers == 0
    task.cancel()


async def test_el_superusuario_recibe_los_de_todos() -> None:
    feed = FakeFeed()
    hub = ChangeHub(feed)
    task = await running(hub)
    benji = hub.watch(BENJI, None, QUIET)
    await next_notice(benji)

    feed.add(OF_PEPE)
    feed.add(OF_ANA)

    assert (await next_notice(benji)).change == OF_PEPE
    assert (await next_notice(benji)).change == OF_ANA
    await benji.aclose()
    task.cancel()


async def test_al_reconectar_recibe_lo_que_se_perdio_y_sigue_desde_ahi() -> None:
    feed = FakeFeed()
    seen = feed.add(OF_ANA)
    feed.add(OF_PEPE)
    feed.add(Change(ChangeKind.DICTIONARY, 9, ANA.user_id))
    hub = ChangeHub(feed)
    ana = hub.watch(ANA, seen, QUIET)

    missed = await next_notice(ana)
    ready = await next_notice(ana)

    assert missed == Notice(NoticeKind.CHANGE, "3-0", Change(ChangeKind.DICTIONARY, 9, 5))
    assert ready == Notice(NoticeKind.READY, "3-0")
    await ana.aclose()


async def test_si_ya_no_se_sabe_que_se_perdio_pide_resync() -> None:
    feed = FakeFeed(trimmed_before="5-0")
    feed.add(OF_ANA)
    hub = ChangeHub(feed)

    gap = hub.watch(ANA, "2-0", QUIET)
    bad = hub.watch(ANA, "no-es-un-id", QUIET)

    assert await next_notice(gap) == Notice(NoticeKind.RESYNC, "1-0")
    assert (await next_notice(gap)).kind is NoticeKind.READY
    assert (await next_notice(bad)).kind is NoticeKind.RESYNC
    await gap.aclose()
    await bad.aclose()


async def test_sin_cambios_manda_ping() -> None:
    hub = ChangeHub(FakeFeed())
    ana = hub.watch(ANA, None, 0.01)

    await next_notice(ana)

    assert await next_notice(ana) == Notice(NoticeKind.PING)
    await ana.aclose()


async def test_no_repite_lo_que_ya_le_llego_al_ponerse_al_dia() -> None:
    feed = FakeFeed()
    seen = feed.add(OF_ANA)
    hub = ChangeHub(feed)
    ana = hub.watch(ANA, seen, QUIET)
    await next_notice(ana)  # ready «1-0»

    # Llega por la fila un aviso viejo (ya visto) y luego uno nuevo.
    hub.dispatch(seen, OF_ANA)
    newest = feed.add(Change(ChangeKind.CASE, 2, ANA.user_id))
    hub.dispatch(newest, feed.entries[-1][1])

    assert (await next_notice(ana)).event_id == newest
    await ana.aclose()


async def test_una_pantalla_atorada_recibe_resync() -> None:
    feed = FakeFeed()
    hub = ChangeHub(feed, queue_size=2)
    ana = hub.watch(ANA, None, QUIET)
    await next_notice(ana)

    for _ in range(5):
        event_id = feed.add(OF_ANA)
        hub.dispatch(event_id, OF_ANA)

    assert await next_notice(ana) == Notice(NoticeKind.RESYNC, "2-0")
    await ana.aclose()


async def test_cerrar_termina_todos_los_flujos() -> None:
    hub = ChangeHub(FakeFeed())
    ana = hub.watch(ANA, None, QUIET)
    await next_notice(ana)

    hub.close()

    with pytest.raises(StopAsyncIteration):
        await next_notice(ana)
    # Cerrado, una pantalla nueva no recibe nada.
    assert [notice async for notice in hub.watch(ANA, None, QUIET)] == []


async def test_si_la_escucha_falla_vuelve_a_escuchar() -> None:
    feed = FakeFeed()
    feed.fail_listen = 1
    waits: list[float] = []

    async def no_wait(seconds: float) -> None:
        waits.append(seconds)

    hub = ChangeHub(feed, sleep=no_wait)
    ana = hub.watch(ANA, None, QUIET)
    await next_notice(ana)
    task = await running(hub)

    feed.add(OF_ANA)

    assert (await next_notice(ana)).change == OF_ANA
    assert waits == [5.0]
    await ana.aclose()
    task.cancel()
