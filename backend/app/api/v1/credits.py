"""Endpoints ``/api/v1/credits``: créditos de consulta (ADR-0010).

- ``GET  /credits/me``: mi saldo (``unlimited`` si soy superusuario) y mis
  solicitudes;
- ``POST /credits/requests``: pedir más créditos;
- ``GET  /credits/prices``: lo que cuesta una consulta en cada compañía
  (cualquier persona: la pantalla lo dice antes de confirmar);
- solo superusuarios: ``GET /credits/requests`` (todas, pendientes primero),
  ``POST /credits/requests/{id}/approve`` y ``/reject``,
  ``GET /credits/users`` (el saldo de cada persona),
  ``PUT /credits/users/{id}`` (ajustar un saldo),
  ``POST /credits/users/{id}/top-up`` (recargar: sumar créditos),
  ``POST /credits/prices`` (agregar una compañía con su precio),
  ``PUT /credits/prices/{code}`` (cambiar un precio) y
  ``DELETE /credits/prices/{code}`` (quitar una compañía sin conectar).

Los nombres van en camelCase, como espera ``frontend/src/services/credits.ts``.
Las cantidades se revisan en el dominio para que el error lleve su código
(``invalid_credit_request``, ``invalid_credit_balance``).

No hace: no aplica las reglas (``ManageCredits``).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.api.auth import CurrentUser, SuperUser, client_ip
from app.api.errors import error_responses
from app.application.ports.credits import PersonCredits
from app.application.use_cases.credits import ManageCredits
from app.domain.credits import (
    COMPANY_CODE_MAX_CHARS,
    CompanyPrice,
    CreditRequest,
    CreditRequestStatus,
)


def _no_store(response: Response) -> None:
    # Saldos y notas de cada persona: que ningún intermediario los guarde.
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/credits",
    tags=["créditos"],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED),
    dependencies=[Depends(_no_store)],
)

# Tope de lo que llega antes de limpiar la nota (el dominio la recorta a 120).
_MAX_NOTE_INPUT = 500
# Las cantidades se revisan en el dominio; aquí solo se evita un número
# que no cabe en la base antes de llegar allá.
_MAX_INPUT = 2**31 - 1

# Lo que llega como nombre antes de limpiarlo (el dominio lo corta a 40).
_MAX_NAME_INPUT = 200

RequestId = Annotated[int, Path(ge=1)]
UserId = Annotated[int, Path(ge=1)]
PriceCode = Annotated[str, Path(pattern=r"^[a-z0-9_]+$", max_length=COMPANY_CODE_MAX_CHARS)]


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class CreditRequestOut(_CamelModel):
    """Una solicitud de créditos."""

    id: int
    user_id: int
    display_name: str
    amount: int
    note: str
    status: CreditRequestStatus
    created_at: datetime
    decided_at: datetime | None

    @classmethod
    def of(cls, item: CreditRequest) -> "CreditRequestOut":
        """Desde el dominio."""
        return cls(
            id=item.request_id,
            user_id=item.user_id,
            display_name=item.display_name,
            amount=item.amount,
            note=item.note,
            status=item.status,
            created_at=item.created_at,
            decided_at=item.decided_at,
        )


class MyCreditsOut(_CamelModel):
    """Mi saldo y mis solicitudes."""

    balance: int | None = Field(description="Los que me quedan; null si son ilimitados.")
    unlimited: bool = Field(description="Si soy superusuario (no gasto créditos).")
    requests: list[CreditRequestOut]


class CreditRequestIn(_CamelModel):
    """Pedir más créditos."""

    amount: int = Field(ge=-_MAX_INPUT, le=_MAX_INPUT, description="De 1 a 100 000.")
    note: str = Field(default="", max_length=_MAX_NOTE_INPUT, description="Para qué (opcional).")


class CreditRequestsOut(_CamelModel):
    """Todas las solicitudes."""

    items: list[CreditRequestOut]


class UserCreditsOut(_CamelModel):
    """Los créditos de una persona."""

    user_id: int
    balance: int | None = Field(description="null si son ilimitados (superusuario).")

    @classmethod
    def of(cls, person: PersonCredits) -> "UserCreditsOut":
        """Desde el puerto."""
        return cls(user_id=person.user_id, balance=person.balance)


class UserCreditsListOut(_CamelModel):
    """El saldo de cada persona."""

    items: list[UserCreditsOut]


class BalanceIn(_CamelModel):
    """El saldo que se le deja a una persona."""

    balance: int = Field(ge=-_MAX_INPUT, le=_MAX_INPUT, description="Entero de 0 o más.")


class TopUpIn(_CamelModel):
    """Cuántos créditos se le suman a una persona."""

    amount: int = Field(ge=-_MAX_INPUT, le=_MAX_INPUT, description="De 1 a 100 000.")


class PriceOut(_CamelModel):
    """Lo que cuesta una consulta en una compañía."""

    code: str = Field(description="Clave: fuente_a (Telcel), fuente_b (Altán) o la de una nueva.")
    name: str
    cost: int = Field(description="Créditos por consulta respondida.")
    connected: bool = Field(description="Si el servicio interno ya la consulta.")

    @classmethod
    def of(cls, price: CompanyPrice) -> "PriceOut":
        """Desde el dominio."""
        return cls(code=price.code, name=price.name, cost=price.cost, connected=price.connected)


class PricesOut(_CamelModel):
    """El precio de cada compañía (las conectadas primero)."""

    items: list[PriceOut]


class NewPriceIn(_CamelModel):
    """Una compañía nueva con su precio."""

    name: str = Field(max_length=_MAX_NAME_INPUT, description="Hasta 40 caracteres («AT&T»).")
    cost: int = Field(ge=-_MAX_INPUT, le=_MAX_INPUT, description="De 0 a 1 000 créditos.")


class PriceIn(_CamelModel):
    """El precio nuevo de una compañía."""

    cost: int = Field(ge=-_MAX_INPUT, le=_MAX_INPUT, description="De 0 a 1 000 créditos.")


def get_credits(request: Request) -> ManageCredits:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    manage: ManageCredits = request.app.state.credits
    return manage


Manage = Annotated[ManageCredits, Depends(get_credits)]


@router.get("/prices", response_model=PricesOut, summary="Lo que cuesta cada compañía")
async def credit_prices(user: CurrentUser, manage: Manage) -> PricesOut:
    """Las conectadas (Telcel, Altán) primero y luego las demás por nombre."""
    return PricesOut(items=[PriceOut.of(price) for price in await manage.prices()])


@router.post(
    "/prices",
    response_model=PriceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una compañía (superusuarios)",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_409_CONFLICT, status.HTTP_422_UNPROCESSABLE_CONTENT
    ),
)
async def add_credit_price(
    body: NewPriceIn, request: Request, user: SuperUser, manage: Manage
) -> PriceOut:
    """Queda «sin conectar» hasta que el servicio interno la consulte."""
    price = await manage.add_price(user, body.name, body.cost, client_ip(request))
    return PriceOut.of(price)


@router.put(
    "/prices/{code}",
    response_model=PriceOut,
    summary="Cambiar el precio de una compañía (superusuarios)",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_422_UNPROCESSABLE_CONTENT
    ),
)
async def set_credit_price(
    code: PriceCode, body: PriceIn, request: Request, user: SuperUser, manage: Manage
) -> PriceOut:
    """Vale para las consultas que se cobren desde ahora (queda en la bitácora)."""
    price = await manage.set_price(user, code, body.cost, client_ip(request))
    return PriceOut.of(price)


@router.delete(
    "/prices/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Quitar una compañía sin conectar (superusuarios)",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def remove_credit_price(
    code: PriceCode, request: Request, user: SuperUser, manage: Manage
) -> Response:
    """Telcel y Altán no se quitan: se consultan todos los días."""
    await manage.remove_price(user, code, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MyCreditsOut, summary="Mis créditos")
async def my_credits(user: CurrentUser, manage: Manage) -> MyCreditsOut:
    """Mi saldo y mis solicitudes, de la más nueva a la más vieja."""
    mine = await manage.mine(user)
    return MyCreditsOut(
        balance=mine.balance,
        unlimited=mine.balance is None,
        requests=[CreditRequestOut.of(item) for item in mine.requests],
    )


@router.post(
    "/requests",
    response_model=CreditRequestOut,
    status_code=status.HTTP_201_CREATED,
    summary="Pedir más créditos",
    responses=error_responses(status.HTTP_422_UNPROCESSABLE_CONTENT),
)
async def ask_credits(
    body: CreditRequestIn, request: Request, user: CurrentUser, manage: Manage
) -> CreditRequestOut:
    """Queda pendiente hasta que un superusuario la apruebe o rechace."""
    created = await manage.ask(user, body.amount, body.note, client_ip(request))
    return CreditRequestOut.of(created)


@router.get(
    "/requests",
    response_model=CreditRequestsOut,
    summary="Todas las solicitudes (superusuarios)",
    responses=error_responses(status.HTTP_403_FORBIDDEN),
)
async def all_credit_requests(user: SuperUser, manage: Manage) -> CreditRequestsOut:
    """Las pendientes primero; luego de la más nueva a la más vieja."""
    items = await manage.all_requests(user)
    return CreditRequestsOut(items=[CreditRequestOut.of(item) for item in items])


@router.post(
    "/requests/{request_id}/approve",
    response_model=CreditRequestOut,
    summary="Aprobar una solicitud (superusuarios)",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_409_CONFLICT),
)
async def approve_credit_request(
    request_id: RequestId, request: Request, user: SuperUser, manage: Manage
) -> CreditRequestOut:
    """Suma los créditos pedidos al saldo de la persona."""
    decided = await manage.decide(user, request_id, approve=True, ip=client_ip(request))
    return CreditRequestOut.of(decided)


@router.post(
    "/requests/{request_id}/reject",
    response_model=CreditRequestOut,
    summary="Rechazar una solicitud (superusuarios)",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_409_CONFLICT),
)
async def reject_credit_request(
    request_id: RequestId, request: Request, user: SuperUser, manage: Manage
) -> CreditRequestOut:
    """La cierra sin sumar nada."""
    decided = await manage.decide(user, request_id, approve=False, ip=client_ip(request))
    return CreditRequestOut.of(decided)


@router.get(
    "/users",
    response_model=UserCreditsListOut,
    summary="El saldo de cada persona (superusuarios)",
    responses=error_responses(status.HTTP_403_FORBIDDEN),
)
async def user_credits(user: SuperUser, manage: Manage) -> UserCreditsListOut:
    """Las personas activas; los superusuarios con saldo null (ilimitados)."""
    people = await manage.people(user)
    return UserCreditsListOut(items=[UserCreditsOut.of(person) for person in people])


@router.put(
    "/users/{user_id}",
    response_model=UserCreditsOut,
    summary="Asignar el saldo de una persona (superusuarios)",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN,
        status.HTTP_404_NOT_FOUND,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
    ),
)
async def set_user_credits(
    user_id: UserId, body: BalanceIn, request: Request, user: SuperUser, manage: Manage
) -> UserCreditsOut:
    """La deja con exactamente ese saldo (queda en la bitácora: antes y después)."""
    person = await manage.set_balance(user, user_id, body.balance, client_ip(request))
    return UserCreditsOut.of(person)


@router.post(
    "/users/{user_id}/top-up",
    response_model=UserCreditsOut,
    summary="Recargar créditos a una persona (superusuarios)",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN,
        status.HTTP_404_NOT_FOUND,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
    ),
)
async def top_up_user_credits(
    user_id: UserId, body: TopUpIn, request: Request, user: SuperUser, manage: Manage
) -> UserCreditsOut:
    """Le suma esos créditos a su saldo (queda en la bitácora: antes y después)."""
    person = await manage.top_up(user, user_id, body.amount, client_ip(request))
    return UserCreditsOut.of(person)
