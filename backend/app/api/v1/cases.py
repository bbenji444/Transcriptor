"""Carpetas de casos y trayectos: ``/api/v1/cases`` (F7, ADR-0003).

- ``GET``: las carpetas que ve quien pide (las propias; el superusuario, las
  de todos, solo para leer). Cada una dice si es propia (``own``).
- ``POST``: crea una abierta (201).
- ``GET /{id}``: una con sus números (cuántas geolocalizaciones tiene cada
  uno, ``geos``, la primera y la última, y su seguimiento automático).
- ``PUT /{id}``: cambia nombre, notas o estado (cerrar o volver a abrir).
- ``DELETE /{id}``: la borra (204); las consultas no se tocan.
- ``POST /{id}/numbers``: agrega un número con su etiqueta (Benji,
  04/12/2026: ya no se ligan consultas; la carpeta muestra todas las del
  número).
- ``POST /{id}/history/numbers``: los números del historial propio que
  empiezan con lo escrito (el desplegable de «Agregar número»), con el
  filtro ``located`` (con ubicación, sin ella o todos).
- ``PATCH /{id}/numbers``: cambia la etiqueta de un número («Editar»).
- ``POST /{id}/numbers/remove``: quita un número.
- ``POST /{id}/track``: el trayecto de un número (los puntos para la
  reproducción): todas sus consultas de la dueña de la carpeta entre
  ``fromDate`` y ``toDate`` (días de la Ciudad de México, los dos
  inclusive; ``null`` = sin límite), las 500 más recientes, y ``truncated``
  si había más.
- ``POST /{id}/follow``: seguimiento con el formulario de «Automáticas» (una búsqueda
  automática de la F6).
- ``GET /{id}/view`` y ``PUT /{id}/view``: los números que quien pide deja
  prendidos en el mapa de la carpeta y su principal (Benji, 05/12/2026).
  Son de cada persona (el superusuario guarda los suyos en las ajenas) y
  van en el cuerpo; guardar no cambia la carpeta ni va a la bitácora.

``POST /{id}/history/lookups`` (las consultas para ligar a mano) se quitó el
04/12/2026 junto con ``lookupId``, ``lookupIds``, ``linkAll`` e
``includeAll``.

El número va **siempre en el cuerpo**, nunca en la URL (especificación,
sección 8): por eso quitar un número o pedir su trayecto son POST. En la URL
solo va el id de la carpeta. Las respuestas no se guardan en ningún
intermediario (``no-store``). Cambiar una carpeta ajena: 403
``case_forbidden``; cambiar una cerrada: 409 ``case_closed``; inexistente o
invisible: 404 ``case_not_found``.

No hace: no aplica las reglas (``ManageCases``) ni consulta a las compañías.
"""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.api.auth import CurrentUser, client_ip
from app.api.errors import error_responses
from app.api.v1.automatic_lookups import AutomaticLookupIn, AutomaticLookupOut
from app.application.ports.cases import CaseDetail, CaseNumber, CaseSummary, HistoryNumber
from app.application.use_cases.cases import CaseForm, CaseTrack, ManageCases
from app.domain.cases import (
    MAX_LABEL_CHARS,
    MAX_NAME_CHARS,
    MAX_NOTES_CHARS,
    MAX_TRACK_POINTS,
    MAX_VIEW_NUMBERS,
    CaseStatus,
    CaseView,
    TrackPeriod,
    TrackPoint,
)
from app.domain.lookup import LookupSource, LookupStatus
from app.domain.schedule import format_time


def _no_store(response: Response) -> None:
    # Traen números y ubicaciones: que ningún intermediario guarde la respuesta.
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/cases",
    tags=["casos"],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED),
    dependencies=[Depends(_no_store)],
)

