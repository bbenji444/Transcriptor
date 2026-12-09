"""Créditos de transcripción (ADR-0005; ADR-0010 del localizador).

Vienen del localizador, donde cada consulta gastaba lo que costara su
compañía. Aquí (Benji, 09/12/2026: «trae casos y créditos»):

- cada audio que **se transcribe bien** gasta lo que cuesten sus minutos:
  el precio por minuto de audio, por cada minuto empezado (un audio de 61 s
  cuenta como 2 minutos). Un audio que falla o se cancela no gasta;
- el precio por minuto lo ponen los superusuarios en «Accesos → Créditos».
  Empieza en 1;
- los superusuarios tienen créditos **ilimitados**;
- una persona nueva empieza en **0**: un superusuario le asigna los créditos;
- para tener más, la persona **pide** una cantidad y un superusuario la
  aprueba (se le suman) o la rechaza; el pago es por fuera;
- sin créditos no se sube: «Transcribir» rechaza el audio antes de
  guardarlo, y los audios que siguen en cola apartan lo que costarán.

Aquí solo van las reglas y los datos; no conoce la base ni HTTP.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.domain.access import AuthUser
from app.domain.errors import ConflictError, InvalidRequestError

# Clave del único precio: créditos por minuto de audio (migración 0001).
AUDIO_MINUTE = "audio_minute"
# Lo que cuesta un minuto si no hay precio guardado (y el precio de arranque).
CREDITS_PER_MINUTE = 1
# Lo más que puede costar un minuto (un tope para no dejar a alguien sin
# saldo por un cero de más al escribir el precio).
MAX_MINUTE_COST = 1_000
# Largo máximo de la clave y del nombre de un precio (los de la tabla).
PRICE_CODE_MAX_CHARS = 40
PRICE_NAME_MAX_CHARS = 40
# Segundos de un minuto de cobro.
SECONDS_PER_MINUTE = 60
# Lo más que se puede pedir de una vez (el mismo tope de la pantalla,
# `MAX_CREDIT_REQUEST` en frontend/src/services/credits.ts).
MAX_CREDIT_REQUEST = 100_000
# Lo más que se le puede asignar a una persona (cabe de sobra en `integer`).
MAX_CREDIT_BALANCE = 1_000_000_000
# Largo máximo de la nota de una solicitud (`CREDIT_NOTE_MAX_CHARS`).
CREDIT_NOTE_MAX_CHARS = 120


class CreditRequestStatus(StrEnum):
    """Cómo va una solicitud de créditos."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class CreditRequest:
    """Una solicitud de créditos de una persona.

    Attributes:
        request_id: Id de la solicitud.
        user_id: Quién la pidió.
        display_name: Su nombre (para la lista de los superusuarios).
        amount: Cuántos pidió.
        note: Para qué (vacía si no dijo).
        status: Pendiente, aprobada o rechazada.
        created_at: Cuándo la pidió.
        decided_at: Cuándo se aprobó o rechazó (``None`` si sigue pendiente).
    """

    request_id: int
    user_id: int
    display_name: str
    amount: int
    note: str
    status: CreditRequestStatus
    created_at: datetime
    decided_at: datetime | None


@dataclass(frozen=True, slots=True)
class CreditPrice:
    """Un precio de la tabla de créditos.

    Attributes:
        code: Su clave (``audio_minute``).
        name: Cómo se llama en la pantalla («Minuto de audio»).
        cost: Créditos por cada minuto empezado (0 = gratis).
    """

    code: str
    name: str
    cost: int


class InsufficientCreditsError(ConflictError):
    """La persona no tiene créditos para este audio (responde 409)."""

    code = "insufficient_credits"


class CreditRequestClosedError(ConflictError):
    """La solicitud ya se aprobó o rechazó (o no existe)."""

    code = "credit_request_closed"


class InvalidCreditRequestError(InvalidRequestError):
    """La cantidad pedida no sirve."""

    code = "invalid_credit_request"


class InvalidCreditBalanceError(InvalidRequestError):
    """El saldo que se quiere asignar no sirve."""

    code = "invalid_credit_balance"


class InvalidCreditPriceError(InvalidRequestError):
    """El precio no sirve."""

    code = "invalid_credit_price"


