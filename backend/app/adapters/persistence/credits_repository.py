"""Saldos, solicitudes y precios de créditos en PostgreSQL (ADR-0010).

Las tablas son de las migraciones 0013 (saldos y solicitudes) y 0014
(precios por compañía).

Implementa ``CreditsPort``:

- el **saldo** y el **cobro** van dentro de ``as_system``: el cobro de una
  búsqueda automática no corre a nombre de nadie, y la API los lee para
  quien pide (``ManageCredits`` ya sabe de quién). El cobro es un solo
  ``UPDATE`` que nunca baja de 0, así que dos consultas que terminan a la vez
  no se pisan;
- **las solicitudes propias** se leen y se crean con el contexto de la
  petición: la base solo deja ver las suyas y crear pendientes a su nombre;
- **decidir, ver todo, asignar o recargar saldos y poner precios** corre
  con el contexto del superusuario (``app_privileged()``). Si alguien más
  llegara aquí saltándose el caso de uso, la base no lo dejaría;
- **los precios** se leen dentro de ``as_system`` (los lee cualquiera, y la
  revisión de una búsqueda automática no corre a nombre de nadie).

Cada cambio deja su registro en ``audit_log`` en la misma transacción.

No hace: no decide quién puede qué (``ManageCredits``).
"""

import json

from sqlalchemy import RowMapping, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.persistence.access_scope import as_system
from app.application.audit import AuditEntry
from app.application.ports.credits import PersonCredits
from app.domain.credits import (
    CONNECTED_CODES,
    DUPLICATE_COMPANY,
    MAX_CREDIT_BALANCE,
    CompanyPrice,
    CreditPriceConflictError,
    CreditRequest,
    CreditRequestClosedError,
    CreditRequestStatus,
    InvalidCreditBalanceError,
)
from app.domain.errors import NotFoundError

ENTITY_REQUEST = "credit_requests"
ENTITY_BALANCE = "user_credits"
ENTITY_PRICE = "credit_prices"

_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)

_BALANCE = text("SELECT balance FROM user_credits WHERE user_id = :user_id")

# Sin fila no hay nada que descontar (saldo 0); GREATEST: nunca baja de 0.
_CHARGE = text(
    """
    UPDATE user_credits
    SET balance = GREATEST(balance - :amount, 0), updated_at = now()
    WHERE user_id = :user_id
    RETURNING balance
    """
)

_COLUMNS = """
    r.id, r.user_id, coalesce(u.display_name, '') AS display_name, r.amount, r.note,
    r.status, r.created_at, r.decided_at
"""

# LEFT JOIN: una persona normal no lee ``users`` (seguridad por filas); el
# nombre lo pone el caso de uso.
_OWN = text(
    f"""
    SELECT {_COLUMNS}
    FROM credit_requests r
    LEFT JOIN users u ON u.id = r.user_id
    WHERE r.user_id = :user_id
    ORDER BY r.id DESC
    LIMIT :n
    """  # noqa: S608 — _COLUMNS es texto fijo de este módulo
)

_ALL = text(
    f"""
    SELECT {_COLUMNS}
    FROM credit_requests r
    LEFT JOIN users u ON u.id = r.user_id
    ORDER BY (r.status = 'pending') DESC, r.id DESC
    LIMIT :n
    """  # noqa: S608 — _COLUMNS es texto fijo de este módulo
)

_INSERT = text(
    """
    INSERT INTO credit_requests (user_id, amount, note)
    VALUES (:user_id, :amount, :note)
    RETURNING id
    """
)

_ONE = text(
    f"""
    SELECT {_COLUMNS}
    FROM credit_requests r
    LEFT JOIN users u ON u.id = r.user_id
    WHERE r.id = :id
    """  # noqa: S608 — _COLUMNS es texto fijo de este módulo
)

# Solo si sigue pendiente: dos superusuarios que deciden a la vez no la
# aprueban dos veces.
_DECIDE = text(
    """
    UPDATE credit_requests
    SET status = :status, decided_at = now(), decided_by = :decided_by
    WHERE id = :id AND status = 'pending'
    RETURNING user_id, amount
    """
)

_ADD = text(
    """
    INSERT INTO user_credits (user_id, balance) VALUES (:user_id, :amount)
    ON CONFLICT (user_id)
    DO UPDATE SET balance = user_credits.balance + EXCLUDED.balance, updated_at = now()
    """
)

_SET = text(
    """
    INSERT INTO user_credits (user_id, balance) VALUES (:user_id, :balance)
    ON CONFLICT (user_id) DO UPDATE SET balance = EXCLUDED.balance, updated_at = now()
    """
)

_PEOPLE = text(
    """
    SELECT u.id, u.role, c.balance
    FROM users u
    LEFT JOIN user_credits c ON c.user_id = u.id
    WHERE u.deleted_at IS NULL
    ORDER BY u.id
    """
)