# Lo que llega antes de revisar las reglas: el número con espacios, guiones y
# +52 no pasa de 20 caracteres; nombre, notas y etiqueta con holgura para que
# el mensaje claro lo dé el dominio.
_MAX_QUERY_CHARS = 20
CaseId = Annotated[int, Path(ge=1)]
_ERRORS = error_responses(
    status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
)


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class CaseIn(_CamelModel):
    """Lo que manda la pantalla al crear o cambiar una carpeta."""

    name: str = Field(max_length=MAX_NAME_CHARS * 2, description="Nombre de la carpeta.")
    notes: str = Field(default="", max_length=MAX_NOTES_CHARS * 2, description="Notas libres.")
    status: CaseStatus = Field(default=CaseStatus.OPEN, description="open o closed.")

    def form(self) -> CaseForm:
        """Como lo pide el caso de uso."""
        return CaseForm(self.name, self.notes, self.status)


class NumberIn(_CamelModel):
    """Un número para agregar a la carpeta («Agregar número» o «Agregar a caso»)."""

    query: str = Field(max_length=_MAX_QUERY_CHARS, description="El número (10 dígitos).")
    label: str = Field(
        default="", max_length=MAX_LABEL_CHARS * 2, description="Etiqueta («Sospechoso 1»)."
    )


class HistoryNumbersIn(_CamelModel):
    """Lo que va escrito en «Agregar número» (en el cuerpo, nunca en la URL)."""

    prefix: str = Field(max_length=_MAX_QUERY_CHARS, description="Los primeros dígitos.")
    located: bool | None = Field(
        default=None,
        description=(
            "true: solo números con alguna consulta con coordenadas; false: con alguna "
            "sin ellas; null u omitido: todos."
        ),
    )


class NumberRef(_CamelModel):
    """Un número de la carpeta (en el cuerpo, nunca en la URL)."""

    query: str = Field(max_length=_MAX_QUERY_CHARS, description="El número (10 dígitos).")


# Los dos lados del periodo (el filtro de arriba del mapa y del reporte).
_FROM_DATE = "Desde este día (inclusive), en hora de la Ciudad de México; null = sin límite."
_TO_DATE = "Hasta este día (inclusive), en hora de la Ciudad de México; null = sin límite."


class TrackIn(NumberRef):
    """Qué trayecto se pide: el número y de qué día a qué día."""

    from_date: date | None = Field(default=None, description=_FROM_DATE)
    to_date: date | None = Field(default=None, description=_TO_DATE)

    def period(self) -> TrackPeriod:
        """El periodo revisado (``toDate`` antes que ``fromDate`` responde 422)."""
        return TrackPeriod(self.from_date, self.to_date)


class FollowIn(AutomaticLookupIn):
    """Seguimiento de un número de la carpeta: lo mismo que una búsqueda automática.

    La pantalla usa el formulario de «Automáticas» (horas fijas o cada X
    minutos, días, fechas, correos y nota). Sin nota, la búsqueda lleva
    «Caso: <nombre>»; siempre queda prendida (``isActive`` se ignora).
    """


class NumberLabelIn(NumberRef):
    """La etiqueta nueva de un número de la carpeta («Editar»)."""

    label: str = Field(
        max_length=MAX_LABEL_CHARS * 2, description="Etiqueta («Sospechoso 1»); vacía la quita."
    )


class CaseViewIn(_CamelModel):
    """Los números que quien pide deja prendidos en el mapa (en el cuerpo, nunca en la URL)."""

    shown: list[Annotated[str, Field(max_length=_MAX_QUERY_CHARS)]] = Field(
        default_factory=list,
        max_length=MAX_VIEW_NUMBERS * 2,
        description="Los números prendidos (10 dígitos); vacía = solo el principal.",
    )
    watching: str | None = Field(
        default=None,
        max_length=_MAX_QUERY_CHARS,
        description="El principal (el que sigue la cámara); null = el primero de la carpeta.",
    )


class CaseViewOut(_CamelModel):
    """Los números que quien pide dejó prendidos, como quedaron guardados."""

    shown: list[str] = Field(
        description=(
            "Los prendidos que siguen en la carpeta, del más reciente al más viejo; "
            "vacía = nunca se guardó (solo el principal)."
        )
    )
    watching: str | None = Field(description="El principal; null si no se guardó.")

    @classmethod
    def of(cls, view: CaseView) -> "CaseViewOut":
        """Desde el caso de uso."""
        return cls(shown=list(view.shown), watching=view.watching)


