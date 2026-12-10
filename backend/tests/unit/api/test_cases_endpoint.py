"""``/api/v1/cases`` con las carpetas en memoria (F3).

Sin ``lifespan`` (sin PostgreSQL): el caso de uso se arma con ``FakeCases``.
Que la base no deje a una persona ver lo de otra lo revisa la prueba de
integración (``tests/integration/test_audios_repository.py``).
"""

from collections.abc import AsyncIterator

import httpx2
import pytest

from app.api.auth import get_current_user
from app.api.v1.cases import get_cases
from app.application.use_cases.cases import ManageCases
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.cases import Person
from app.main import create_app
from tests.unit.fake_audios import FakeCases
from tests.unit.fake_changes import FakeChanges

pytestmark = pytest.mark.anyio

BASE = "/api/v1/cases"
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)


@pytest.fixture
def store() -> FakeCases:
    return FakeCases(
        [Person(1, "Jefa"), Person(2, "Ana"), Person(3, "Pepe")], superusers=[JEFA.user_id]
    )


async def _client(store: FakeCases, user: AuthUser) -> AsyncIterator[httpx2.AsyncClient]:
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_cases] = lambda: ManageCases(store, FakeChanges())

    def current() -> AuthUser:
        store.viewer = user.user_id
        return user

    application.dependency_overrides[get_current_user] = current
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


@pytest.fixture
async def as_ana(store: FakeCases) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(store, ANA):
        yield http


@pytest.fixture
async def as_pepe(store: FakeCases) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(store, PEPE):
        yield http


@pytest.fixture
async def as_jefa(store: FakeCases) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(store, JEFA):
        yield http


async def test_crear_y_listar_en_camel_case(as_ana: httpx2.AsyncClient) -> None:
    created = await as_ana.post(BASE, json={"name": " Robo ", "notes": "Notas"})
    listed = await as_ana.get(BASE)

    assert created.status_code == 201
    assert created.headers["cache-control"] == "no-store"
    body = created.json()
    assert (body["name"], body["status"], body["mine"], body["audioCount"]) == (
        "Robo",
        "open",
        True,
        0,
    )
    assert body["sharedWith"] == []
    assert [c["id"] for c in listed.json()["items"]] == [body["id"]]


async def test_nombre_vacio_es_422(as_ana: httpx2.AsyncClient) -> None:
    response = await as_ana.post(BASE, json={"name": "  "})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_case"


async def test_compartir_cambiar_y_borrar(
    as_ana: httpx2.AsyncClient, as_pepe: httpx2.AsyncClient, as_jefa: httpx2.AsyncClient
) -> None:
    case = (await as_ana.post(BASE, json={"name": "Caso"})).json()
    url = f"{BASE}/{case['id']}"

    hidden = await as_pepe.get(url)
    people = (await as_ana.get(f"{BASE}/people")).json()
    shared = await as_ana.put(f"{url}/shares", json={"userIds": [3]})
    seen = await as_pepe.get(url)
    pepe_mine = (await as_pepe.get(BASE, params={"mine": "true"})).json()
    pepe_edit = await as_pepe.patch(url, json={"name": "Mía"})
    boss = await as_jefa.get(url)
    boss_delete = await as_jefa.delete(url)
    closed = await as_ana.patch(url, json={"name": "Caso", "notes": "", "status": "closed"})
    unknown = await as_ana.put(f"{url}/shares", json={"userIds": [99]})
    deleted = await as_ana.delete(url)

    assert hidden.status_code == 404
    assert [p["displayName"] for p in people["items"]] == ["Jefa", "Pepe"]
    assert shared.json()["sharedWith"] == [{"id": 3, "displayName": "Pepe"}]
    assert (seen.status_code, seen.json()["mine"]) == (200, False)
    assert pepe_mine["items"] == []
    assert pepe_edit.status_code == 403
    assert boss.status_code == 200
    assert boss_delete.status_code == 403
    assert closed.json()["status"] == "closed"
    assert unknown.status_code == 422
    assert deleted.status_code == 204
    assert (await as_ana.get(url)).status_code == 404
