"""Endpoints ``/api/v1/cases``: carpetas de casos (F3).

- ``GET    /cases``: las que veo (propias, compartidas conmigo y, si soy
  superusuario, todas); ``?mine=true`` solo las propias;
- ``POST   /cases``: crear una;
- ``GET    /cases/people``: con quién puedo compartir (id y nombre);
- ``GET    /cases/{id}``: una carpeta;
- ``PATCH  /cases/{id}``: cambiar nombre, notas o estado (solo la dueña);
- ``PUT    /cases/{id}/shares``: con quién se comparte (la lista completa);
- ``DELETE /cases/{id}``: borrarla (sus audios se quedan, sueltos).

Los audios de una carpeta se piden a ``GET /audios?caseId=…``.

Los nombres van en camelCase, como espera ``frontend/src/services/cases.ts``.

No hace: no aplica las reglas (``ManageCases``).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.api.auth import CurrentUser, client_ip
from app.api.errors import error_responses
from app.application.use_cases.cases import ManageCases
from app.domain.cases import MAX_NAME_CHARS, MAX_NOTES_CHARS, MAX_SHARES, Case, CaseStatus, Person

CaseId = Annotated[int, Path(ge=1)]
_MAX_ID = 2**63 - 1


def _no_store(response: Response) -> None:
    # Nombres y notas de investigaciones: que nadie en medio los guarde.
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/cases",
    tags=["carpetas"],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED),
    dependencies=[Depends(_no_store)],
)


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class PersonOut(_CamelModel):
    """Alguien del equipo."""

    id: int
    display_name: str

    @classmethod
    def of(cls, person: Person) -> "PersonOut":
        """Del dominio a la respuesta."""
        return cls(id=person.id, display_name=person.display_name)


class CaseValuationOut(_CamelModel):
    """Cuántos audios hay de cada valoración (F9)."""

    high: int
    medium: int
    low: int
    none: int
    pending: int


class CaseTopicOut(_CamelModel):
    """El tema que sale en más audios de la carpeta (F9)."""

    name: str
    color: str


class CaseOut(_CamelModel):
    """Una carpeta."""

    id: int
    user_id: int
    owner_name: str
    mine: bool
    name: str
    notes: str
    status: CaseStatus
    audio_count: int
    shared_with: list[PersonOut]
    created_at: datetime
    updated_at: datetime
    valuation: CaseValuationOut
    duration_seconds: float
    top_topic: CaseTopicOut | None

    @classmethod
    def of(cls, case: Case, user_id: int) -> "CaseOut":
        """Del dominio a la respuesta."""
        return cls(
            id=case.id,
            user_id=case.user_id,
            owner_name=case.owner_name,
            mine=case.user_id == user_id,
            name=case.name,
            notes=case.notes,
            status=case.status,
            audio_count=case.audio_count,
            shared_with=[PersonOut.of(p) for p in case.shared_with],
            created_at=case.created_at,
            updated_at=case.updated_at,
            valuation=CaseValuationOut(
                high=case.valuation.high,
                medium=case.valuation.medium,
                low=case.valuation.low,
                none=case.valuation.none,
                pending=case.valuation.pending,
            ),
            duration_seconds=case.duration_seconds,
            top_topic=(
                CaseTopicOut(name=case.top_topic.name, color=case.top_topic.color)
                if case.top_topic
                else None
            ),
        )


class CasesOut(_CamelModel):
    """La lista de carpetas."""

    items: list[CaseOut]


class PeopleOut(_CamelModel):
    """Con quién se puede compartir."""

    items: list[PersonOut]


# Topes de entrada holgados: el dominio limpia y da el mensaje en español.
class CaseIn(_CamelModel):
    """Una carpeta nueva."""

    name: str = Field(max_length=MAX_NAME_CHARS * 4)
    notes: str = Field(default="", max_length=MAX_NOTES_CHARS * 2)


class CaseUpdateIn(CaseIn):
    """Los datos de una carpeta, completos."""

    status: CaseStatus = CaseStatus.OPEN


class SharesIn(_CamelModel):
    """Con quién se comparte (la lista completa; vacía = con nadie)."""

    user_ids: list[Annotated[int, Field(ge=1, le=_MAX_ID)]] = Field(max_length=MAX_SHARES * 2)


def get_cases(request: Request) -> ManageCases:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    manage: ManageCases = request.app.state.cases
    return manage


Manage = Annotated[ManageCases, Depends(get_cases)]


@router.get("", response_model=CasesOut, summary="Las carpetas que veo")
async def list_cases(user: CurrentUser, manage: Manage, mine: bool = False) -> CasesOut:
    """Propias, compartidas conmigo y, si soy superusuario, todas."""
    cases = await manage.find(user, mine=mine)
    return CasesOut(items=[CaseOut.of(case, user.user_id) for case in cases])


@router.post(
    "",
    response_model=CaseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una carpeta",
)
async def create_case(body: CaseIn, request: Request, user: CurrentUser, manage: Manage) -> CaseOut:
    """Abierta y sin compartir (queda en la bitácora)."""
    case = await manage.create(user, body.name, body.notes, client_ip(request))
    return CaseOut.of(case, user.user_id)


@router.get("/people", response_model=PeopleOut, summary="Con quién puedo compartir")
async def share_candidates(user: CurrentUser, manage: Manage) -> PeopleOut:
    """Las demás personas activas: solo id y nombre."""
    return PeopleOut(items=[PersonOut.of(p) for p in await manage.people(user)])


@router.get(
    "/{case_id}",
    response_model=CaseOut,
    summary="Una carpeta",
    responses=error_responses(status.HTTP_404_NOT_FOUND),
)
async def get_case(case_id: CaseId, user: CurrentUser, manage: Manage) -> CaseOut:
    """Con cuántos audios tiene y con quién se comparte."""
    return CaseOut.of(await manage.get(user, case_id), user.user_id)


@router.patch(
    "/{case_id}",
    response_model=CaseOut,
    summary="Cambiar una carpeta",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
)
async def update_case(
    case_id: CaseId, body: CaseUpdateIn, request: Request, user: CurrentUser, manage: Manage
) -> CaseOut:
    """Nombre, notas y estado (solo la dueña)."""
    case = await manage.update(
        user, case_id, body.name, body.notes, body.status, ip=client_ip(request)
    )
    return CaseOut.of(case, user.user_id)


@router.put(
    "/{case_id}/shares",
    response_model=CaseOut,
    summary="Compartir una carpeta",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
)
async def share_case(
    case_id: CaseId, body: SharesIn, request: Request, user: CurrentUser, manage: Manage
) -> CaseOut:
    """Quienes estén en la lista la ven con sus audios; los demás dejan de verla."""
    case = await manage.share(user, case_id, body.user_ids, client_ip(request))
    return CaseOut.of(case, user.user_id)


@router.delete(
    "/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una carpeta",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
)
async def delete_case(
    case_id: CaseId, request: Request, user: CurrentUser, manage: Manage
) -> Response:
    """Sus audios no se borran: quedan sueltos."""
    await manage.delete(user, case_id, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