class CaseSummaryOut(_CamelModel):
    """Una carpeta en la lista."""

    id: int
    name: str
    notes: str
    status: CaseStatus
    own: bool = Field(description="Si es de quien pide (solo así se puede cambiar).")
    owner: str | None = Field(description="Quién la creó; solo lo ve el superusuario.")
    owner_name: str | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    numbers: list[str] = Field(description="Sus números (10 dígitos), del más reciente.")

    @classmethod
    def of(cls, summary: CaseSummary) -> "CaseSummaryOut":
        """Desde el caso de uso."""
        return cls(
            id=summary.case_id,
            name=summary.draft.name,
            notes=summary.draft.notes,
            status=summary.status,
            own=summary.own,
            owner=summary.owner_username,
            owner_name=summary.owner_name,
            created_at=summary.created_at,
            updated_at=summary.updated_at,
            closed_at=summary.closed_at,
            numbers=list(summary.numbers),
        )


class FollowOut(_CamelModel):
    """El seguimiento automático de un número."""

    automatic_lookup_id: int
    times: list[str] = Field(description="Sus horas «HH:MM».")
    ends_on: str
    is_active: bool


class CaseNumberOut(_CamelModel):
    """Un número de la carpeta."""

    query: str
    label: str
    added_at: datetime = Field(description="Cuándo entró a la carpeta.")
    geos: int = Field(
        description=(
            "Cuántas geolocalizaciones tiene: consultas con coordenadas de la dueña de la "
            "carpeta, de todo su historial (sin las canceladas)."
        )
    )
    first_at: datetime | None = Field(description="Su primera geolocalización; null si no hay.")
    last_at: datetime | None = Field(description="Su geolocalización más reciente; null si no hay.")
    follow: FollowOut | None

    @classmethod
    def of(cls, number: CaseNumber) -> "CaseNumberOut":
        """Desde el caso de uso."""
        follow = number.follow
        return cls(
            query=number.query,
            label=number.label,
            added_at=number.added_at,
            geos=number.geos,
            first_at=number.first_at,
            last_at=number.last_at,
            follow=FollowOut(
                automatic_lookup_id=follow.automatic_lookup_id,
                times=[format_time(minutes) for minutes in follow.times],
                ends_on=follow.ends_on_iso,
                is_active=follow.is_active,
            )
            if follow
            else None,
        )


class CaseOut(CaseSummaryOut):
    """Una carpeta con el detalle de sus números."""

    entries: list[CaseNumberOut] = Field(description="Sus números con detalle.")

    @classmethod
    def of_detail(cls, detail: CaseDetail) -> "CaseOut":
        """Desde el caso de uso."""
        base = CaseSummaryOut.of(detail.summary)
        return cls(
            **base.model_dump(),
            entries=[CaseNumberOut.of(number) for number in detail.numbers],
        )


class CasesOut(_CamelModel):
    """Las carpetas que ve quien pide."""

    items: list[CaseSummaryOut]


class TrackPointOut(_CamelModel):
    """Un punto del trayecto."""

    lookup_id: int
    at: datetime = Field(description="Cuándo terminó la consulta (UTC).")
    source: LookupSource
    status: LookupStatus
    lat: float | None = Field(description="Latitud de la antena; null sin coordenadas.")
    lng: float | None
    radius_m: float | None = Field(description="Radio de cobertura en metros, si lo envió.")
    cell_id: str | None
    imei: str | None = Field(default=None, description="IMEI del equipo, si lo envió.")
    device_model: str | None = Field(
        default=None, description="Modelo que dijo la compañía, si lo envió."
    )
    automatic: bool = Field(description="Si la hizo una búsqueda automática.")

    @classmethod
    def of(cls, point: TrackPoint) -> "TrackPointOut":
        """Desde el dominio."""
        return cls(
            lookup_id=point.lookup_id,
            at=point.at,
            source=point.source,
            status=point.status,
            lat=point.lat,
            lng=point.lng,
            radius_m=point.radius_m,
            cell_id=point.cell_id,
            imei=point.imei,
            device_model=point.device_model,
            automatic=point.automatic,
        )


