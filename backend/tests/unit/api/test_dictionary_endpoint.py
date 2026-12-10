"""``/api/v1/dictionary`` con el diccionario en memoria (F4).

Sin ``lifespan`` (sin PostgreSQL): el caso de uso se arma con
``FakeDictionary``. Que la base no deje escribir lo del equipo a una persona
normal lo revisa ``tests/integration/test_dictionary_repository.py``.
"""

from collections.abc import AsyncIterator

import httpx2
import pytest

from app.api.auth import get_current_user
from app.api.v1.dictionary import get_dictionary
from app.application.use_cases.dictionary import ManageDictionary
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.dictionary import TOPIC_COLORS
from app.main import create_app
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_dictionary import FakeDictionary

pytestmark = pytest.mark.anyio

BASE = "/api/v1/dictionary"
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
ANA = AuthUser(2, "ana", "Ana", Role.USER)


class World:
    def __init__(self) -> None:
        self.store = FakeDictionary({1: "Jefa", 2: "Ana"}, superusers=[JEFA.user_id])
        self.manage = ManageDictionary(self.store, FakeChanges())
        self.narco = self.store.seed_topic("Narcotráfico", "violet")
        self.pollo = self.store.seed_keyword(self.narco, "el pollo", "Cocaína")


@pytest.fixture
def world() -> World:
    return World()


async def _client(world: World, user: AuthUser) -> AsyncIterator[httpx2.AsyncClient]:
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_dictionary] = lambda: world.manage

    def current() -> AuthUser:
        world.store.viewer = user.user_id
        return user

    application.dependency_overrides[get_current_user] = current
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


@pytest.fixture
async def as_ana(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, ANA):
        yield http


@pytest.fixture
async def as_jefa(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, JEFA):
        yield http


async def test_ver_el_diccionario(as_ana: httpx2.AsyncClient) -> None:
    response = await as_ana.get(BASE)

    body = response.json()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert (body["colors"], body["canEditShared"]) == (list(TOPIC_COLORS), False)
    topic = body["items"][0]
    assert (topic["name"], topic["shared"], topic["canEdit"], topic["mine"]) == (
        "Narcotráfico",
        True,
        False,
        False,
    )
    keyword = topic["keywords"][0]
    assert (keyword["term"], keyword["meaning"], keyword["kind"]) == ("el pollo", "Cocaína", "code")
    assert (keyword["canEdit"], keyword["canShare"], keyword["createdByName"]) == (
        False,
        False,
        "Sistema",
    )


async def test_claves_personales(as_ana: httpx2.AsyncClient, world: World) -> None:
    url = f"{BASE}/topics/{world.narco}/keywords"

    added = await as_ana.post(url, json={"term": "La Blanca", "meaning": "Cocaína"})
    repeated = await as_ana.post(url, json={"term": "la blanca"})
    team = await as_ana.post(url, json={"term": "perico", "shared": True})
    empty = await as_ana.post(url, json={"term": "  "})
    keyword_url = f"{BASE}/keywords/{added.json()['id']}"
    changed = await as_ana.patch(keyword_url, json={"term": "la blanca", "kind": "word"})
    shared_one = await as_ana.patch(f"{BASE}/keywords/{world.pollo}", json={"term": "x"})
    deleted = await as_ana.delete(keyword_url)

    assert added.status_code == 201
    assert (added.json()["mine"], added.json()["canEdit"], added.json()["shared"]) == (
        True,
        True,
        False,
    )
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "keyword_taken"
    assert team.status_code == 403
    assert team.json()["error"]["code"] == "dictionary_forbidden"
    assert empty.status_code == 422
    assert empty.json()["error"]["details"] == {"field": "term"}
    assert (changed.json()["term"], changed.json()["kind"]) == ("la blanca", "word")
    assert shared_one.status_code == 403
    assert deleted.status_code == 204
    assert (await as_ana.delete(keyword_url)).status_code == 404


async def test_temas_propios(as_ana: httpx2.AsyncClient) -> None:
    created = await as_ana.post(f"{BASE}/topics", json={"name": "Mis claves"})
    topic_url = f"{BASE}/topics/{created.json()['id']}"
    renamed = await as_ana.patch(topic_url, json={"name": "Robo", "color": "amber"})
    bad_color = await as_ana.patch(topic_url, json={"name": "Robo", "color": "rosa"})
    deleted = await as_ana.delete(topic_url)

    assert created.status_code == 201
    assert (created.json()["color"], created.json()["mine"], created.json()["ownerName"]) == (
        "cyan",
        True,
        "Ana",
    )
    assert (renamed.json()["name"], renamed.json()["color"]) == ("Robo", "amber")
    assert bad_color.status_code == 422
    assert deleted.status_code == 204


async def test_el_superusuario_cambia_lo_del_equipo(
    as_ana: httpx2.AsyncClient, as_jefa: httpx2.AsyncClient, world: World
) -> None:
    mine = (
        await as_ana.post(f"{BASE}/topics/{world.narco}/keywords", json={"term": "la nieve"})
    ).json()

    seen = (await as_jefa.get(BASE)).json()
    team_topic = await as_jefa.post(f"{BASE}/topics", json={"name": "Trata", "shared": True})
    team_word = await as_jefa.post(
        f"{BASE}/topics/{world.narco}/keywords", json={"term": "perico", "shared": True}
    )
    shared = await as_jefa.post(f"{BASE}/keywords/{mine['id']}/share")
    again = await as_jefa.post(f"{BASE}/keywords/{mine['id']}/share")
    by_ana = await as_ana.post(f"{BASE}/keywords/{world.pollo}/share")

    keywords = {k["term"]: k for k in seen["items"][0]["keywords"]}
    assert seen["canEditShared"] is True
    assert (keywords["la nieve"]["canEdit"], keywords["la nieve"]["canShare"]) == (False, True)
    assert keywords["el pollo"]["canEdit"] is True
    assert (team_topic.status_code, team_topic.json()["shared"]) == (201, True)
    assert (team_word.status_code, team_word.json()["shared"]) == (201, True)
    assert (shared.status_code, shared.json()["shared"], shared.json()["canShare"]) == (
        200,
        True,
        False,
    )
    assert again.status_code == 422
    assert by_ana.status_code == 403
