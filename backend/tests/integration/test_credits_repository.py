"""Créditos contra el PostgreSQL de pruebas (``localizador_test``, migraciones 0013 y 0014).

Con la seguridad por filas de verdad:

- una persona crea y lee **solo sus** solicitudes; no puede crear una a
  nombre de otra ni asignarse saldo, aunque llegue al repositorio sin pasar
  por el caso de uso;
- el superusuario ve todas, las aprueba (suma al saldo) o rechaza una sola
  vez, y asigna saldos; los superusuarios salen con saldo ``None``;
- el cobro nunca baja de 0, y sin fila de saldo no hay nada que cobrar;
- todos leen los precios (Telcel y Altán arrancan en 1); solo el
  superusuario los cambia, agrega o quita, y una recarga suma al saldo;
- cada cambio deja su registro en ``audit_log``.
"""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.credits_repository import PostgresCredits
from app.application.audit import Actor, AuditEntry
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.credits import (
    CompanyPrice,
    CreditPriceConflictError,
    CreditRequestClosedError,
    CreditRequestStatus,
    InvalidCreditBalanceError,
)
from app.domain.errors import NotFoundError

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

BACKEND_DIR = Path(__file__).resolve().parents[2]
ANA = "prueba-creditos-ana"
PEPE = "prueba-creditos-pepe"
JEFA = "prueba-creditos-jefa"
NAMES = {"a": ANA, "p": PEPE, "j": JEFA}
_THEIRS = "(SELECT id FROM users WHERE username IN (:a, :p, :j))"


# Una compañía de prueba (se quita al terminar).
TEST_COMPANY = CompanyPrice("prueba_creditos_att", "Prueba Créditos AT&T", 2, connected=False)


def _empty(engine: Engine) -> None:
    # Sin app.role la base trata la conexión como el sistema (puede borrar).
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM credit_prices WHERE code = :c"), {"c": TEST_COMPANY.code})
        conn.execute(text(f"DELETE FROM credit_requests WHERE user_id IN {_THEIRS}"), NAMES)  # noqa: S608 — texto fijo
        conn.execute(text(f"DELETE FROM user_credits WHERE user_id IN {_THEIRS}"), NAMES)  # noqa: S608 — texto fijo
        conn.execute(text("DELETE FROM audit_log WHERE user_id IN (:a, :p, :j)"), NAMES)
        conn.execute(text("DELETE FROM users WHERE username IN (:a, :p, :j)"), NAMES)


@pytest.fixture
def sync_engine(settings: Settings) -> Iterator[Engine]:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ALEMBIC_TARGET", "test")
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    engine = create_engine(settings.database_url(test=True))
    _empty(engine)
    yield engine
    _empty(engine)
    engine.dispose()


def _person(engine: Engine, username: str, name: str, role: Role) -> AuthUser:
    with engine.begin() as conn:
        user_id = conn.execute(
            text(
                "INSERT INTO users (username, display_name, role, created_by) "
                "VALUES (:u, :n, :r, 'prueba') RETURNING id"
            ),
            {"u": username, "n": name, "r": role.value},
        ).scalar_one()
    return AuthUser(int(user_id), username, name, role)


@pytest.fixture
def people(sync_engine: Engine) -> tuple[AuthUser, AuthUser, AuthUser]:
    return (
        _person(sync_engine, ANA, "Ana Créditos", Role.USER),
        _person(sync_engine, PEPE, "Pepe Créditos", Role.USER),
        _person(sync_engine, JEFA, "Jefa Créditos", Role.SUPERUSER),
    )


@pytest.fixture
async def store(settings: Settings, sync_engine: Engine) -> AsyncIterator[PostgresCredits]:
    engine: AsyncEngine = create_api_engine(settings.database_url(test=True))
    yield PostgresCredits(engine)
    await engine.dispose()


def _audit(user: AuthUser, action: str) -> AuditEntry:
    return AuditEntry(Actor(user.username, "198.51.100.7"), action, {})