class TrackOut(_CamelModel):
    """El trayecto de un número dentro de la carpeta, en el periodo pedido."""

    query: str
    from_date: date | None = Field(description=_FROM_DATE)
    to_date: date | None = Field(description=_TO_DATE)
    truncated: bool = Field(
        description=(
            f"true si en el periodo había más de {MAX_TRACK_POINTS} consultas: van solo "
            "las más recientes."
        )
    )
    points: list[TrackPointOut] = Field(description="De la más vieja a la más nueva.")
    located: int = Field(description="Cuántos puntos tienen coordenadas.")
    distance_m: float = Field(description="Lo recorrido de antena en antena, en metros.")
    started_at: datetime | None
    ended_at: datetime | None
    average_kmh: float | None = Field(description="Velocidad media estimada.")

    @classmethod
    def of(cls, track: CaseTrack) -> "TrackOut":
        """Desde el caso de uso."""
        summary = track.summary
        return cls(
            query=track.query,
            from_date=track.period.from_date,
            to_date=track.period.to_date,
            truncated=track.truncated,
            points=[TrackPointOut.of(point) for point in track.points],
            located=summary.located,
            distance_m=summary.distance_m,
            started_at=summary.started_at,
            ended_at=summary.ended_at,
            average_kmh=summary.average_kmh,
        )


class HistoryNumberOut(_CamelModel):
    """Un número del historial propio para el desplegable de «Agregar número»."""

    query: str
    lookups: int = Field(description="Cuántas consultas suyas hay (sin las canceladas).")
    located: int = Field(description="Cuántas traen coordenadas.")
    last_at: datetime = Field(description="La más reciente (UTC).")
    in_case: bool = Field(description="Si ya está en la carpeta.")

    @classmethod
    def of(cls, number: HistoryNumber) -> "HistoryNumberOut":
        """Desde el caso de uso."""
        return cls(
            query=number.query,
            lookups=number.lookups,
            located=number.located,
            last_at=number.last_at,
            in_case=number.in_case,
        )


class HistoryNumbersOut(_CamelModel):
    """Los números que empiezan con lo escrito, del consultado más reciente."""

    items: list[HistoryNumberOut]


class FollowResultOut(_CamelModel):
    """La carpeta y la búsqueda automática que se creó."""

    case: CaseOut
    automatic: AutomaticLookupOut


def get_cases(request: Request) -> ManageCases:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    cases: ManageCases = request.app.state.cases
    return cases


Cases = Annotated[ManageCases, Depends(get_cases)]


@router.get("", response_model=CasesOut, summary="Mis carpetas de casos")
async def list_cases(_user: CurrentUser, cases: Cases) -> CasesOut:
    """Las propias primero y luego, para el superusuario, las de los demás."""
    return CasesOut(items=[CaseSummaryOut.of(item) for item in await cases.visible()])


@router.post(
    "",
    response_model=CaseOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una carpeta",
    responses=_ERRORS,
)
async def create_case(body: CaseIn, request: Request, user: CurrentUser, cases: Cases) -> CaseOut:
    """Crea una carpeta abierta de quien pide."""
    return CaseOut.of_detail(await cases.create(user, client_ip(request), body.form()))


@router.get("/{case_id}", response_model=CaseOut, summary="Una carpeta", responses=_ERRORS)
async def get_case(case_id: CaseId, _user: CurrentUser, cases: Cases) -> CaseOut:
    """Una carpeta con sus números."""
    return CaseOut.of_detail(await cases.get(case_id))


@router.put("/{case_id}", response_model=CaseOut, summary="Cambiar una carpeta", responses=_ERRORS)
async def update_case(
    case_id: CaseId, body: CaseIn, request: Request, user: CurrentUser, cases: Cases
) -> CaseOut:
    """Cambia nombre, notas o estado de una propia."""
    return CaseOut.of_detail(await cases.update(user, client_ip(request), case_id, body.form()))


