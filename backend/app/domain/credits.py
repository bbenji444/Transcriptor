"""Créditos de consulta (ADR-0010; Benji, 07/12/2026).

Lo que decidió Benji:

- cada consulta que **respondió la compañía** (con o sin ubicación, o «no
  está») gasta lo que cueste **esa compañía**; un error de la compañía o una
  consulta cancelada no gastan;
- el precio de cada compañía lo ponen los superusuarios en «Accesos →
  Créditos» (Benji, 07/12/2026: «editar cuánto cuesta cada consulta… añadir
  nuevas compañías por si en el futuro yo quiero tener AT&T»). Empieza en 1
  para Telcel y Altán. Una compañía agregada queda «sin conectar» hasta que
  el servicio interno la tenga: su precio se guarda pero nadie la consulta;
- los superusuarios tienen créditos **ilimitados**;
- una persona nueva empieza en **0**: un superusuario le asigna los créditos;
- para tener más, la persona **pide** una cantidad y un superusuario la
  aprueba (se le suman) o la rechaza; el pago es por fuera;
- sin créditos no se consulta: Localizar lo rechaza antes de preguntar a la
  compañía y una búsqueda automática se salta la corrida y avisa.

Aquí solo van las reglas y los datos; no conoce la base ni HTTP.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.domain.access import AuthUser
from app.domain.errors import ConflictError, InvalidRequestError
from app.domain.lookup import LookupSource

# Lo que cuesta una consulta si su compañía no tiene precio guardado (Benji:
# «cada consulta es igual a un crédito»; también es el precio de arranque).
CREDITS_PER_LOOKUP = 1
# Lo más que puede costar una consulta (un tope para no dejar a alguien sin
# saldo por un cero de más al escribir el precio).
MAX_LOOKUP_COST = 1_000
# Largo máximo del nombre de una compañía («Telcel», «AT&T», «Movistar»).
COMPANY_NAME_MAX_CHARS = 40
# Largo máximo de la clave que sale del nombre («att», «movistar»).
COMPANY_CODE_MAX_CHARS = 40
# Las compañías que el servicio interno ya sabe consultar (las demás se
# pueden dar de alta con precio, pero quedan «sin conectar»).
CONNECTED_CODES = frozenset(source.value for source in LookupSource)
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
class CompanyPrice:
    """Lo que cuesta consultar en una compañía.

    Attributes:
        code: Su clave (``fuente_a`` para Telcel, ``att`` para una nueva).
        name: Cómo se llama en la pantalla.
        cost: Créditos por consulta respondida (0 = gratis).
        connected: Si el servicio interno ya la sabe consultar.
    """

    code: str
    name: str
    cost: int
    connected: bool


class InsufficientCreditsError(ConflictError):
    """La persona no tiene créditos para esta consulta (responde 409).

    No es un error de la compañía: el reloj de las automáticas la deja como
    corrida fallida con este mensaje (y lo avisa), no como error de fuente.
    """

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
    """El precio o el nombre de una compañía no sirven."""

    code = "invalid_credit_price"


# Sin repetir lo escrito: «at&t» choca con «AT&T» sin importar mayúsculas.
DUPLICATE_COMPANY = "Ya hay una compañía con ese nombre."


class CreditPriceConflictError(ConflictError):
    """Ya hay una compañía con ese nombre, o es una conectada (no se quita)."""

    code = "credit_price_conflict"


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
    """Revisa el precio de una compañía.

    Raises:
        InvalidCreditPriceError: Si no es un entero de 0 a ``MAX_LOOKUP_COST``.
    """
    if cost < 0 or cost > MAX_LOOKUP_COST:
        raise InvalidCreditPriceError(
            f"El precio va de 0 a {MAX_LOOKUP_COST:,} créditos por consulta."
        )
    return cost


def check_company_name(name: str) -> str:
    """Limpia el nombre de una compañía nueva.

    Raises:
        InvalidCreditPriceError: Si queda vacío o es demasiado largo.
    """
    clean = " ".join(name.split())
    if not clean or len(clean) > COMPANY_NAME_MAX_CHARS:
        raise InvalidCreditPriceError(
            f"Escribe el nombre de la compañía (hasta {COMPANY_NAME_MAX_CHARS} caracteres)."
        )
    return clean


def company_code(name: str) -> str:
    """La clave de una compañía nueva, sacada de su nombre.

    Sin acentos ni signos, en minúsculas y con ``_`` entre palabras.

    Raises:
        InvalidCreditPriceError: Si el nombre no tiene letras ni números.

    Example:
        >>> company_code("AT&T")
        'att'
        >>> company_code("Movistar México")
        'movistar_mexico'
    """
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z0-9\s]", "", plain).split()
    code = "_".join(words)[:COMPANY_CODE_MAX_CHARS].strip("_")
    if not code:
        raise InvalidCreditPriceError("Escribe un nombre con letras o números.")
    return code


def cost_of(prices: Mapping[str, int], source: LookupSource | None) -> int:
    """Lo que cuesta una consulta a esa compañía.

    Args:
        prices: El precio de cada compañía por su clave.
        source: La compañía; ``None`` es el modo de las dos a la vez, que la
            pantalla ya no ofrece (Benji: «no se pueden consultar las 2 al
            mismo tiempo»): si llegara, cuesta lo de la más cara.

    Returns:
        Los créditos; ``CREDITS_PER_LOOKUP`` si la compañía no tiene precio.
    """
    if source is None:
        return max(cost_of(prices, each) for each in LookupSource)
    return prices.get(source.value, CREDITS_PER_LOOKUP)


def check_enough(balance: int, cost: int, reserved: Iterable[int] = ()) -> None:
    """Revisa que alcancen los créditos para esta consulta.

    Args:
        balance: Los que tiene la persona.
        cost: Lo que cuesta esta consulta.
        reserved: Lo que costarán las suyas que siguen en curso (aún sin
            cobrar): también se apartan.

    Raises:
        InsufficientCreditsError: Si no alcanzan.
    """
    held = sum(reserved)
    if balance >= held + cost:
        return
    if balance <= 0:
        raise InsufficientCreditsError(
            "Te quedaste sin créditos: pide más en «Mis créditos» para seguir consultando."
        )
    if held:
        raise InsufficientCreditsError(
            f"No te alcanzan los créditos: te quedan {balance}, {held} ya están apartados "
            f"para tus consultas en curso y esta cuesta {cost}."
        )
    raise InsufficientCreditsError(
        f"No te alcanzan los créditos: te quedan {balance} y esta consulta cuesta {cost}."
    )
