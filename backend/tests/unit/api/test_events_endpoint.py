"""``GET /api/v1/events``: el flujo de avisos en vivo (ADR-0007).

Sin ``lifespan`` (sin Redis): el repartidor lee un flujo en memoria
(``FakeFeed``). El cliente de pruebas junta la respuesta completa, así que
cada conexión dura unas décimas de segundo (``EventsTiming``) y los avisos
se agregan mientras está abierta.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Iterator

import httpx2
import pytest
from fastapi import FastAPI

from app.api.v1.events import EventsTiming, get_change_hub
from app.application.use_cases.changes import ChangeHub
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.changes import Change, ChangeKind
from app.main import create_app
from tests.unit.fake_access import PEPPER, AccessWorld, access_world
from tests.unit.fake_changes import FakeFeed

EVENTS = "/api/v1/events"
BENJI = AuthUser(1, "benji", "Benjamin", Role.SUPERUSER)
# Lo bastante para que los avisos lleguen mientras la conexión sigue abierta.
SHORT = EventsTiming(heartbeat_seconds=0.05, max_seconds=1.0)
POLL = 0.01


def parse(body: str) -> list[tuple[str, str | None, dict[str, object]]]:
    """Los eventos del cuerpo: (tipo, id, datos); los ping quedan como («ping», None, {})."""
    found: list[tuple[str, str | None, dict[str, object]]] = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        if block.startswith(":"):
            found.append(("ping", None, {}))
            continue
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        found.append((fields["event"], fields.get("id"), json.loads(fields["data"])))
    return found


def changes_of(events: list[tuple[str, str | None, dict[str, object]]]) -> list[dict[str, object]]:
    return [data for kind, _, data in events if kind == "change"]


@pytest.fixture
def feed() -> FakeFeed:
    return FakeFeed()


@pytest.fixture
def hub(feed: FakeFeed) -> Iterator[ChangeHub]:
    yield ChangeHub(feed)


def _wire(application: FastAPI, hub: ChangeHub) -> FastAPI:
    application.state.events_timing = SHORT
    application.dependency_overrides[get_change_hub] = lambda: hub
    return application


@pytest.fixture
async def client(hub: ChangeHub) -> AsyncIterator[httpx2.AsyncClient]:
    application = _wire(create_app(Settings(auth_mode="dev")), hub)
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


async def _later(hub: ChangeHub, feed: FakeFeed, *changes: Change, watchers: int = 1) -> None:
    # Los avisos se agregan cuando las pantallas ya escuchan (si no, son
    # «de antes» y no les llegan, como debe ser).
    while hub.watchers < watchers:
        await asyncio.sleep(POLL)
    for change in changes:
        feed.add(change)


@pytest.mark.anyio
async def test_manda_ready_los_cambios_y_ping_sin_numeros(
    client: httpx2.AsyncClient, hub: ChangeHub, feed: FakeFeed
) -> None:
    listening = asyncio.create_task(hub.run())
    lookup = Change(ChangeKind.LOOKUP, 41, owner_id=0, automatic=True)

    response, _ = await asyncio.gather(client.get(EVENTS), _later(hub, feed, lookup))
    listening.cancel()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    assert response.headers["cache-control"] == "no-store"
    events = parse(response.text)
    assert events[0] == ("ready", "0-0", {})
    # El usuario de modo dev es el superusuario con id 0: el aviso es suyo.
    assert changes_of(events) == [
        {"type": "lookup", "id": 41, "mine": True, "automatic": True, "located": False}
    ]
    assert ("ping", None, {}) in events
    # Al terminar la conexión, el repartidor la suelta.
    assert hub.watchers == 0


@pytest.mark.anyio
async def test_al_reconectar_recibe_lo_que_se_perdio(
    client: httpx2.AsyncClient, feed: FakeFeed
) -> None:
    seen = feed.add(Change(ChangeKind.CASE, 1, owner_id=0))
    feed.add(Change(ChangeKind.AUTOMATIC, 7, owner_id=9))

    by_query = parse((await client.get(EVENTS, params={"after": seen})).text)
    by_header = parse((await client.get(EVENTS, headers={"Last-Event-ID": seen})).text)

    for events in (by_query, by_header):
        assert events[0] == (
            "change",
            "2-0",
            {"type": "automatic", "id": 7, "mine": False, "automatic": False, "located": False},
        )
        assert events[1] == ("ready", "2-0", {})


@pytest.mark.anyio
async def test_un_id_raro_no_pasa(client: httpx2.AsyncClient) -> None:
    assert (await client.get(EVENTS, params={"after": "abc"})).status_code == 422
    assert (await client.get(EVENTS, params={"after": "1-0" * 20})).status_code == 422


@pytest.mark.anyio
async def test_sin_avisos_armados_responde_503() -> None:
    application = create_app(Settings(auth_mode="dev"))
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        response = await http.get(EVENTS)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


def _keys_app(world: AccessWorld, hub: ChangeHub) -> FastAPI:
    application = create_app(Settings(auth_mode="keys", auth_key_pepper=PEPPER.decode()))
    # Sin lifespan: se ponen a mano los casos de uso en memoria.
    application.state.authenticator = world.auth
    application.state.access_admin = world.admin
    application.state.password_login = world.login
    application.state.audit_trail = world.trail
    return _wire(application, hub)


@pytest.mark.anyio
async def test_sin_llave_no_se_abre(hub: ChangeHub) -> None:
    application = _keys_app(access_world(), hub)
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        response = await http.get(EVENTS)

    assert response.status_code == 401
    assert hub.watchers == 0


@pytest.mark.anyio
async def test_cada_persona_recibe_solo_lo_suyo_y_el_superusuario_todo(
    hub: ChangeHub, feed: FakeFeed
) -> None:
    world = access_world()
    ana_id = world.store.add_user("ana")
    pepe_id = world.store.add_user("pepe")
    ana_key = (await world.admin.issue_key(BENJI, None, ana_id, "sistema", None)).key.full
    benji_key = (await world.admin.issue_key(BENJI, None, 1, "sistema", None)).key.full
    application = _keys_app(world, hub)
    listening = asyncio.create_task(hub.run())
    of_ana = Change(ChangeKind.LOOKUP, 10, ana_id)
    of_pepe = Change(ChangeKind.CASE, 20, pepe_id)

    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        ana, benji, _ = await asyncio.gather(
            http.get(EVENTS, headers={"Authorization": f"Bearer {ana_key}"}),
            http.get(EVENTS, headers={"Authorization": f"Bearer {benji_key}"}),
            _later(hub, feed, of_pepe, of_ana, watchers=2),
        )
    listening.cancel()

    assert (ana.status_code, benji.status_code) == (200, 200)
    assert changes_of(parse(ana.text)) == [
        {"type": "lookup", "id": 10, "mine": True, "automatic": False, "located": False}
    ]
    assert changes_of(parse(benji.text)) == [
        {"type": "case", "id": 20, "mine": False, "automatic": False, "located": False},
        {"type": "lookup", "id": 10, "mine": False, "automatic": False, "located": False},
    ]