@router.delete(
    "/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una carpeta",
    responses=_ERRORS,
)
async def delete_case(
    case_id: CaseId, request: Request, user: CurrentUser, cases: Cases
) -> Response:
    """La borra; las consultas siguen en el historial."""
    await cases.delete(user, client_ip(request), case_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{case_id}/numbers",
    response_model=CaseOut,
    summary="Agregar un número a la carpeta",
    responses=_ERRORS,
)
async def add_number(
    case_id: CaseId, body: NumberIn, request: Request, user: CurrentUser, cases: Cases
) -> CaseOut:
    """Agrega el número con su etiqueta; la carpeta muestra todas sus geolocalizaciones."""
    detail = await cases.add_number(user, client_ip(request), case_id, body.query, label=body.label)
    return CaseOut.of_detail(detail)


@router.post(
    "/{case_id}/history/numbers",
    response_model=HistoryNumbersOut,
    summary="Números de mi historial que empiezan así",
    responses=_ERRORS,
)
async def history_numbers(
    case_id: CaseId, body: HistoryNumbersIn, _user: CurrentUser, cases: Cases
) -> HistoryNumbersOut:
    """El desplegable de «Agregar número». Solo lee las consultas propias."""
    items = await cases.history_numbers(case_id, body.prefix, body.located)
    return HistoryNumbersOut(items=[HistoryNumberOut.of(item) for item in items])


@router.post(
    "/{case_id}/numbers/remove",
    response_model=CaseOut,
    summary="Quitar un número de la carpeta",
    responses=_ERRORS,
)
async def remove_number(
    case_id: CaseId, body: NumberRef, request: Request, user: CurrentUser, cases: Cases
) -> CaseOut:
    """Quita el número; sus consultas siguen en el historial."""
    return CaseOut.of_detail(
        await cases.remove_number(user, client_ip(request), case_id, body.query)
    )


@router.post(
    "/{case_id}/track",
    response_model=TrackOut,
    summary="El trayecto de un número",
    responses=_ERRORS,
)
async def track(case_id: CaseId, body: TrackIn, _user: CurrentUser, cases: Cases) -> TrackOut:
    """Los puntos de sus consultas en el periodo, de la más vieja a la más nueva. No cambia nada."""
    return TrackOut.of(await cases.track(case_id, body.query, body.period()))


@router.post(
    "/{case_id}/follow",
    response_model=FollowResultOut,
    status_code=status.HTTP_201_CREATED,
    summary="Seguir un número con una búsqueda automática",
    responses=_ERRORS,
)
async def follow(
    case_id: CaseId, body: FollowIn, request: Request, user: CurrentUser, cases: Cases
) -> FollowResultOut:
    """Crea su búsqueda automática (F6) y la anota en la carpeta."""
    detail, automatic = await cases.follow(user, client_ip(request), case_id, body.form())
    return FollowResultOut(
        case=CaseOut.of_detail(detail), automatic=AutomaticLookupOut.of(automatic)
    )


@router.patch(
    "/{case_id}/numbers",
    response_model=CaseOut,
    summary="Cambiar la etiqueta de un número de la carpeta",
    responses=_ERRORS,
)
async def rename_number(
    case_id: CaseId, body: NumberLabelIn, request: Request, user: CurrentUser, cases: Cases
) -> CaseOut:
    """La acción «Editar» de «Números del caso»; el número va en el cuerpo."""
    return CaseOut.of_detail(
        await cases.rename_number(user, client_ip(request), case_id, body.query, body.label)
    )


@router.get(
    "/{case_id}/view",
    response_model=CaseViewOut,
    summary="Mis números prendidos en el mapa de la carpeta",
    responses=_ERRORS,
)
async def get_view(case_id: CaseId, _user: CurrentUser, cases: Cases) -> CaseViewOut:
    """Los que quien pide dejó prendidos (Benji, 05/12/2026). No cambia nada."""
    return CaseViewOut.of(await cases.view(case_id))


@router.put(
    "/{case_id}/view",
    response_model=CaseViewOut,
    summary="Guardar mis números prendidos en el mapa de la carpeta",
    responses=_ERRORS,
)
async def save_view(
    case_id: CaseId, body: CaseViewIn, _user: CurrentUser, cases: Cases
) -> CaseViewOut:
    """Reemplaza la vista de quien pide; también en carpetas ajenas o cerradas."""
    return CaseViewOut.of(await cases.save_view(case_id, body.shown, body.watching))
