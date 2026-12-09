"""Créditos de transcripción (ADR-0005): ``ManageCredits``.

Todo en memoria (``FakeCredits``). Lo que cuenta:

- un audio cuesta el precio del minuto por cada minuto empezado (35 s → 1,
  61 s → 2);
- los superusuarios ponen el precio; nadie más;
- sin créditos no se acepta el audio, contando lo que ya está en cola;
- los superusuarios no gastan ni se revisan;
- un audio gratis (precio 0) no cobra.
"""

import logging

import pytest

from app.application.use_cases.credits import (
    ACTION_APPROVED,
    ACTION_BALANCE_SET,
    ACTION_PRICE_CHANGED,
    ACTION_REJECTED,
    ACTION_REQUESTED,
    ACTION_TOPPED_UP,
    NO_CREDITS,
    ManageCredits,
)
from app.domain.access import AuthUser, Role
from app.domain.credits import (
    AUDIO_MINUTE,
    CreditRequestClosedError,
    CreditRequestStatus,
    InsufficientCreditsError,
    InvalidCreditBalanceError,
    InvalidCreditPriceError,
    InvalidCreditRequestError,
)
from app.domain.errors import ForbiddenError, NotFoundError
from tests.unit.fake_credits import FakeCredits

pytestmark = pytest.mark.anyio

BENJI = AuthUser(1, "benji", "Benji", Role.SUPERUSER)
PRUEBA = AuthUser(3, "prueba", "Prueba", Role.USER)


def _store(balance: int = 0) -> FakeCredits:
    return FakeCredits([BENJI, PRUEBA], {PRUEBA.user_id: balance})


# --- Ver, pedir, aprobar y asignar -----------------------------------------


async def test_mis_creditos_trae_saldo_y_solicitudes_con_mi_nombre() -> None:
    store = _store(25)
    manage = ManageCredits(store)
    await manage.ask(PRUEBA, 50, "  Caso 1 ", ip="10.0.0.9")

    mine = await manage.mine(PRUEBA)

    assert mine.balance == 25
    [request] = mine.requests
    assert (request.amount, request.note, request.display_name) == (50, "Caso 1", "Prueba")
    assert request.status is CreditRequestStatus.PENDING
    [audit] = store.audits
    assert (audit.action, audit.actor.user_id, audit.actor.ip) == (
        ACTION_REQUESTED,
        "prueba",
        "10.0.0.9",
    )


async def test_el_superusuario_es_ilimitado() -> None:
    mine = await ManageCredits(_store()).mine(BENJI)
    assert mine.balance is None


async def test_pedir_fuera_de_rango_no_guarda_nada() -> None:
    store = _store()
    with pytest.raises(InvalidCreditRequestError):
        await ManageCredits(store).ask(PRUEBA, 0, "")
    assert store.requests == []


async def test_aprobar_suma_y_rechazar_no() -> None:
    store = _store(5)
    manage = ManageCredits(store)
    first = await manage.ask(PRUEBA, 50, "")
    second = await manage.ask(PRUEBA, 20, "")

    approved = await manage.decide(BENJI, first.request_id, approve=True)
    rejected = await manage.decide(BENJI, second.request_id, approve=False)

    assert approved.status is CreditRequestStatus.APPROVED
    assert rejected.status is CreditRequestStatus.REJECTED
    assert store.balances[PRUEBA.user_id] == 55
    assert [a.action for a in store.audits[-2:]] == [ACTION_APPROVED, ACTION_REJECTED]
    with pytest.raises(CreditRequestClosedError):
        await manage.decide(BENJI, first.request_id, approve=True)
    assert store.balances[PRUEBA.user_id] == 55


async def test_solo_el_superusuario_decide_ve_todo_y_asigna() -> None:
    manage = ManageCredits(_store())
    request = await manage.ask(PRUEBA, 50, "")
    with pytest.raises(ForbiddenError):
        await manage.decide(PRUEBA, request.request_id, approve=True)
    with pytest.raises(ForbiddenError):
        await manage.all_requests(PRUEBA)
    with pytest.raises(ForbiddenError):
        await manage.people(PRUEBA)
    with pytest.raises(ForbiddenError):
        await manage.set_balance(PRUEBA, PRUEBA.user_id, 1000)
    with pytest.raises(ForbiddenError):
        await manage.top_up(PRUEBA, PRUEBA.user_id, 1000)
    with pytest.raises(ForbiddenError):
        await manage.set_price(PRUEBA, AUDIO_MINUTE, 0)


async def test_recargar_suma_al_saldo() -> None:
    store = _store(5)
    manage = ManageCredits(store)

    person = await manage.top_up(BENJI, PRUEBA.user_id, 20, ip="10.0.0.1")

    assert (person.user_id, person.balance) == (PRUEBA.user_id, 25)
    assert store.audits[-1].action == ACTION_TOPPED_UP
    assert store.audits[-1].payload == {"amount": 20}
    with pytest.raises(InvalidCreditBalanceError):
        await manage.top_up(BENJI, PRUEBA.user_id, 0)
    with pytest.raises(InvalidCreditBalanceError):
        await manage.top_up(BENJI, BENJI.user_id, 10)
    with pytest.raises(NotFoundError):
        await manage.top_up(BENJI, 999, 10)
    assert store.balances[PRUEBA.user_id] == 25


