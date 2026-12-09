"""Las reglas de los créditos de transcripción (``app/domain/credits.py``, ADR-0005)."""

import pytest

from app.domain.access import AuthUser, Role
from app.domain.credits import (
    AUDIO_MINUTE,
    CREDIT_NOTE_MAX_CHARS,
    CREDITS_PER_MINUTE,
    MAX_CREDIT_BALANCE,
    MAX_CREDIT_REQUEST,
    MAX_MINUTE_COST,
    InsufficientCreditsError,
    InvalidCreditBalanceError,
    InvalidCreditPriceError,
    InvalidCreditRequestError,
    billable_minutes,
    check_balance,
    check_cost,
    check_enough,
    check_request,
    check_top_up,
    cost_of,
    is_unlimited,
)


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
    assert "este audio cuesta 4" in error.value.message


def test_si_no_alcanzan_por_lo_apartado_lo_dice() -> None:
    with pytest.raises(InsufficientCreditsError) as error:
        check_enough(5, 2, [2, 2])
    assert "4 ya están apartados" in error.value.message
    assert "audios en cola" in error.value.message
    assert "cuesta 2" in error.value.message


def test_una_recarga_va_de_1_al_tope_de_una_solicitud() -> None:
    assert check_top_up(1) == 1
    assert check_top_up(MAX_CREDIT_REQUEST) == MAX_CREDIT_REQUEST
    for bad in (0, -3, MAX_CREDIT_REQUEST + 1):
        with pytest.raises(InvalidCreditBalanceError):
            check_top_up(bad)


def test_un_precio_va_de_0_al_tope() -> None:
    assert check_cost(0) == 0
    assert check_cost(MAX_MINUTE_COST) == MAX_MINUTE_COST
    for bad in (-1, MAX_MINUTE_COST + 1):
        with pytest.raises(InvalidCreditPriceError) as error:
            check_cost(bad)
        assert error.value.code == "invalid_credit_price"


@pytest.mark.parametrize(
    ("seconds", "minutes"),
    [(0, 1), (0.2, 1), (59.9, 1), (60, 1), (60.01, 2), (119, 2), (1800, 30)],
)
def test_se_cuenta_cada_minuto_empezado_y_al_menos_uno(seconds: float, minutes: int) -> None:
    assert billable_minutes(seconds) == minutes


def test_un_audio_cuesta_el_precio_por_minuto() -> None:
    assert cost_of({AUDIO_MINUTE: 3}, 150) == 9
    assert cost_of({AUDIO_MINUTE: 0}, 150) == 0
    # Sin precio guardado: el de arranque.
    assert cost_of({}, 61) == 2 * CREDITS_PER_MINUTE