_PERSON = text("SELECT role FROM users WHERE id = :user_id AND deleted_at IS NULL")

# Por nombre; las conectadas se ponen primero al leer (``prices``).
_PRICES = text("SELECT code, name, cost FROM credit_prices ORDER BY lower(name)")

_PRICE = text("SELECT code, name, cost FROM credit_prices WHERE code = :code")

_ADD_PRICE = text("INSERT INTO credit_prices (code, name, cost) VALUES (:code, :name, :cost)")

# RETURNING: si la base no deja cambiarla (no es superusuario), no regresa
# nada y se trata como que no existe.
_SET_PRICE = text(
    """
    UPDATE credit_prices SET cost = :cost, updated_at = now()
    WHERE code = :code
    RETURNING code
    """
)

_REMOVE_PRICE = text("DELETE FROM credit_prices WHERE code = :code RETURNING name")


def _price_of(row: RowMapping) -> CompanyPrice:
    return CompanyPrice(
        code=row["code"],
        name=row["name"],
        cost=row["cost"],
        connected=row["code"] in CONNECTED_CODES,
    )


def _request_of(row: RowMapping) -> CreditRequest:
    return CreditRequest(
        request_id=row["id"],
        user_id=row["user_id"],
        display_name=row["display_name"],
        amount=row["amount"],
        note=row["note"],
        status=CreditRequestStatus(row["status"]),
        created_at=row["created_at"],
        decided_at=row["decided_at"],
    )


async def _audit(
    conn: AsyncConnection, audit: AuditEntry, entity_type: str, entity_id: int | str
) -> None:
    await conn.execute(
        _AUDIT,
        {
            "user_id": audit.actor.user_id,
            "action": audit.action,
            "entity_type": entity_type,
            "entity_id": str(entity_id),
            "payload": json.dumps(dict(audit.payload), ensure_ascii=False, default=str),
            "ip": audit.actor.ip,
        },
    )