async def test_asignar_un_saldo() -> None:
    store = _store(5)
    manage = ManageCredits(store)

    person = await manage.set_balance(BENJI, PRUEBA.user_id, 40, ip="10.0.0.1")

    assert (person.user_id, person.balance) == (PRUEBA.user_id, 40)
    assert store.audits[-1].action == ACTION_BALANCE_SET
    people = {p.user_id: p.balance for p in await manage.people(BENJI)}
    assert people == {BENJI.user_id: None, PRUEBA.user_id: 40}
    with pytest.raises(InvalidCreditBalanceError):
        await manage.set_balance(BENJI, PRUEBA.user_id, -1)
    with pytest.raises(InvalidCreditBalanceError):
        await manage.set_balance(BENJI, BENJI.user_id, 10)
    with pytest.raises(NotFoundError):
        await manage.set_balance(BENJI, 999, 10)


async def test_todas_las_solicitudes_pendientes_primero() -> None:
    manage = ManageCredits(_store())
    first = await manage.ask(PRUEBA, 10, "")
    await manage.ask(PRUEBA, 20, "")
    await manage.decide(BENJI, (await manage.ask(PRUEBA, 30, "")).request_id, approve=False)

    items = await manage.all_requests(BENJI)

    assert [i.amount for i in items] == [20, 10, 30]
    assert items[1].request_id == first.request_id


# --- El cobro en cada consulta ----------------------------------------------


# --- El precio del minuto -----------------------------------------------------


async def test_todos_ven_el_precio_del_minuto() -> None:
    prices = await ManageCredits(_store()).prices()

    assert [(p.code, p.name, p.cost) for p in prices] == [(AUDIO_MINUTE, "Minuto de audio", 1)]


async def test_el_superusuario_cambia_el_precio_y_queda_en_la_bitacora() -> None:
    store = _store()
    manage = ManageCredits(store)

    changed = await manage.set_price(BENJI, AUDIO_MINUTE, 3, ip="10.0.0.1")

    assert changed.cost == 3
    assert [a.action for a in store.audits] == [ACTION_PRICE_CHANGED]
    assert await manage.quote(90) == 6


async def test_un_precio_malo_o_que_no_existe_no_se_guarda() -> None:
    store = _store()
    manage = ManageCredits(store)
    with pytest.raises(InvalidCreditPriceError):
        await manage.set_price(BENJI, AUDIO_MINUTE, -1)
    with pytest.raises(InvalidCreditPriceError):
        await manage.set_price(BENJI, AUDIO_MINUTE, 5000)
    with pytest.raises(NotFoundError):
        await manage.set_price(BENJI, "nadie", 2)
    with pytest.raises(ForbiddenError):
        await manage.set_price(PRUEBA, AUDIO_MINUTE, 2)
    assert store.audits == []


# --- Cotizar, revisar y cobrar un audio --------------------------------------


@pytest.mark.parametrize(
    ("seconds", "cost"),
    [(0.5, 1), (35, 1), (60, 1), (60.4, 2), (61, 2), (600, 10), (1799, 30)],
)
async def test_se_cobra_cada_minuto_empezado(seconds: float, cost: int) -> None:
    assert await ManageCredits(_store()).quote(seconds) == cost


async def test_si_alcanza_se_acepta_y_si_no_se_dice_por_que() -> None:
    manage = ManageCredits(_store(3))

    await manage.check(PRUEBA, 3)
    with pytest.raises(InsufficientCreditsError) as caught:
        await manage.check(PRUEBA, 4)

    assert "audio" in caught.value.message


async def test_lo_que_ya_esta_en_cola_aparta_sus_creditos() -> None:
    manage = ManageCredits(_store(5))

    await manage.check(PRUEBA, 2, reserved=[3])
    with pytest.raises(InsufficientCreditsError) as caught:
        await manage.check(PRUEBA, 2, reserved=[3, 1])

    assert "cola" in caught.value.message


async def test_cobrar_resta_del_saldo_y_nunca_baja_de_cero() -> None:
    store = _store(3)
    manage = ManageCredits(store)

    await manage.charge(PRUEBA.user_id, is_superuser=False, cost=2)
    await manage.charge(PRUEBA.user_id, is_superuser=False, cost=5)

    assert store.amounts == [2, 5]
    assert store.balances[PRUEBA.user_id] == 0


async def test_el_superusuario_no_gasta_ni_se_revisa() -> None:
    store = _store()
    manage = ManageCredits(store)

    await manage.check(BENJI, 10_000)
    await manage.charge(BENJI.user_id, is_superuser=True, cost=10)

    assert store.charges == []


async def test_un_audio_gratis_no_cobra() -> None:
    store = _store()
    manage = ManageCredits(store)
    await manage.set_price(BENJI, AUDIO_MINUTE, 0)

    await manage.check(PRUEBA, await manage.quote(300))
    await manage.charge(PRUEBA.user_id, is_superuser=False, cost=0)

    assert store.charges == []


async def test_el_cobro_solo_deja_ids_y_numeros_en_el_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    await ManageCredits(_store(4)).charge(PRUEBA.user_id, is_superuser=False, cost=1)

    record = next(r for r in caplog.records if r.getMessage() == "Crédito cobrado")
    assert (record.user_id, record.cost, record.left) == (PRUEBA.user_id, 1, 3)  # type: ignore[attr-defined]


async def test_sin_creditos_que_cuidar_todo_es_gratis() -> None:
    assert await NO_CREDITS.quote(600) == 0
    await NO_CREDITS.check(PRUEBA, 10_000)
    await NO_CREDITS.charge(PRUEBA.user_id, is_superuser=False, cost=10)
