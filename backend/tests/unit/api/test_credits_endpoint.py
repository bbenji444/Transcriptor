"""``/api/v1/credits`` con los créditos en memoria (ADR-0010).

Sin ``lifespan`` (sin PostgreSQL): el caso de uso se arma con ``FakeCredits``.
La persona de cada petición se reemplaza con ``dependency_overrides``: el
superusuario «benji» o el usuario «prueba». Que la base no deje a una
persona ver o cambiar lo de otra lo revisa la prueba de integración
(``tests/integration/test_credits_repository.py``).
"""

from collections.abc import AsyncIterator

import httpx2
import pytest

from app.api.auth import get_current_user, require_superuser_user
from app.api.v1.credits import get_credits
from app.application.use_cases.access import require_superuser
from app.application.use_cases.credits import ManageCredits
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.main import create_app
from tests.unit.fake_credits import FakeCredits

pytestmark = pytest.mark.anyio

BASE = "/api/v1/credits"
BENJI = AuthUser(1, "benji", "Benji", Role.SUPERUSER)
PRUEBA = AuthUser(3, "prueba", "Prueba", Role.USER)


def _superuser_only(user: AuthUser) -> AuthUser:
    require_superuser(user)
    return user


@pytest.fixture
def store() -> FakeCredits:
    return FakeCredits([BENJI, PRUEBA], {PRUEBA.user_id: 25})


async def _client(store: FakeCredits, user: AuthUser) -> AsyncIterator[httpx2.AsyncClient]:
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_credits] = lambda: ManageCredits(store)
    application.dependency_overrides[get_current_user] = lambda: user
    application.dependency_overrides[require_superuser_user] = lambda: _superuser_only(user)
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


@pytest.fixture
async def as_prueba(store: FakeCredits) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(store, PRUEBA):
        yield http


@pytest.fixture
async def as_benji(store: FakeCredits) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(store, BENJI):
        yield http


async def test_mis_creditos_en_camel_case(as_prueba: httpx2.AsyncClient) -> None:
    response = await as_prueba.get(f"{BASE}/me")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"balance": 25, "unlimited": False, "requests": []}


async def test_el_superusuario_es_ilimitado(as_benji: httpx2.AsyncClient) -> None:
    body = (await as_benji.get(f"{BASE}/me")).json()
    assert (body["balance"], body["unlimited"]) == (None, True)


async def test_pedir_mas_responde_201_con_la_solicitud(as_prueba: httpx2.AsyncClient) -> None:
    response = await as_prueba.post(f"{BASE}/requests", json={"amount": 50, "note": " Caso 1 "})

    assert response.status_code == 201
    body = response.json()
    assert (body["id"], body["userId"], body["displayName"]) == (1, 3, "Prueba")
    assert (body["amount"], body["note"], body["status"]) == (50, "Caso 1", "pending")
    assert body["createdAt"].startswith("2026-12-07T18:00:00")
    assert body["decidedAt"] is None
    mine = (await as_prueba.get(f"{BASE}/me")).json()
    assert [r["id"] for r in mine["requests"]] == [1]


@pytest.mark.parametrize("amount", [0, 100_001])
async def test_pedir_fuera_de_rango_da_su_codigo(
    as_prueba: httpx2.AsyncClient, amount: int
) -> None:
    response = await as_prueba.post(f"{BASE}/requests", json={"amount": amount})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_credit_request"


async def test_un_usuario_normal_no_administra(as_prueba: httpx2.AsyncClient) -> None:
    for method, path, body in (
        ("GET", f"{BASE}/requests", None),
        ("POST", f"{BASE}/requests/1/approve", None),
        ("POST", f"{BASE}/requests/1/reject", None),
        ("GET", f"{BASE}/users", None),
        ("PUT", f"{BASE}/users/3", {"balance": 1000}),
        ("POST", f"{BASE}/users/3/top-up", {"amount": 1000}),
        ("POST", f"{BASE}/prices", {"name": "AT&T", "cost": 0}),
        ("PUT", f"{BASE}/prices/fuente_a", {"cost": 0}),
        ("DELETE", f"{BASE}/prices/fuente_a", None),
    ):
        response = await as_prueba.request(method, path, json=body)
        assert response.status_code == 403, path


