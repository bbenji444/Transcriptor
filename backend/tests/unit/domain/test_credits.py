"""Las reglas de los créditos de consulta (``app/domain/credits.py``, ADR-0010)."""

import pytest

from app.domain.access import AuthUser, Role
from app.domain.credits import (
    COMPANY_NAME_MAX_CHARS,
    CREDIT_NOTE_MAX_CHARS,
    CREDITS_PER_LOOKUP,
    MAX_CREDIT_BALANCE,
    MAX_CREDIT_REQUEST,
    MAX_LOOKUP_COST,
    InsufficientCreditsError,
    InvalidCreditBalanceError,
    InvalidCreditPriceError,
    InvalidCreditRequestError,
    check_balance,
    check_company_name,
    check_cost,
    check_enough,
    check_request,
    check_top_up,
    company_code,
    cost_of,
    is_unlimited,
)
from app.domain.lookup import LookupSource


def test_solo_los_superusuarios_son_ilimitados() -> None:
    assert is_unlimited(AuthUser(1, "benji", "Benji", Role.SUPERUSER))
    assert not is_unlimited(AuthUser(3, "prueba", "Prueba", Role.USER))


def test_una_solicitud_limpia_su_nota() -> None:
    assert check_request(50, "  Caso 1  ") == "Caso 1"
    assert check_request(MAX_CREDIT_REQUEST, "x" * 500) == "x" * CREDIT_NOTE_MAX_CHARS


@pytest.mark.parametrize("amount", [0, -5, MAX_CREDIT_REQUEST + 1])
def test_una_solicitud_fuera_de_rango_no_sirve(amount: int) -> None:
    with pytest.raises(InvalidCreditRequestError) as error:
        check_request(amount, "")
    assert error.value.code == "invalid_credit_request"
    assert "100,000" in error.value.message


def test_un_saldo_va_de_0_al_tope() -> None:
    assert check_balance(0) == 0
    assert check_balance(MAX_CREDIT_BALANCE) == MAX_CREDIT_BALANCE
    for bad in (-1, MAX_CREDIT_BALANCE + 1):
        with pytest.raises(InvalidCreditBalanceError):
            check_balance(bad)


def test_alcanza_si_cubre_el_precio_y_lo_apartado() -> None:
    check_enough(1, 1)
    check_enough(10, 10)
    check_enough(10, 4, [3, 3])
    check_enough(0, 0)


def test_sin_creditos_lo_dice_y_responde_409() -> None:
    with pytest.raises(InsufficientCreditsError) as error:
        check_enough(0, 1)
    assert error.value.code == "insufficient_credits"
    assert "sin créditos" in error.value.message


def test_si_no_alcanzan_dice_cuantos_quedan_y_cuanto_cuesta() -> None:
    with pytest.raises(InsufficientCreditsError) as error:
        check_enough(3, 4)
    assert "te quedan 3" in error.value.message
    assert "cuesta 4" in error.value.message


def test_si_no_alcanzan_por_lo_apartado_lo_dice() -> None:
    with pytest.raises(InsufficientCreditsError) as error:
        check_enough(5, 2, [2, 2])
    assert "4 ya están apartados" in error.value.message
    assert "cuesta 2" in error.value.message


def test_una_recarga_va_de_1_al_tope_de_una_solicitud() -> None:
    assert check_top_up(1) == 1
    assert check_top_up(MAX_CREDIT_REQUEST) == MAX_CREDIT_REQUEST
    for bad in (0, -3, MAX_CREDIT_REQUEST + 1):
        with pytest.raises(InvalidCreditBalanceError):
            check_top_up(bad)


def test_un_precio_va_de_0_al_tope() -> None:
    assert check_cost(0) == 0
    assert check_cost(MAX_LOOKUP_COST) == MAX_LOOKUP_COST
    for bad in (-1, MAX_LOOKUP_COST + 1):
        with pytest.raises(InvalidCreditPriceError) as error:
            check_cost(bad)
        assert error.value.code == "invalid_credit_price"


def test_el_nombre_de_una_compania_se_limpia() -> None:
    assert check_company_name("  AT&T   México ") == "AT&T México"
    for bad in ("", "   ", "x" * (COMPANY_NAME_MAX_CHARS + 1)):
        with pytest.raises(InvalidCreditPriceError):
            check_company_name(bad)


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("AT&T", "att"),
        ("Movistar México", "movistar_mexico"),
        ("  Bait  ", "bait"),
        ("Ñu 2", "nu_2"),
    ],
)
def test_la_clave_sale_del_nombre(name: str, code: str) -> None:
    assert company_code(name) == code


def test_un_nombre_sin_letras_no_da_clave() -> None:
    with pytest.raises(InvalidCreditPriceError):
        company_code("&&& ---")


def test_cada_compania_cuesta_su_precio() -> None:
    prices = {"fuente_a": 3, "fuente_b": 5}
    assert cost_of(prices, LookupSource.A) == 3
    assert cost_of(prices, LookupSource.B) == 5
    # Las dos a la vez (ya no lo ofrece la pantalla): lo de la más cara.
    assert cost_of(prices, None) == 5
    # Sin precio guardado: lo de antes.
    assert cost_of({}, LookupSource.A) == CREDITS_PER_LOOKUP
