"""Créditos de transcripción: ver, pedir, aprobar, recargar, poner precio y cobrar.

(ADR-0005; viene del caso de uso del localizador, su ADR-0010.)

- Cada persona ve su saldo, sus solicitudes y lo que cuesta un minuto de
  audio, y pide más.
- Un superusuario ve todas las solicitudes, las aprueba (se suman al saldo)
  o rechaza, recarga o ajusta el saldo de cualquier persona, y pone el
  precio del minuto.
- La subida de audios pregunta si alcanzan (``check``) y el trabajador cobra
  cada audio que se transcribió bien (``charge``).

Los superusuarios no gastan: tienen créditos ilimitados.

No hace: no conoce HTTP ni la base.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.application.audit import Actor, AuditEntry
from app.application.ports.credits import CreditsPort, PersonCredits
from app.application.use_cases.access import require_superuser
from app.domain.access import AuthUser
from app.domain.credits import (
    CreditPrice,
    CreditRequest,
    check_balance,
    check_cost,
    check_enough,
    check_request,
    check_top_up,
    cost_of,
    is_unlimited,
)

logger = logging.getLogger(__name__)

ACTION_REQUESTED = "credit.requested"
ACTION_APPROVED = "credit.approved"
ACTION_REJECTED = "credit.rejected"
ACTION_BALANCE_SET = "credit.balance_set"
ACTION_TOPPED_UP = "credit.topped_up"
ACTION_PRICE_CHANGED = "credit.price_changed"
# Las solicitudes que se muestran: de sobra para una persona o para revisar.
REQUESTS_SHOWN = 200


@dataclass(frozen=True, slots=True)
class MyCredits:
    """Lo que ve una persona en «Mis créditos».

    Attributes:
        balance: Su saldo, o ``None`` si es superusuario (ilimitados).
        requests: Sus solicitudes, de la más nueva a la más vieja.
    """

    balance: int | None
    requests: list[CreditRequest]


class ManageCredits:
    """Saldos y solicitudes de créditos.

    Args:
        store: Dónde viven los saldos y las solicitudes.
    """

    def __init__(self, store: CreditsPort) -> None:
        self._store = store

    async def mine(self, user: AuthUser) -> MyCredits:
        """El saldo y las solicitudes de la persona."""
        balance = None if is_unlimited(user) else await self._store.balance(user.user_id)
        requests = await self._store.requests_of(user.user_id, REQUESTS_SHOWN)
        # Una persona normal no lee ``users``: su nombre lo sabemos nosotros.
        named = [replace(item, display_name=user.display_name) for item in requests]
        return MyCredits(balance=balance, requests=named)

    async def ask(
        self, user: AuthUser, amount: int, note: str, ip: str | None = None
    ) -> CreditRequest:
        """Pide más créditos (queda pendiente hasta que un superusuario decida).

        Raises:
            InvalidCreditRequestError: Si la cantidad no sirve.
        """
        clean = check_request(amount, note)
        audit = AuditEntry(
            Actor(user.username, ip), ACTION_REQUESTED, {"amount": amount, "note": clean}
        )
        created = await self._store.add_request(user.user_id, amount, clean, audit)
        return replace(created, display_name=user.display_name)

    async def all_requests(self, user: AuthUser) -> list[CreditRequest]:
        """Todas las solicitudes, pendientes primero (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
        """
        require_superuser(user)
        return await self._store.all_requests(REQUESTS_SHOWN)

    async def decide(
        self, user: AuthUser, request_id: int, approve: bool, ip: str | None = None
    ) -> CreditRequest:
        """Aprueba o rechaza una solicitud pendiente (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
            CreditRequestClosedError: Si no existe o ya se decidió.
        """
        require_superuser(user)
        action = ACTION_APPROVED if approve else ACTION_REJECTED
        audit = AuditEntry(Actor(user.username, ip), action, {"request_id": request_id})
        return await self._store.decide(request_id, approve, user.user_id, audit)

    async def people(self, user: AuthUser) -> list[PersonCredits]:
        """El saldo de cada persona activa (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
        """
        require_superuser(user)
        return await self._store.people()

    async def set_balance(
        self, user: AuthUser, user_id: int, balance: int, ip: str | None = None
    ) -> PersonCredits:
        """Deja a una persona con ese saldo (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
            InvalidCreditBalanceError: Si el saldo no sirve o la persona es
                superusuario.
            NotFoundError: Si la persona no existe.
        """
        require_superuser(user)
        audit = AuditEntry(Actor(user.username, ip), ACTION_BALANCE_SET, {})
        return await self._store.set_balance(user_id, check_balance(balance), audit)

    async def top_up(
        self, user: AuthUser, user_id: int, amount: int, ip: str | None = None
    ) -> PersonCredits:
        """Le suma créditos a una persona (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
            InvalidCreditBalanceError: Si la cantidad no sirve, la persona es
                superusuario o pasaría del tope.
            NotFoundError: Si la persona no existe.
        """
        require_superuser(user)
        audit = AuditEntry(Actor(user.username, ip), ACTION_TOPPED_UP, {"amount": amount})
        return await self._store.top_up(user_id, check_top_up(amount), audit)

    async def prices(self) -> list[CreditPrice]:
        """Los precios (hoy, solo el del minuto de audio).

        Lo ve cualquier persona: la pantalla dice cuánto costará un audio
        antes de subirlo.
        """
        return await self._store.prices()

    async def set_price(
        self, user: AuthUser, code: str, cost: int, ip: str | None = None
    ) -> CreditPrice:
        """Cambia lo que cuesta un minuto de audio (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
            InvalidCreditPriceError: Si el precio no sirve.
            NotFoundError: Si el precio no existe.
        """
        require_superuser(user)
        audit = AuditEntry(Actor(user.username, ip), ACTION_PRICE_CHANGED, {})
        return await self._store.set_price(code, check_cost(cost), audit)

    async def quote(self, duration_seconds: float) -> int:
        """Lo que costará un audio de esa duración con el precio de hoy."""
        return cost_of(await self._costs(), duration_seconds)

    async def check(self, user: AuthUser, cost: int, reserved: Sequence[int] = ()) -> None:
        """Revisa, sin cobrar, que alcancen los créditos para este audio.

        Args:
            user: Quién sube el audio.
            cost: Lo que cuesta este audio (``quote``).
            reserved: Lo que costarán sus audios que siguen en cola.

        Raises:
            InsufficientCreditsError: Si no alcanzan.
        """
        if is_unlimited(user):
            return
        check_enough(await self._store.balance(user.user_id), cost, reserved)

    async def charge(self, user_id: int, is_superuser: bool, cost: int) -> None:
        """Cobra un audio transcrito (nada si es superusuario o cuesta 0)."""
        if is_superuser or cost == 0:
            return
        left = await self._store.charge(user_id, cost)
        # Solo ids y números de créditos, nunca el nombre del audio.
        logger.info("Crédito cobrado", extra={"user_id": user_id, "cost": cost, "left": left})

    async def _costs(self) -> dict[str, int]:
        return {price.code: price.cost for price in await self._store.prices()}


class NoCredits:
    """Sin créditos que cuidar: todo alcanza, todo es gratis y nada se cobra.

    Lo usan las pruebas y las herramientas de consola.
    """

    async def quote(self, duration_seconds: float) -> int:
        """Gratis."""
        return 0

    async def check(self, user: AuthUser, cost: int, reserved: Sequence[int] = ()) -> None:
        """Siempre alcanza."""

    async def charge(self, user_id: int, is_superuser: bool, cost: int) -> None:
        """No cobra."""


NO_CREDITS = NoCredits()