def is_unlimited(user: AuthUser) -> bool:
    """Si la persona no gasta créditos (los superusuarios)."""
    return user.is_superuser


def check_request(amount: int, note: str) -> str:
    """Revisa una solicitud y devuelve la nota limpia.

    Args:
        amount: Cuántos créditos pide.
        note: Para qué (opcional).

    Returns:
        La nota sin espacios de más y recortada a ``CREDIT_NOTE_MAX_CHARS``.

    Raises:
        InvalidCreditRequestError: Si la cantidad no es de 1 a ``MAX_CREDIT_REQUEST``.

    Example:
        >>> check_request(50, "  Caso 1  ")
        'Caso 1'
    """
    if amount < 1 or amount > MAX_CREDIT_REQUEST:
        raise InvalidCreditRequestError(f"Pide entre 1 y {MAX_CREDIT_REQUEST:,} créditos.")
    return note.strip()[:CREDIT_NOTE_MAX_CHARS]


def check_balance(balance: int) -> int:
    """Revisa un saldo que asigna un superusuario.

    Raises:
        InvalidCreditBalanceError: Si no es un entero de 0 a ``MAX_CREDIT_BALANCE``.
    """
    if balance < 0 or balance > MAX_CREDIT_BALANCE:
        raise InvalidCreditBalanceError("Escribe un número entero de 0 o más.")
    return balance


def check_top_up(amount: int) -> int:
    """Revisa una recarga que hace un superusuario.

    Raises:
        InvalidCreditBalanceError: Si no es de 1 a ``MAX_CREDIT_REQUEST``.
    """
    if amount < 1 or amount > MAX_CREDIT_REQUEST:
        raise InvalidCreditBalanceError(f"Recarga entre 1 y {MAX_CREDIT_REQUEST:,} créditos.")
    return amount


def check_cost(cost: int) -> int:
    """Revisa el precio de un minuto.

    Raises:
        InvalidCreditPriceError: Si no es un entero de 0 a ``MAX_MINUTE_COST``.
    """
    if cost < 0 or cost > MAX_MINUTE_COST:
        raise InvalidCreditPriceError(
            f"El precio va de 0 a {MAX_MINUTE_COST:,} créditos por minuto."
        )
    return cost


def billable_minutes(duration_seconds: float) -> int:
    """Los minutos que se cobran de un audio: cada minuto empezado cuenta.

    Example:
        >>> billable_minutes(61)
        2
        >>> billable_minutes(0.4)
        1
    """
    return max(1, math.ceil(duration_seconds / SECONDS_PER_MINUTE))


def cost_of(prices: Mapping[str, int], duration_seconds: float) -> int:
    """Lo que cuesta transcribir un audio de esa duración.

    Args:
        prices: El precio de cada clave (``audio_minute``).
        duration_seconds: Lo que dura el audio.

    Returns:
        Los créditos: los minutos cobrables por el precio del minuto
        (``CREDITS_PER_MINUTE`` si no hay precio guardado).
    """
    return billable_minutes(duration_seconds) * prices.get(AUDIO_MINUTE, CREDITS_PER_MINUTE)


def check_enough(balance: int, cost: int, reserved: Iterable[int] = ()) -> None:
    """Revisa que alcancen los créditos para este audio.

    Args:
        balance: Los que tiene la persona.
        cost: Lo que cuesta este audio.
        reserved: Lo que costarán sus audios que siguen en cola (aún sin
            cobrar): también se apartan.

    Raises:
        InsufficientCreditsError: Si no alcanzan.
    """
    held = sum(reserved)
    if balance >= held + cost:
        return
    if balance <= 0:
        raise InsufficientCreditsError(
            "Te quedaste sin créditos: pide más en «Mis créditos» para seguir transcribiendo."
        )
    if held:
        raise InsufficientCreditsError(
            f"No te alcanzan los créditos: te quedan {balance}, {held} ya están apartados "
            f"para tus audios en cola y este cuesta {cost}."
        )
    raise InsufficientCreditsError(
        f"No te alcanzan los créditos: te quedan {balance} y este audio cuesta {cost}."
    )