async def test_cada_quien_pide_y_ve_solo_lo_suyo(
    store: PostgresCredits, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    with as_user(ana):
        created = await store.add_request(
            ana.user_id, 50, "Caso 1", _audit(ana, "credit.requested")
        )
        mine = await store.requests_of(ana.user_id, 10)
    with as_user(pepe):
        theirs = await store.requests_of(ana.user_id, 10)
        with pytest.raises(DBAPIError):
            await store.add_request(ana.user_id, 10, "", _audit(pepe, "credit.requested"))

    assert created.status is CreditRequestStatus.PENDING
    assert (created.amount, created.note, created.decided_at) == (50, "Caso 1", None)
    assert [r.request_id for r in mine] == [created.request_id]
    assert theirs == []
    with sync_engine.begin() as conn:
        actions = conn.execute(
            text("SELECT action FROM audit_log WHERE user_id = :a"), {"a": ANA}
        ).scalars()
        assert list(actions) == ["credit.requested"]


async def test_una_persona_no_se_asigna_saldo_ni_decide(
    store: PostgresCredits, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, _ = people
    with as_user(ana):
        created = await store.add_request(ana.user_id, 50, "", _audit(ana, "credit.requested"))
        # ``users`` no se le deja leer: para la base la persona no existe.
        with pytest.raises(NotFoundError):
            await store.set_balance(ana.user_id, 1000, _audit(ana, "credit.balance_set"))
        # La solicitud no se le deja cambiar: para la base no hay pendiente.
        with pytest.raises(CreditRequestClosedError):
            await store.decide(created.request_id, True, ana.user_id, _audit(ana, "x"))
    assert await store.balance(ana.user_id) == 0


async def test_el_superusuario_aprueba_una_vez_y_asigna(
    store: PostgresCredits, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    with as_user(ana):
        first = await store.add_request(ana.user_id, 50, "", _audit(ana, "credit.requested"))
        second = await store.add_request(ana.user_id, 20, "", _audit(ana, "credit.requested"))
    with as_user(jefa):
        approved = await store.decide(
            first.request_id, True, jefa.user_id, _audit(jefa, "credit.approved")
        )
        rejected = await store.decide(
            second.request_id, False, jefa.user_id, _audit(jefa, "credit.rejected")
        )
        with pytest.raises(CreditRequestClosedError):
            await store.decide(first.request_id, True, jefa.user_id, _audit(jefa, "x"))
        everyone = [r for r in await store.all_requests(100) if r.user_id == ana.user_id]
        assigned = await store.set_balance(pepe.user_id, 7, _audit(jefa, "credit.balance_set"))
        with pytest.raises(InvalidCreditBalanceError):
            await store.set_balance(jefa.user_id, 7, _audit(jefa, "credit.balance_set"))
        balances = {p.user_id: p.balance for p in await store.people()}

    assert approved.status is CreditRequestStatus.APPROVED
    assert approved.decided_at is not None
    assert approved.display_name == "Ana Créditos"
    assert rejected.status is CreditRequestStatus.REJECTED
    assert {r.request_id for r in everyone} == {first.request_id, second.request_id}
    assert await store.balance(ana.user_id) == 50
    assert (assigned.user_id, assigned.balance) == (pepe.user_id, 7)
    assert balances[ana.user_id] == 50
    assert balances[pepe.user_id] == 7
    assert balances[jefa.user_id] is None


async def test_el_cobro_nunca_baja_de_cero(
    store: PostgresCredits, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    with as_user(jefa):
        await store.set_balance(ana.user_id, 2, _audit(jefa, "credit.balance_set"))

    assert await store.charge(ana.user_id, 1) == 1
    assert await store.charge(ana.user_id, 1) == 0
    assert await store.charge(ana.user_id, 1) == 0
    # Sin fila de saldo no hay nada que cobrar.
    assert await store.charge(pepe.user_id, 1) == 0
    assert await store.balance(pepe.user_id) == 0


@pytest.fixture
def starting_costs(sync_engine: Engine) -> Iterator[dict[str, int]]:
    # Lo que cuestan Telcel y Altán antes de la prueba: se deja igual al final.
    with sync_engine.begin() as conn:
        rows = conn.execute(text("SELECT code, cost FROM credit_prices")).all()
    costs = {str(code): int(cost) for code, cost in rows}
    yield costs
    with sync_engine.begin() as conn:
        for code, cost in costs.items():
            conn.execute(
                text("UPDATE credit_prices SET cost = :cost WHERE code = :code"),
                {"code": code, "cost": cost},
            )


async def test_todos_leen_los_precios_y_solo_el_superusuario_los_cambia(
    store: PostgresCredits,
    people: tuple[AuthUser, AuthUser, AuthUser],
    starting_costs: dict[str, int],
    sync_engine: Engine,
) -> None:
    ana, _, jefa = people
    with as_user(ana):
        seen = await store.prices()
        # La política no le deja cambiarla: para el repositorio no existe.
        with pytest.raises(NotFoundError):
            await store.set_price("fuente_a", 0, _audit(ana, "credit.price_changed"))
        with pytest.raises(DBAPIError):
            await store.add_price(TEST_COMPANY, _audit(ana, "credit.price_added"))
    with as_user(jefa):
        added = await store.add_price(TEST_COMPANY, _audit(jefa, "credit.price_added"))
        with pytest.raises(CreditPriceConflictError):
            await store.add_price(
                CompanyPrice("otra_clave", TEST_COMPANY.name.upper(), 1, connected=False),
                _audit(jefa, "credit.price_added"),
            )
        changed = await store.set_price("fuente_a", 4, _audit(jefa, "credit.price_changed"))
        listed = await store.prices()
        await store.remove_price(TEST_COMPANY.code, _audit(jefa, "credit.price_removed"))
        with pytest.raises(NotFoundError):
            await store.remove_price(TEST_COMPANY.code, _audit(jefa, "credit.price_removed"))

    assert {p.code for p in seen} >= {"fuente_a", "fuente_b"}
    assert [p.connected for p in seen][:2] == [True, True]
    assert starting_costs["fuente_a"] == starting_costs["fuente_b"] == 1
    assert added == TEST_COMPANY
    assert (changed.code, changed.name, changed.cost) == ("fuente_a", "Telcel", 4)
    assert TEST_COMPANY in listed
    flags = [p.connected for p in listed]
    assert flags == sorted(flags, reverse=True)
    assert {p.code: p.cost for p in listed}["fuente_a"] == 4
    assert TEST_COMPANY.code not in {p.code for p in await store.prices()}
    with sync_engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT action, payload->>'before', payload->>'after' FROM audit_log "
                "WHERE user_id = :j AND entity_type = 'credit_prices' ORDER BY id"
            ),
            {"j": JEFA},
        ).all()
    assert [tuple(row) for row in rows] == [
        ("credit.price_added", None, None),
        ("credit.price_changed", "1", "4"),
        ("credit.price_removed", None, None),
    ]


async def test_recargar_suma_y_queda_en_la_bitacora(
    store: PostgresCredits, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    with as_user(pepe), pytest.raises(NotFoundError):
        await store.top_up(ana.user_id, 10, _audit(pepe, "credit.topped_up"))
    with as_user(jefa):
        await store.set_balance(ana.user_id, 5, _audit(jefa, "credit.balance_set"))
        topped = await store.top_up(ana.user_id, 10, _audit(jefa, "credit.topped_up"))
        first = await store.top_up(pepe.user_id, 3, _audit(jefa, "credit.topped_up"))
        with pytest.raises(InvalidCreditBalanceError):
            await store.top_up(jefa.user_id, 3, _audit(jefa, "credit.topped_up"))

    assert (topped.user_id, topped.balance) == (ana.user_id, 15)
    assert (first.user_id, first.balance) == (pepe.user_id, 3)
    assert await store.balance(ana.user_id) == 15
    with sync_engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT payload->>'before', payload->>'after' FROM audit_log "
                "WHERE user_id = :j AND action = 'credit.topped_up' ORDER BY id"
            ),
            {"j": JEFA},
        ).all()
    assert [tuple(row) for row in rows] == [("5", "15"), ("0", "3")]
