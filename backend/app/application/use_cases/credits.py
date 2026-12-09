"""Créditos de consulta: ver, pedir, aprobar, recargar, poner precios y cobrar.

(ADR-0010.)

- Cada persona ve su saldo, sus solicitudes y lo que cuesta cada compañía,
  y pide más.
- Un superusuario ve todas las solicitudes, las aprueba (se suman al saldo)
  o rechaza, recarga o ajusta el saldo de cualquier persona, y pone el
  precio de cada compañía (también de las que se agreguen, como AT&T).
- ``RunLookup`` pregunta antes de consultar si alcanzan (``check``) y cobra
  lo que cueste la compañía por cada consulta que respondió (``charge``).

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
    CONNECTED_CODES,
    CompanyPrice,
    CreditPriceConflictError,
    CreditRequest,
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

logger = logging.getLogger(__name__)

ACTION_REQUESTED = "credit.requested"
ACTION_APPROVED = "credit.approved"
ACTION_REJECTED = "credit.rejected"
ACTION_BALANCE_SET = "credit.balance_set"
ACTION_TOPPED_UP = "credit.topped_up"
ACTION_PRICE_ADDED = "credit.price_added"
ACTION_PRICE_CHANGED = "credit.price_changed"
ACTION_PRICE_REMOVED = "credit.price_removed"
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

    async def prices(self) -> list[CompanyPrice]:
        """El precio de cada compañía, las conectadas primero.

        Lo ve cualquier persona: la pantalla lo dice antes de confirmar cada
        consulta.
        """
        return await self._store.prices()

    async def add_price(
        self, user: AuthUser, name: str, cost: int, ip: str | None = None
    ) -> CompanyPrice:
        """Da de alta una compañía con su precio (solo superusuarios).

        Queda «sin conectar» si el servicio interno aún no la consulta.

        Raises:
            ForbiddenError: Si no es superusuario.
            InvalidCreditPriceError: Si el nombre o el precio no sirven.
            CreditPriceConflictError: Si ya existe.
        """
        require_superuser(user)
        clean = check_company_name(name)
        code = company_code(clean)
        price = CompanyPrice(code, clean, check_cost(cost), connected=code in CONNECTED_CODES)
        audit = AuditEntry(
            Actor(user.username, ip), ACTION_PRICE_ADDED, {"name": clean, "cost": price.cost}
        )
        return await self._store.add_price(price, audit)

    async def set_price(
        self, user: AuthUser, code: str, cost: int, ip: str | None = None
    ) -> CompanyPrice:
        """Cambia lo que cuesta una compañía (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
            InvalidCreditPriceError: Si el precio no sirve.
            NotFoundError: Si la compañía no existe.
        """
        require_superuser(user)
        audit = AuditEntry(Actor(user.username, ip), ACTION_PRICE_CHANGED, {})
        return await self._store.set_price(code, check_cost(cost), audit)

    async def remove_price(self, user: AuthUser, code: str, ip: str | None = None) -> None:
        """Quita una compañía sin conectar (solo superusuarios).

        Raises:
            ForbiddenError: Si no es superusuario.
            CreditPriceConflictError: Si está conectada (Telcel, Altán): se
                consulta todos los días y siempre necesita precio.
            NotFoundError: Si no existe.
        """
        require_superuser(user)
        if code in CONNECTED_CODES:
            raise CreditPriceConflictError(
                "Esa compañía está conectada: se le puede cambiar el precio, pero no quitarla."
            )
        audit = AuditEntry(Actor(user.username, ip), ACTION_PRICE_REMOVED, {"code": code})
        await self._store.remove_price(code, audit)

    async def check(
        self,
        user: AuthUser,
        source: LookupSource | None,
        running: Sequence[LookupSource | None] = (),
    ) -> None:
        """Revisa, sin cobrar, que alcancen los créditos para esta consulta.

        Args:
            user: Quién consulta.
            source: La compañía de esta consulta.
            running: Las compañías de sus consultas en curso (aún sin cobrar).

        Raises:
            InsufficientCreditsError: Si no alcanzan.
        """
        if is_unlimited(user):
            return
        prices = await self._costs()
        check_enough(
            await self._store.balance(user.user_id),
            cost_of(prices, source),
            (cost_of(prices, each) for each in running),
        )

    async def charge(self, user: AuthUser, source: LookupSource | None) -> None:
        """Cobra lo que cueste la compañía (nada si es superusuario o es gratis)."""
        if is_unlimited(user):
            return
        cost = cost_of(await self._costs(), source)
        if cost == 0:
            return
        left = await self._store.charge(user.user_id, cost)
        # Solo ids y números de créditos, nunca el número consultado.
        logger.info("Crédito cobrado", extra={"user_id": user.user_id, "cost": cost, "left": left})

    async def _costs(self) -> dict[str, int]:
        return {price.code: price.cost for price in await self._store.prices()}


class NoCredits:
    """Sin créditos que cuidar: todo alcanza y nada se cobra.

    Es lo que usa ``RunLookup`` cuando no le pasan créditos (las pruebas de
    antes de los créditos y las herramientas de consola).
    """

    async def check(
        self,
        user: AuthUser,
        source: LookupSource | None,
        running: Sequence[LookupSource | None] = (),
    ) -> None:
        """Siempre alcanza."""

    async def charge(self, user: AuthUser, source: LookupSource | None) -> None:
        """No cobra."""


NO_CREDITS = NoCredits()
