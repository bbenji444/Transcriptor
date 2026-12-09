"""Mis carpetas de casos: crearlas, llenarlas de números y ver sus trayectos (F7).

Benji, 01/12/2026: «lo que queremos es tener el rastreo de todo». Cada
persona maneja sus carpetas; el superusuario ve las de todos, pero solo para
leer (ADR-0003). Las reglas de nombre, notas, números y seguimiento son de
``domain/cases.py``; aquí se aplican con lo guardado y se deja cada cambio en
la bitácora de auditoría **sin el número completo** («55 •••• 0001»).

El seguimiento «cada X minutos» de un número se guarda como una búsqueda
automática de la F6 (``ManageAutomaticLookups``), con sus reglas (desde el
ADR-0009, desde, hasta y cada cuánto, sin topes); la carpeta solo recuerda
cuál es.

El trayecto de un número son **todas** sus geolocalizaciones (Benji,
04/12/2026: «el propio sistema va a cargar todas las geolocalizaciones que
tengamos de ese número… de qué rango a qué rango»): las consultas que hizo la
dueña de la carpeta dentro del periodo que se elige arriba del mapa
(``TrackPeriod``, días de la Ciudad de México). Ya no se ligan consultas a
mano: «Agregar número» solo guarda el número y su etiqueta, y su desplegable
busca en el historial **propio** los números que empiezan con lo escrito
(Benji, 02/12/2026: «que conforme yo voy escribiendo el número, me vaya
saliendo el dropdown»).
Leer el historial o un trayecto no se anota en la bitácora; agregar un número
sí, tapado.
Cada cambio a una carpeta deja un aviso de cambio con su id (ADR-0007), para
que las otras pestañas y los superusuarios la vean al día sin recargar.
Qué números deja prendidos cada persona en el mapa (``view``, Benji,
05/12/2026) es suyo y no cambia el caso: no va a la bitácora ni deja aviso.

No hace: no consulta a las compañías (eso lo hace el reloj de la F6 o la
persona) ni sabe de HTTP.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.application.audit import Actor, AuditEntry
from app.application.clock import MEXICO_CITY
from app.application.ports.cases import (
    CaseDetail,
    CaseStorePort,
    CaseSummary,
    HistoryNumber,
)
from app.application.ports.changes import ChangePublisherPort
from app.application.use_cases.automatic_lookups import (
    AutomaticLookupForm,
    AutomaticLookupView,
    ManageAutomaticLookups,
)
from app.application.use_cases.changes import NO_CHANGES
from app.domain.access import AuthUser
from app.domain.automatic_lookups import MAX_NOTE_CHARS, masked_phone
from app.domain.cases import (
    MAX_HISTORY_NUMBERS,
    CaseDraft,
    CaseStatus,
    CaseView,
    TrackPeriod,
    TrackPoint,
    TrackSummary,
    case_label,
    case_phone,
    history_prefix,
    summarize,
)
from app.domain.changes import Change, ChangeKind
from app.domain.errors import (
    CaseClosedError,
    CaseForbiddenError,
    CaseNotFoundError,
    CaseValidationError,
)

ACTION_CREATED = "case.created"
ACTION_UPDATED = "case.updated"
ACTION_CLOSED = "case.closed"
ACTION_REOPENED = "case.reopened"
ACTION_DELETED = "case.deleted"
ACTION_NUMBER_ADDED = "case.number_added"
ACTION_NUMBER_REMOVED = "case.number_removed"
ACTION_NUMBER_RENAMED = "case.number_renamed"
ACTION_FOLLOW_STARTED = "case.follow_started"
# La nota de la búsqueda automática dice de qué carpeta salió.
FOLLOW_NOTE_PREFIX = "Caso: "
_NOT_FOUND = "No existe esa carpeta."
_NOT_IN_CASE = "Ese número no está en la carpeta."
_READ_ONLY = "Solo quien creó la carpeta puede cambiarla; tú la ves para consultar."
_CLOSED = "La carpeta está cerrada: ábrela de nuevo para cambiar sus números."
_ALREADY_FOLLOWED = "Ese número ya tiene un seguimiento prendido: páusalo o bórralo antes."


@dataclass(frozen=True, slots=True)
class CaseForm:
    """Lo que manda la pantalla al crear o cambiar una carpeta, sin revisar."""

    name: str
    notes: str
    status: CaseStatus = CaseStatus.OPEN

    def validated(self) -> CaseDraft:
        """Las reglas de ``CaseDraft.validated``."""
        return CaseDraft.validated(self.name, self.notes, self.status)


@dataclass(frozen=True, slots=True)
class CaseTrack:
    """El trayecto de un número dentro de una carpeta, en un periodo.

    Attributes:
        query: El número.
        period: De qué día a qué día (sin límites: todo su historial).
        truncated: Si el periodo tenía más de ``MAX_TRACK_POINTS``
            consultas (van solo las más recientes).
        points: Sus puntos, del más viejo al más nuevo.
        summary: Distancia, puntos y horas.
    """

    query: str
    period: TrackPeriod
    truncated: bool
    points: tuple[TrackPoint, ...]
    summary: TrackSummary


def _payload(draft: CaseDraft) -> dict[str, object]:
    # Las notas pueden traer nombres o datos del caso: no van a la bitácora.
    return {"nombre": draft.name, "estado": draft.status.value}


def _update_action(before: CaseDraft, after: CaseDraft) -> str:
    if before.status is CaseStatus.OPEN and after.status is CaseStatus.CLOSED:
        return ACTION_CLOSED
    if before.status is CaseStatus.CLOSED and after.status is CaseStatus.OPEN:
        return ACTION_REOPENED
    return ACTION_UPDATED


def follow_note(case_name: str) -> str:
    """La nota de la búsqueda automática de un seguimiento («Caso: Robo 7»).

    Se recorta al largo de la nota de una búsqueda automática.
    """
    return f"{FOLLOW_NOTE_PREFIX}{case_name}"[:MAX_NOTE_CHARS].rstrip()


class ManageCases:
    """Las carpetas de casos de quien pide.

    Args:
        store: Dónde se guardan.
        automatic: Las búsquedas automáticas (para el seguimiento).
        changes: Dónde se deja el aviso de cada cambio (ADR-0007).
    """

    def __init__(
        self,
        store: CaseStorePort,
        automatic: ManageAutomaticLookups,
        changes: ChangePublisherPort = NO_CHANGES,
    ) -> None:
        self._store = store
        self._automatic = automatic
        self._changes = changes

    async def visible(self) -> list[CaseSummary]:
        """Las carpetas que puede ver quien pide: las suyas y, si es superusuario, todas.

        Quién ve qué lo decide la seguridad por filas; cada una dice si es
        suya (``own``), que es lo único que deja cambiarla.
        """
        return await self._store.list_cases()

    async def get(self, case_id: int) -> CaseDetail:
        """Una carpeta con sus números.

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
        """
        detail = await self._store.get_case(case_id)
        if detail is None:
            raise CaseNotFoundError(_NOT_FOUND)
        return detail

    async def create(self, user: AuthUser, ip: str | None, form: CaseForm) -> CaseDetail:
        """Crea una carpeta abierta.

        Raises:
            CaseValidationError: Si el nombre o las notas no cumplen.
        """
        # Una carpeta nueva siempre empieza abierta.
        draft = CaseDraft.validated(form.name, form.notes, CaseStatus.OPEN)
        audit = AuditEntry(Actor(user.username, ip), ACTION_CREATED, _payload(draft))
        case_id = await self._store.create_case(draft, audit)
        await self._changed(user, case_id)
        return await self.get(case_id)

    async def update(
        self, user: AuthUser, ip: str | None, case_id: int, form: CaseForm
    ) -> CaseDetail:
        """Cambia nombre, notas o estado (cerrar o volver a abrir) de una propia.

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
            CaseForbiddenError: Si la ve pero no es suya (superusuario).
            CaseValidationError: Si el nombre o las notas no cumplen.
        """
        draft = form.validated()
        before = (await self._own(case_id)).summary.draft
        audit = AuditEntry(
            Actor(user.username, ip),
            _update_action(before, draft),
            {"before": _payload(before), "after": _payload(draft)},
        )
        if not await self._store.update_case(case_id, draft, audit):
            raise CaseNotFoundError(_NOT_FOUND)
        await self._changed(user, case_id)
        return await self.get(case_id)

    async def delete(self, user: AuthUser, ip: str | None, case_id: int) -> None:
        """Borra una propia; las consultas siguen en el historial y la bitácora.

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
            CaseForbiddenError: Si no es suya.
        """
        await self._own(case_id)
        audit = AuditEntry(Actor(user.username, ip), ACTION_DELETED, {})
        if not await self._store.delete_case(case_id, audit):
            raise CaseNotFoundError(_NOT_FOUND)
        await self._changed(user, case_id)

    async def add_number(
        self, user: AuthUser, ip: str | None, case_id: int, query: str, *, label: str = ""
    ) -> CaseDetail:
        """Agrega un número a una carpeta propia y abierta.

        Es «Agregar número» de la carpeta y «Agregar a caso» del historial y
        de la ficha. Solo guarda el número y su etiqueta: desde ese momento
        la carpeta muestra todas sus geolocalizaciones (las de antes también).
        Si el número ya estaba, solo cambia su etiqueta (si se manda una).

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
            CaseForbiddenError: Si no es suya.
            CaseClosedError: Si está cerrada.
            CaseValidationError: Si el número o la etiqueta no cumplen.
        """
        clean = case_phone(query)
        clean_label = case_label(label)
        await self._open(case_id)
        # En la bitácora, el número tapado (CLAUDE.md §8).
        audit = AuditEntry(
            Actor(user.username, ip), ACTION_NUMBER_ADDED, {"numero": masked_phone(clean)}
        )
        if not await self._store.add_number(case_id, clean, clean_label, audit):
            raise CaseNotFoundError(_NOT_FOUND)
        await self._changed(user, case_id)
        return await self.get(case_id)

    async def history_numbers(
        self, case_id: int, prefix: str, located: bool | None = None
    ) -> list[HistoryNumber]:
        """Los números del historial propio que empiezan con lo que se escribió.

        Es el desplegable de «Agregar número»: solo las consultas de quien
        pide (las que su carpeta mostrará). No cambia nada.

        Args:
            case_id: La carpeta.
            prefix: Lo escrito (de 2 a 10 dígitos).
            located: ``True``: solo números con alguna consulta con
                coordenadas; ``False``: con alguna sin ellas; ``None``: todos.

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
            CaseForbiddenError: Si no es suya (solo quien la creó agrega).
            CaseValidationError: Si hay menos de 2 dígitos o más de 10.
        """
        clean = history_prefix(prefix)
        await self._own(case_id)
        return await self._store.history_numbers(
            case_id, clean, MAX_HISTORY_NUMBERS, located=located
        )

    async def remove_number(
        self, user: AuthUser, ip: str | None, case_id: int, query: str
    ) -> CaseDetail:
        """Quita un número de una carpeta propia y abierta.

        Su seguimiento automático, si tenía, sigue en «Automáticas» (se pausa
        o borra desde ahí).

        Raises:
            CaseNotFoundError: Si no existe, no puede verla o el número no estaba.
            CaseForbiddenError: Si no es suya.
            CaseClosedError: Si está cerrada.
        """
        clean = case_phone(query)
        await self._open(case_id)
        audit = AuditEntry(
            Actor(user.username, ip), ACTION_NUMBER_REMOVED, {"numero": masked_phone(clean)}
        )
        if not await self._store.remove_number(case_id, clean, audit):
            raise CaseNotFoundError(_NOT_IN_CASE)
        await self._changed(user, case_id)
        return await self.get(case_id)

    async def rename_number(
        self, user: AuthUser, ip: str | None, case_id: int, query: str, label: str
    ) -> CaseDetail:
        """Cambia la etiqueta de un número de una carpeta propia y abierta.

        Es la acción «Editar» de «Números del caso» (Benji, 04/12/2026: «debe
        de haber una opción para editar el nombre de cada número»). Una
        etiqueta vacía la borra (el número se ve solo con sus dígitos).

        Raises:
            CaseNotFoundError: Si no existe, no puede verla o el número no está.
            CaseForbiddenError: Si no es suya.
            CaseClosedError: Si está cerrada.
            CaseValidationError: Si el número o la etiqueta no cumplen.
        """
        clean = case_phone(query)
        clean_label = case_label(label)
        await self._open(case_id)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_NUMBER_RENAMED,
            {"numero": masked_phone(clean), "etiqueta": clean_label},
        )
        if not await self._store.set_label(case_id, clean, clean_label, audit):
            raise CaseNotFoundError(_NOT_IN_CASE)
        await self._changed(user, case_id)
        return await self.get(case_id)

    async def track(self, case_id: int, query: str, period: TrackPeriod | None = None) -> CaseTrack:
        """El trayecto de un número de la carpeta en un periodo (también para el superusuario).

        Son todas las consultas que hizo la dueña de la carpeta con ese
        número dentro del periodo (días de la Ciudad de México, los dos
        inclusive), nunca las de otra persona; el superusuario las ve en las
        carpetas de los demás porque la seguridad por filas le deja leerlas.

        Args:
            case_id: La carpeta.
            query: El número.
            period: De qué día a qué día; ``None`` (o sin límites) es todo su
                historial.

        Raises:
            CaseNotFoundError: Si no puede ver la carpeta o el número no está.
            CaseValidationError: Si el número no tiene 10 dígitos.
        """
        clean = case_phone(query)
        period = period or TrackPeriod()
        found = await self._store.track(case_id, clean, period.window(MEXICO_CITY))
        if found is None:
            raise CaseNotFoundError(_NOT_IN_CASE)
        return CaseTrack(clean, period, found.truncated, found.points, summarize(found.points))

    async def follow(
        self, user: AuthUser, ip: str | None, case_id: int, form: AutomaticLookupForm
    ) -> tuple[CaseDetail, AutomaticLookupView]:
        """Crea el seguimiento de un número de la carpeta.

        Es una búsqueda automática de la F6 a nombre de quien pide, armada con
        el mismo formulario de «Automáticas» (horas fijas o cada X minutos,
        días, rango de fechas, correos): pasa por sus reglas (sin topes desde el
        ADR-0009) y queda también en «Automáticas».
        Sin nota, lleva «Caso: <nombre>»; siempre queda prendida.

        Raises:
            CaseNotFoundError: Si no existe, no puede verla o el número no está.
            CaseForbiddenError: Si no es suya.
            CaseClosedError: Si está cerrada.
            CaseValidationError: Si el número ya tiene un seguimiento prendido.
            ScheduleValidationError: Si no cumple el horario o las fechas de
                las búsquedas automáticas.
        """
        clean = case_phone(form.query)
        detail = await self._open(case_id)
        if clean not in detail.summary.numbers:
            raise CaseNotFoundError(_NOT_IN_CASE)
        # Un doble clic o dos pestañas pedían dos seguimientos: el segundo
        # tapaba al primero en la carpeta y el primero seguía haciendo
        # consultas reales (pagadas) sin verse. La pantalla ya apaga el botón;
        # aquí se impide también.
        if any(
            number.query == clean and number.follow is not None and number.follow.is_active
            for number in detail.numbers
        ):
            raise CaseValidationError(_ALREADY_FOLLOWED)
        note = form.note.strip() or follow_note(detail.summary.draft.name)
        automatic = await self._automatic.create(
            user, ip, replace(form, query=clean, note=note, is_active=True)
        )
        automatic_id = automatic.stored.lookup_id
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_FOLLOW_STARTED,
            {"numero": masked_phone(clean), "busqueda_automatica": automatic_id},
        )
        if not await self._store.set_follow(case_id, clean, automatic_id, audit):
            # Se quitó el número a la mitad: la búsqueda no se queda huérfana.
            await self._automatic.delete(user, ip, automatic_id)
            raise CaseNotFoundError(_NOT_IN_CASE)
        await self._changed(user, case_id)
        return await self.get(case_id), automatic

    async def view(self, case_id: int) -> CaseView:
        """Los números que quien pide dejó prendidos en el mapa de la carpeta.

        Benji, 05/12/2026: al volver a la carpeta se ven los mismos que dejó
        prendidos. Vacía si nunca la guardó (la pantalla prende solo el
        principal).

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
        """
        found = await self._store.get_view(case_id)
        if found is None:
            raise CaseNotFoundError(_NOT_FOUND)
        return found

    async def save_view(self, case_id: int, shown: Sequence[str], watching: str | None) -> CaseView:
        """Guarda los números prendidos y el principal de quien pide.

        La vista es de cada persona: el superusuario guarda la suya en las
        carpetas ajenas (las ve, aunque no las cambie) y la dueña conserva la
        propia. Vale también con la carpeta cerrada: no cambia el caso, por
        eso no va a la bitácora ni deja aviso de cambio.

        Args:
            case_id: La carpeta.
            shown: Los números prendidos.
            watching: El principal, o ``None``.

        Returns:
            La vista como quedó (sin los números que ya no están).

        Raises:
            CaseNotFoundError: Si no existe o no puede verla.
            CaseValidationError: Si un número no tiene 10 dígitos o son
                demasiados.
        """
        view = CaseView.validated(shown, watching)
        saved = await self._store.save_view(case_id, view)
        if saved is None:
            raise CaseNotFoundError(_NOT_FOUND)
        return saved

    async def _changed(self, user: AuthUser, case_id: int) -> None:
        # Solo el dueño cambia una carpeta (``_own``): el aviso es suyo.
        await self._changes.publish(Change(ChangeKind.CASE, case_id, user.user_id))

    async def _own(self, case_id: int) -> CaseDetail:
        detail = await self.get(case_id)
        if not detail.summary.own:
            raise CaseForbiddenError(_READ_ONLY)
        return detail

    async def _open(self, case_id: int) -> CaseDetail:
        detail = await self._own(case_id)
        if detail.summary.status is CaseStatus.CLOSED:
            raise CaseClosedError(_CLOSED)
        return detail
