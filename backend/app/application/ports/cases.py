"""Puerto de las carpetas de casos (F7, ADR-0003).

``CaseStorePort`` guarda y lee las carpetas a nombre de la persona de la
petición. La persona sale del contexto de la petición (``access_scope``), no
de un parámetro: la seguridad por filas de la migración 0006 deja leer las
propias (y todas al superusuario) y cambiar **solo las propias**. Cada cambio
se guarda con su registro de auditoría en la misma transacción.

El trayecto de un número son **todas** las consultas que hizo la dueña de la
carpeta dentro de un periodo (Benji, 04/12/2026); ya no se ligan consultas a
mano y la tabla ``case_lookups`` ya no se lee ni se escribe. También busca en
el historial **propio** los números para el desplegable de «Agregar número»,
y guarda qué números deja prendidos cada persona en el mapa de cada
carpeta (``CaseView``, migración 0011): esa vista es **de quien pide**,
también en las carpetas ajenas que ve el superusuario.

No hace: no decide reglas (``domain/cases.py``) ni crea las búsquedas
automáticas del seguimiento (``ManageAutomaticLookups``).
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.cases import CaseDraft, CaseStatus, CaseView, TrackPoint

# El periodo ya pasado a instantes en UTC: desde (inclusive) y hasta
# (exclusive); ``None`` es sin límite de ese lado (``TrackPeriod.window``).
Window = tuple[datetime | None, datetime | None]


@dataclass(frozen=True, slots=True)
class CaseFollow:
    """El seguimiento automático de un número de la carpeta (una búsqueda F6).

    Attributes:
        automatic_lookup_id: La búsqueda automática.
        times: Sus horas (minutos del día).
        ends_on_iso: Su último día, ``AAAA-MM-DD``.
        is_active: Si sigue prendida (y sin borrar).
    """

    automatic_lookup_id: int
    times: tuple[int, ...]
    ends_on_iso: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class CaseNumber:
    """Un número dentro de una carpeta.

    Attributes:
        query: Sus 10 dígitos.
        label: Etiqueta libre («Sospechoso 1»).
        added_at: Cuándo entró a la carpeta (solo informa: el trayecto ya no
            depende de esta fecha).
        geos: Cuántas geolocalizaciones tiene: sus consultas **con
            coordenadas** hechas por la dueña de la carpeta, de todo el
            historial y sin las canceladas.
        first_at: La primera de esas geolocalizaciones, si hay.
        last_at: La más reciente, si hay.
        follow: Su seguimiento automático, si se creó desde la carpeta.
    """

    query: str
    label: str
    added_at: datetime
    geos: int
    first_at: datetime | None
    last_at: datetime | None
    follow: CaseFollow | None


@dataclass(frozen=True, slots=True)
class TrackPoints:
    """Las consultas de un número dentro de un periodo, ya recortadas.

    Attributes:
        points: De la más vieja a la más nueva; a lo más
            ``MAX_TRACK_POINTS`` (las más recientes del periodo).
        truncated: Si en el periodo había más de ``MAX_TRACK_POINTS``.
    """

    points: tuple[TrackPoint, ...]
    truncated: bool


@dataclass(frozen=True, slots=True)
class HistoryNumber:
    """Un número del historial propio que empieza con lo que se escribió.

    Attributes:
        query: Sus 10 dígitos.
        lookups: Cuántas consultas suyas hay (sin las canceladas).
        located: Cuántas de ellas traen coordenadas.
        last_at: La más reciente.
        in_case: Si ya está en la carpeta.
    """

    query: str
    lookups: int
    located: int
    last_at: datetime
    in_case: bool


@dataclass(frozen=True, slots=True)
class CaseSummary:
    """Una carpeta en la lista.

    Attributes:
        case_id: Su id.
        own: Si es de quien pide (la única persona que la cambia).
        owner_username: Quién la creó; solo lo ve el superusuario (``users``
            no la lee nadie más), ``None`` para los demás.
        owner_name: Su nombre para mostrar, con la misma regla.
        draft: Nombre, notas y estado.
        created_at: Cuándo se creó.
        updated_at: Último cambio.
        closed_at: Cuándo se cerró (``None`` si está abierta).
        numbers: Los números que tiene (solo los dígitos).
    """

    case_id: int
    own: bool
    owner_username: str | None
    owner_name: str | None
    draft: CaseDraft
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    numbers: tuple[str, ...]

    @property
    def status(self) -> CaseStatus:
        """Abierta o cerrada."""
        return self.draft.status


@dataclass(frozen=True, slots=True)
class CaseDetail:
    """Una carpeta abierta: la de la lista y sus números con detalle.

    Attributes:
        summary: Lo de la lista.
        numbers: Sus números, del más reciente al más viejo.
    """

    summary: CaseSummary
    numbers: tuple[CaseNumber, ...]


class CaseStorePort(Protocol):
    """Las carpetas de casos, vistas por quien pide."""

    async def list_cases(self) -> list[CaseSummary]:
        """Las que puede ver, de la más reciente a la más vieja (sin borradas)."""
        ...

    async def get_case(self, case_id: int) -> CaseDetail | None:
        """Una que puede ver, o ``None`` si no existe o no puede verla."""
        ...

    async def create_case(self, draft: CaseDraft, audit: AuditEntry) -> int:
        """Guarda una nueva de quien pide.

        Returns:
            Su id.
        """
        ...

    async def update_case(self, case_id: int, draft: CaseDraft, audit: AuditEntry) -> bool:
        """Cambia nombre, notas o estado de una propia.

        Returns:
            ``False`` si no existe o no es suya.
        """
        ...

    async def delete_case(self, case_id: int, audit: AuditEntry) -> bool:
        """La marca como borrada (``deleted_at``); sus consultas no se tocan.

        Returns:
            ``False`` si no existe o no es suya.
        """
        ...

    async def add_number(self, case_id: int, query: str, label: str, audit: AuditEntry) -> bool:
        """Agrega un número a una propia (si ya estaba, cambia su etiqueta).

        No liga consultas: el trayecto del número toma todas las que hizo la
        dueña de la carpeta (``track``).

        Args:
            case_id: La carpeta.
            query: Los 10 dígitos.
            label: Su etiqueta (vacía = la deja como estaba si ya existía).
            audit: Su registro de auditoría.

        Returns:
            ``False`` si la carpeta no existe o no es suya.
        """
        ...

    async def remove_number(self, case_id: int, query: str, audit: AuditEntry) -> bool:
        """Quita un número de una propia (sus consultas siguen en el historial).

        Returns:
            ``False`` si la carpeta no es suya o el número no estaba.
        """
        ...

    async def set_label(self, case_id: int, query: str, label: str, audit: AuditEntry) -> bool:
        """Cambia la etiqueta de un número de una propia (con su auditoría).

        Args:
            case_id: La carpeta.
            query: Los 10 dígitos.
            label: La etiqueta nueva, ya revisada (vacía = sin etiqueta).
            audit: Su registro de auditoría.

        Returns:
            ``False`` si la carpeta no es suya o el número no está.
        """
        ...

    async def set_follow(
        self, case_id: int, query: str, automatic_lookup_id: int, audit: AuditEntry
    ) -> bool:
        """Anota la búsqueda automática que sigue a un número de una propia (con su auditoría).

        Returns:
            ``False`` si la carpeta no es suya o el número no está.
        """
        ...

    async def track(self, case_id: int, query: str, window: Window) -> TrackPoints | None:
        """Las consultas del número dentro del periodo, de la más vieja a la más nueva.

        Son **todas** las que hizo la dueña de la carpeta con ese número
        (nunca las de otra persona), sin las canceladas, con ``created_at``
        desde el inicio del periodo (inclusive) hasta su fin (exclusive). A
        lo más ``MAX_TRACK_POINTS``: las más recientes del periodo.

        Args:
            case_id: La carpeta.
            query: Los 10 dígitos.
            window: El periodo en UTC (``TrackPeriod.window``).

        Returns:
            Los puntos y si se recortaron, o ``None`` si no puede ver la
            carpeta o el número no está en ella.
        """
        ...

    async def history_numbers(
        self, case_id: int, prefix: str, limit: int, *, located: bool | None = None
    ) -> list[HistoryNumber]:
        """Los números del historial **propio** que empiezan con ``prefix``.

        Solo las consultas de quien pide (las que su carpeta mostrará), sin
        las canceladas; del consultado más recientemente al más viejo.

        Args:
            case_id: La carpeta (para decir cuáles ya están en ella).
            prefix: Los primeros dígitos (de 2 a 10).
            limit: Cuántos a lo más.
            located: ``True``: solo los que tienen alguna consulta con
                coordenadas; ``False``: alguna sin ellas; ``None``: todos. Las
                cuentas de cada número siguen siendo de todas sus consultas.
        """
        ...

    async def get_view(self, case_id: int) -> CaseView | None:
        """Los números que quien pide dejó prendidos en el mapa de la carpeta.

        Solo los que siguen en la carpeta, en su orden (del más reciente al
        más viejo). Una vista vacía es «nunca se guardó».

        Returns:
            La vista de quien pide, o ``None`` si no puede ver la carpeta.
        """
        ...

    async def save_view(self, case_id: int, view: CaseView) -> CaseView | None:
        """Reemplaza la vista de quien pide en una carpeta que puede ver.

        También en las ajenas (superusuario): la vista es suya, no cambia la
        carpeta ni la de la dueña. Los números que no están en la carpeta se
        ignoran. No deja registro en la bitácora: no cambia nada del caso.

        Args:
            case_id: La carpeta.
            view: Los prendidos y el principal, ya revisados.

        Returns:
            La vista como quedó guardada (``get_view``), o ``None`` si no
            puede ver la carpeta.
        """
        ...