async def test_el_superusuario_aprueba_y_rechaza(
    as_prueba: httpx2.AsyncClient, as_benji: httpx2.AsyncClient, store: FakeCredits
) -> None:
    await as_prueba.post(f"{BASE}/requests", json={"amount": 50})
    await as_prueba.post(f"{BASE}/requests", json={"amount": 20})

    listed = (await as_benji.get(f"{BASE}/requests")).json()["items"]
    approved = await as_benji.post(f"{BASE}/requests/1/approve")
    rejected = await as_benji.post(f"{BASE}/requests/2/reject")
    again = await as_benji.post(f"{BASE}/requests/1/reject")

    assert [i["id"] for i in listed] == [2, 1]
    assert approved.json()["status"] == "approved"
    assert rejected.json()["status"] == "rejected"
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "credit_request_closed"
    assert store.balances[PRUEBA.user_id] == 75


async def test_el_superusuario_ve_y_asigna_saldos(as_benji: httpx2.AsyncClient) -> None:
    listed = (await as_benji.get(f"{BASE}/users")).json()
    assigned = await as_benji.put(f"{BASE}/users/3", json={"balance": 40})
    negative = await as_benji.put(f"{BASE}/users/3", json={"balance": -1})
    missing = await as_benji.put(f"{BASE}/users/99", json={"balance": 1})

    assert listed == {"items": [{"userId": 1, "balance": None}, {"userId": 3, "balance": 25}]}
    assert assigned.json() == {"userId": 3, "balance": 40}
    assert negative.status_code == 422
    assert negative.json()["error"]["code"] == "invalid_credit_balance"
    assert missing.status_code == 404


async def test_el_superusuario_recarga(as_benji: httpx2.AsyncClient, store: FakeCredits) -> None:
    topped = await as_benji.post(f"{BASE}/users/3/top-up", json={"amount": 15})
    zero = await as_benji.post(f"{BASE}/users/3/top-up", json={"amount": 0})
    missing = await as_benji.post(f"{BASE}/users/99/top-up", json={"amount": 5})

    assert topped.status_code == 200
    assert topped.json() == {"userId": 3, "balance": 40}
    assert zero.status_code == 422
    assert zero.json()["error"]["code"] == "invalid_credit_balance"
    assert missing.status_code == 404
    assert store.balances[PRUEBA.user_id] == 40


async def test_cualquiera_ve_los_precios(as_prueba: httpx2.AsyncClient) -> None:
    response = await as_prueba.get(f"{BASE}/prices")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "items": [
            {"code": "fuente_b", "name": "Altán", "cost": 1, "connected": True},
            {"code": "fuente_a", "name": "Telcel", "cost": 1, "connected": True},
        ]
    }


async def test_el_superusuario_agrega_cambia_y_quita_companias(
    as_benji: httpx2.AsyncClient, store: FakeCredits
) -> None:
    added = await as_benji.post(f"{BASE}/prices", json={"name": " AT&T ", "cost": 2})
    repeated = await as_benji.post(f"{BASE}/prices", json={"name": "at&t", "cost": 1})
    blank = await as_benji.post(f"{BASE}/prices", json={"name": "&&", "cost": 1})
    changed = await as_benji.put(f"{BASE}/prices/fuente_a", json={"cost": 3})
    too_much = await as_benji.put(f"{BASE}/prices/fuente_a", json={"cost": 1001})
    unknown = await as_benji.put(f"{BASE}/prices/nadie", json={"cost": 1})
    bad_code = await as_benji.put(f"{BASE}/prices/AT%26T", json={"cost": 1})
    connected = await as_benji.delete(f"{BASE}/prices/fuente_b")
    removed = await as_benji.delete(f"{BASE}/prices/att")

    assert added.status_code == 201
    assert added.json() == {"code": "att", "name": "AT&T", "cost": 2, "connected": False}
    assert repeated.status_code == 409
    assert repeated.json()["error"]["code"] == "credit_price_conflict"
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "invalid_credit_price"
    assert changed.json() == {"code": "fuente_a", "name": "Telcel", "cost": 3, "connected": True}
    assert too_much.status_code == 422
    assert unknown.status_code == 404
    assert bad_code.status_code == 422
    assert connected.status_code == 409
    assert removed.status_code == 204
    assert [(p.code, p.cost) for p in store.price_list] == [("fuente_a", 3), ("fuente_b", 1)]