class PostgresCredits:
    """Saldos y solicitudes de créditos.

    Args:
        engine: Engine de la API (``create_api_engine``).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def balance(self, user_id: int) -> int:
        """El saldo de una persona (0 si nunca tuvo)."""
        with as_system():
            async with self._engine.begin() as conn:
                found = await conn.scalar(_BALANCE, {"user_id": user_id})
        return int(found or 0)

    async def charge(self, user_id: int, amount: int) -> int:
        """Descuenta sin bajar de 0 y devuelve lo que queda."""
        with as_system():
            async with self._engine.begin() as conn:
                left = await conn.scalar(_CHARGE, {"user_id": user_id, "amount": amount})
        return int(left or 0)

    async def requests_of(self, user_id: int, limit: int) -> list[CreditRequest]:
        """Las solicitudes de la persona, de la más nueva a la más vieja."""
        async with self._engine.begin() as conn:
            rows = (await conn.execute(_OWN, {"user_id": user_id, "n": limit})).mappings()
            return [_request_of(row) for row in rows]

    async def add_request(
        self, user_id: int, amount: int, note: str, audit: AuditEntry
    ) -> CreditRequest:
        """Guarda una solicitud pendiente con su auditoría."""
        async with self._engine.begin() as conn:
            request_id = await conn.scalar(
                _INSERT, {"user_id": user_id, "amount": amount, "note": note}
            )
            await _audit(conn, audit, ENTITY_REQUEST, request_id)
            row = (await conn.execute(_ONE, {"id": request_id})).mappings().one()
            return _request_of(row)

    async def all_requests(self, limit: int) -> list[CreditRequest]:
        """Todas: pendientes primero, luego de la más nueva a la más vieja."""
        async with self._engine.begin() as conn:
            rows = (await conn.execute(_ALL, {"n": limit})).mappings()
            return [_request_of(row) for row in rows]

    async def decide(
        self, request_id: int, approve: bool, decided_by: int, audit: AuditEntry
    ) -> CreditRequest:
        """Aprueba (suma al saldo) o rechaza una solicitud pendiente."""
        status = CreditRequestStatus.APPROVED if approve else CreditRequestStatus.REJECTED
        async with self._engine.begin() as conn:
            decided = (
                (
                    await conn.execute(
                        _DECIDE,
                        {"id": request_id, "status": status.value, "decided_by": decided_by},
                    )
                )
                .mappings()
                .one_or_none()
            )
            if decided is None:
                raise CreditRequestClosedError("Esa solicitud ya se aprobó o rechazó.")
            if approve:
                await conn.execute(
                    _ADD, {"user_id": decided["user_id"], "amount": decided["amount"]}
                )
            await _audit(conn, audit, ENTITY_REQUEST, request_id)
            row = (await conn.execute(_ONE, {"id": request_id})).mappings().one()
            return _request_of(row)

    async def people(self) -> list[PersonCredits]:
        """El saldo de cada persona activa (``None`` para los superusuarios)."""
        async with self._engine.begin() as conn:
            rows = (await conn.execute(_PEOPLE)).mappings()
            return [
                PersonCredits(
                    user_id=row["id"],
                    balance=None if row["role"] == "superuser" else int(row["balance"] or 0),
                )
                for row in rows
            ]

    async def set_balance(self, user_id: int, balance: int, audit: AuditEntry) -> PersonCredits:
        """Deja a una persona con ese saldo, con su auditoría (antes y después)."""
        async with self._engine.begin() as conn:
            before = await _balance_to_change(conn, user_id)
            await conn.execute(_SET, {"user_id": user_id, "balance": balance})
            payload = {**audit.payload, "before": before, "after": balance}
            await _audit(
                conn, AuditEntry(audit.actor, audit.action, payload), ENTITY_BALANCE, user_id
            )
        return PersonCredits(user_id=user_id, balance=balance)

    async def top_up(self, user_id: int, amount: int, audit: AuditEntry) -> PersonCredits:
        """Le suma créditos a una persona, con su auditoría (antes y después)."""
        async with self._engine.begin() as conn:
            before = await _balance_to_change(conn, user_id)
            after = before + amount
            if after > MAX_CREDIT_BALANCE:
                raise InvalidCreditBalanceError(
                    f"Con esa recarga pasaría del tope de {MAX_CREDIT_BALANCE:,} créditos."
                )
            await conn.execute(_SET, {"user_id": user_id, "balance": after})
            payload = {**audit.payload, "before": before, "after": after}
            await _audit(
                conn, AuditEntry(audit.actor, audit.action, payload), ENTITY_BALANCE, user_id
            )
        return PersonCredits(user_id=user_id, balance=after)

    async def prices(self) -> list[CompanyPrice]:
        """El precio de cada compañía: las conectadas primero, luego por nombre."""
        with as_system():
            async with self._engine.begin() as conn:
                rows = (await conn.execute(_PRICES)).mappings()
                found = [_price_of(row) for row in rows]
        # Estable: dentro de cada grupo sigue el orden por nombre.
        return sorted(found, key=lambda price: not price.connected)

    async def add_price(self, price: CompanyPrice, audit: AuditEntry) -> CompanyPrice:
        """Da de alta una compañía con su precio y su auditoría."""
        try:
            async with self._engine.begin() as conn:
                await conn.execute(
                    _ADD_PRICE, {"code": price.code, "name": price.name, "cost": price.cost}
                )
                await _audit(conn, audit, ENTITY_PRICE, price.code)
        except IntegrityError as error:
            # La clave o el nombre (sin importar mayúsculas) ya existen.
            raise CreditPriceConflictError(DUPLICATE_COMPANY) from error
        return price

    async def set_price(self, code: str, cost: int, audit: AuditEntry) -> CompanyPrice:
        """Cambia el precio de una compañía, con su auditoría (antes y después)."""
        async with self._engine.begin() as conn:
            before = (await conn.execute(_PRICE, {"code": code})).mappings().one_or_none()
            changed = await conn.scalar(_SET_PRICE, {"code": code, "cost": cost})
            if before is None or changed is None:
                raise NotFoundError("Esa compañía no existe.")
            payload = {
                **audit.payload,
                "name": before["name"],
                "before": before["cost"],
                "after": cost,
            }
            await _audit(conn, AuditEntry(audit.actor, audit.action, payload), ENTITY_PRICE, code)
            return CompanyPrice(code, before["name"], cost, connected=code in CONNECTED_CODES)

    async def remove_price(self, code: str, audit: AuditEntry) -> None:
        """Quita una compañía, con su auditoría."""
        async with self._engine.begin() as conn:
            name = await conn.scalar(_REMOVE_PRICE, {"code": code})
            if name is None:
                raise NotFoundError("Esa compañía no existe.")
            payload = {**audit.payload, "name": name}
            await _audit(conn, AuditEntry(audit.actor, audit.action, payload), ENTITY_PRICE, code)


async def _balance_to_change(conn: AsyncConnection, user_id: int) -> int:
    """El saldo de una persona a la que se le va a cambiar (no superusuario).

    Raises:
        NotFoundError: Si no existe o está dada de baja.
        InvalidCreditBalanceError: Si es superusuario (no lleva saldo).
    """
    role = await conn.scalar(_PERSON, {"user_id": user_id})
    if role is None:
        raise NotFoundError("Esa persona no existe o ya se dio de baja.")
    if role == "superuser":
        raise InvalidCreditBalanceError(
            "Los superusuarios tienen créditos ilimitados; no llevan saldo."
        )
    return int(await conn.scalar(_BALANCE, {"user_id": user_id}) or 0)
