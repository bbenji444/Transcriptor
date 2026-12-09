"""Carpetas de casos en PostgreSQL (migración 0006, ADR-0003).

Implementa ``CaseStorePort`` con el contexto de la petición
(``access_scope``). La persona sale de ``app_user_id()`` (migración 0004), no
de un parámetro:

- leer: las políticas dejan ver las carpetas propias y, al superusuario,
  todas;
- cambiar: cada consulta pide ``user_id = app_user_id()`` y las políticas lo
  vuelven a exigir, así que ni el superusuario cambia la carpeta de otro.

Cada cambio escribe su ``audit_log`` en la misma transacción.

**El número de una consulta** se guarda como lo escribió la persona
(``lookups.query`` puede traer espacios, guiones o +52). Para saber si una
consulta es de un número de la carpeta se comparan sus últimos 10 dígitos.
Recorre las consultas del dueño por el índice ``lookups_user_id (user_id,
id)``; para el volumen de una persona basta.

**Qué consultas salen en el caso** (Benji, 04/12/2026, ADR-0003): todas las
que hizo la dueña de la carpeta con ese número, también las de su
seguimiento automático, dentro del periodo que se pide (``track``). Nunca
las canceladas ni las de otra persona. Las «geos» de cada número
(``get_case``) son esas mismas consultas con coordenadas, de todo el
historial.

``case_lookups`` (las consultas que antes se ligaban a mano) ya no se lee ni
se escribe: la tabla se queda en la base, sin borrar nada, por si hiciera
falta revisar lo que se ligó antes del 04/12/2026.

**El historial para «Agregar número»** (``history_numbers``) lee solo las
consultas de quien pide (``user_id = app_user_id()``): son las que su
carpeta mostrará, y así ni el superusuario ve aquí números de otras
personas. No usa índices nuevos: recorre las consultas de la persona por
``lookups_user_id``.

**Los números prendidos** (``get_view`` y ``save_view``, migración 0011,
ADR-0008) son de quien pide, también en las carpetas ajenas que ve el
superusuario: guardar reemplaza sus filas de esa carpeta y no toca las de
nadie más ni la bitácora.

No hace: no aplica las reglas (``domain/cases.py``) ni crea búsquedas
automáticas.
"""

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.persistence.lookup_history_repository import record_of
from app.application.audit import AuditEntry
from app.application.ports.cases import (
    CaseDetail,
    CaseFollow,
    CaseNumber,
    CaseSummary,
    HistoryNumber,
    TrackPoints,
    Window,
)
from app.domain.automatic_lookups import PHONE_DIGITS
from app.domain.cases import MAX_TRACK_POINTS, CaseDraft, CaseStatus, CaseView, TrackPoint
from app.domain.lookup import LookupStatus

ENTITY = "case"
# Tope de carpetas en la lista: muchas más de las que una persona trabaja a la
# vez; el superusuario ve las de todos y la respuesta no crece sin fin.
MAX_CASES_LISTED = 500
# Estados que se dibujan en el trayecto: todos los que conoce el dominio
# menos las canceladas (no dicen nada de dónde estaba el teléfono).
_TRACK_STATUSES = [status.value for status in LookupStatus if status is not LookupStatus.CANCELLED]

# Los últimos 10 dígitos del número de una consulta (quita espacios, guiones
# y el +52).
_DIGITS = "right(regexp_replace(l.query, '[^0-9]', '', 'g'), 10)"
# La consulta trae ubicación (es una «geo»): latitud y longitud numéricas en
# su resultado (la misma regla de «con coordenadas» del trayecto). Nunca es
# NULL: una consulta sin resultado cuenta como «sin ubicación».
_LOCATED = (
    "coalesce(jsonb_typeof(l.result -> 'lat') = 'number'"
    " AND jsonb_typeof(l.result -> 'lng') = 'number', false)"
)

_SUMMARY_COLUMNS = """
    c.id, c.name, c.notes, c.status, c.created_at, c.updated_at, c.closed_at,
    c.user_id = app_user_id() AS own,
    u.username AS owner_username, u.display_name AS owner_name,
    ARRAY(SELECT n.query FROM case_numbers n WHERE n.case_id = c.id
          ORDER BY n.added_at DESC, n.id DESC) AS numbers
"""
# users solo la lee el superusuario (migración 0001): para los demás el dueño
# queda en NULL, y su carpeta se reconoce por ``own``.
_LIST = text(
    f"""
    SELECT {_SUMMARY_COLUMNS}
    FROM cases c LEFT JOIN users u ON u.id = c.user_id
    WHERE c.deleted_at IS NULL
    ORDER BY (c.user_id = app_user_id()) DESC, c.updated_at DESC, c.id DESC
    LIMIT :n
    """  # noqa: S608 — solo se interpolan fragmentos fijos de este módulo, no datos.
)
_GET = text(
    f"""
    SELECT {_SUMMARY_COLUMNS}
    FROM cases c LEFT JOIN users u ON u.id = c.user_id
    WHERE c.id = :id AND c.deleted_at IS NULL
    """  # noqa: S608 — solo se interpolan fragmentos fijos de este módulo, no datos.
)
_NUMBERS = text(
    f"""
    SELECT n.query, n.label, n.added_at, n.automatic_lookup_id,
           a.times, a.ends_on, a.is_active AS follow_active,
           s.geos, s.first_at, s.last_at
    FROM case_numbers n
    -- Una automática borrada no deja rastro en la carpeta (Benji, 04/12/2026:
    -- «si lo eliminas ya no tiene que pasar nada»); solo una pausada se ve así.
    LEFT JOIN automatic_lookups a
        ON a.id = n.automatic_lookup_id AND a.deleted_at IS NULL
    -- Sus geos: las consultas con coordenadas de la dueña de la carpeta
    -- (``n.user_id``), de todo el historial.
    LEFT JOIN LATERAL (
        SELECT count(*) AS geos, min(l.created_at) AS first_at, max(l.created_at) AS last_at
        FROM lookups l
        WHERE l.user_id = n.user_id
          AND l.status = ANY(CAST(:statuses AS text[]))
          AND {_DIGITS} = n.query
          AND {_LOCATED}
    ) s ON true
    WHERE n.case_id = :id
    ORDER BY n.added_at DESC, n.id DESC
    """  # noqa: S608 — solo se interpolan fragmentos fijos de este módulo, no datos.
)
_CREATE = text(
    """
    INSERT INTO cases (user_id, name, notes, status)
    VALUES (app_user_id(), :name, :notes, :status)
    RETURNING id
    """
)
_UPDATE = text(
    """
    UPDATE cases
    SET name = :name, notes = :notes, status = :status, updated_at = now(),
        closed_at = CASE WHEN :status = 'closed' THEN coalesce(closed_at, now()) END
    WHERE id = :id AND user_id = app_user_id() AND deleted_at IS NULL
    """
)
_DELETE = text(
    """
    UPDATE cases SET deleted_at = now(), updated_at = now()
    WHERE id = :id AND user_id = app_user_id() AND deleted_at IS NULL
    """
)
_TOUCH = text("UPDATE cases SET updated_at = now() WHERE id = :id AND user_id = app_user_id()")
# Si ya estaba, una etiqueta vacía no borra la que tenía.
_ADD_NUMBER = text(
    """
    INSERT INTO case_numbers (case_id, user_id, query, label)
    SELECT c.id, c.user_id, :query, :label FROM cases c
    WHERE c.id = :id AND c.user_id = app_user_id() AND c.deleted_at IS NULL
    ON CONFLICT (case_id, query) DO UPDATE
    SET label = CASE WHEN EXCLUDED.label = '' THEN case_numbers.label ELSE EXCLUDED.label END
    RETURNING id
    """
)
# Los números del historial propio que empiezan con lo escrito («Agregar
# número»). Compara los últimos 10 dígitos con ``left`` y no con LIKE: así
# ningún ``%`` o ``_`` se vuelve comodín. Recorre las consultas de quien pide
# por el índice ``lookups_user_id (user_id, id)``, como el historial.
_HISTORY_NUMBERS = text(
    f"""
    SELECT d.query, count(*) AS lookups,
           count(*) FILTER (WHERE {_LOCATED}) AS located,
           max(l.created_at) AS last_at,
           EXISTS (
               SELECT 1 FROM case_numbers n WHERE n.case_id = :id AND n.query = d.query
           ) AS in_case
    FROM lookups l
    CROSS JOIN LATERAL (SELECT {_DIGITS} AS query) d
    WHERE l.user_id = app_user_id()
      AND l.status = ANY(CAST(:statuses AS text[]))
      AND length(d.query) = :digits
      AND left(d.query, length(CAST(:prefix AS text))) = :prefix
    GROUP BY d.query
    HAVING CAST(:located AS boolean) IS NULL OR bool_or({_LOCATED} = CAST(:located AS boolean))
    ORDER BY max(l.created_at) DESC, d.query
    LIMIT :n
    """  # noqa: S608 — solo se interpolan fragmentos fijos de este módulo, no datos.
)
_REMOVE_NUMBER = text(
    "DELETE FROM case_numbers WHERE case_id = :id AND query = :query AND user_id = app_user_id()"
)
# La etiqueta de un número («Editar» en «Números del caso»).
_SET_LABEL = text(
    """
    UPDATE case_numbers SET label = :label
    WHERE case_id = :id AND query = :query AND user_id = app_user_id()
    """
)
_SET_FOLLOW = text(
    """
    UPDATE case_numbers SET automatic_lookup_id = :automatic_id
    WHERE case_id = :id AND query = :query AND user_id = app_user_id()
    """
)
# La dueña de la carpeta: el trayecto son sus consultas (``n.user_id`` es el
# de la carpeta, ``_ADD_NUMBER``), aunque lo vea el superusuario.
_TRACK_NUMBER = text(
    """
    SELECT n.user_id FROM case_numbers n
    JOIN cases c ON c.id = n.case_id
    WHERE n.case_id = :id AND n.query = :query AND c.deleted_at IS NULL
    """
)
# Las más recientes del periodo y luego en orden de la más vieja a la más
# nueva, que es como se reproducen. Se pide una de más (``:n`` es
# ``MAX_TRACK_POINTS + 1``) para saber si el periodo tenía más que el tope.
# ``:since`` entra y ``:until`` no (``TrackPeriod.window``).
_TRACK = text(
    f"""
    SELECT * FROM (
        SELECT l.id, l.created_at, l.source, l.query, l.status, l.result, l.duration_ms,
               l.automatic_lookup_id IS NOT NULL AS automatic
        FROM lookups l
        WHERE l.user_id = :owner
          AND l.status = ANY(CAST(:statuses AS text[]))
          AND {_DIGITS} = :query
          AND (CAST(:since AS timestamptz) IS NULL OR l.created_at >= CAST(:since AS timestamptz))
          AND (CAST(:until AS timestamptz) IS NULL OR l.created_at < CAST(:until AS timestamptz))
        ORDER BY l.created_at DESC, l.id DESC
        LIMIT :n
    ) t
    -- En orden de hora, no de id: el trayecto es cronológico aunque las
    -- consultas se hayan guardado en otro orden.
    ORDER BY created_at, id
    """  # noqa: S608 — solo se interpolan fragmentos fijos de este módulo, no datos.
)
# La vista de quien pide (migración 0011): sus números prendidos que siguen
# en la carpeta, en el orden de la carpeta. La política solo deja leer las
# filas propias; el filtro lo dice también aquí.
_VISIBLE = text("SELECT 1 FROM cases WHERE id = :id AND deleted_at IS NULL")
_VIEW = text(
    """
    SELECT n.query, v.watching
    FROM case_shown_numbers v
    JOIN case_numbers n ON n.id = v.case_number_id AND n.case_id = v.case_id
    WHERE v.case_id = :id AND v.user_id = app_user_id()
    ORDER BY n.added_at DESC, n.id DESC
    """
)
# Dos guardados de la misma persona y carpeta a la vez (dos pestañas) se
# turnan: sin esto, los dos borraban lo de antes y el segundo chocaba con lo
# que insertó el primero (llave primaria o «un solo principal»).
_VIEW_LOCK = text(
    "SELECT pg_advisory_xact_lock("
    "hashtextextended('case_shown_numbers:' || app_user_id() || ':' || CAST(:id AS text), 0))"
)
_CLEAR_VIEW = text("DELETE FROM case_shown_numbers WHERE case_id = :id AND user_id = app_user_id()")
# Solo los números que están en la carpeta: los demás se ignoran.
_SAVE_VIEW = text(
    """
    INSERT INTO case_shown_numbers (user_id, case_id, case_number_id, watching)
    SELECT app_user_id(), n.case_id, n.id, coalesce(n.query = CAST(:watching AS text), false)
    FROM case_numbers n
    WHERE n.case_id = :id AND n.query = ANY(CAST(:shown AS text[]))
    """
)
_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)


async def _audit(conn: AsyncConnection, audit: AuditEntry, entity_id: int) -> None:
    await conn.execute(
        _AUDIT,
        {
            "user_id": audit.actor.user_id,
            "action": audit.action,
            "entity_type": ENTITY,
            "entity_id": str(entity_id),
            "payload": json.dumps(dict(audit.payload), ensure_ascii=False, default=str),
            "ip": audit.actor.ip,
        },
    )


def _summary(row: RowMapping) -> CaseSummary:
    return CaseSummary(
        case_id=row["id"],
        own=bool(row["own"]),
        owner_username=row["owner_username"],
        owner_name=row["owner_name"],
        draft=CaseDraft(row["name"], row["notes"], CaseStatus(row["status"])),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        closed_at=row["closed_at"],
        numbers=tuple(row["numbers"] or ()),
    )


def _number(row: RowMapping) -> CaseNumber:
    follow = None
    if row["automatic_lookup_id"] is not None and row["times"] is not None:
        follow = CaseFollow(
            automatic_lookup_id=row["automatic_lookup_id"],
            times=tuple(row["times"]),
            ends_on_iso=row["ends_on"].isoformat(),
            is_active=bool(row["follow_active"]),
        )
    return CaseNumber(
        query=row["query"],
        label=row["label"],
        added_at=row["added_at"],
        geos=int(row["geos"] or 0),
        first_at=row["first_at"],
        last_at=row["last_at"],
        follow=follow,
    )


def track_point(row: RowMapping | Mapping[str, Any]) -> TrackPoint:
    """Una fila de ``lookups`` como punto del trayecto (también las viejas)."""
    record = record_of(row)
    found = record.result
    return TrackPoint(
        lookup_id=record.lookup_id,
        at=record.created_at,
        source=record.source,
        status=record.status,
        lat=found.lat if found else None,
        lng=found.lng if found else None,
        radius_m=found.radius_m if found else None,
        cell_id=found.cell_id if found else None,
        automatic=record.automatic,
        lac=found.lac if found else None,
        mcc=found.mcc if found else None,
        mnc=found.mnc if found else None,
        imei=found.imei if found else None,
        device_model=found.device_model if found else None,
    )


class PostgresCases:
    """``CaseStorePort`` sobre las tablas de las migraciones 0006 y 0011.

    Args:
        engine: Engine de la API (``create_api_engine``).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def list_cases(self) -> list[CaseSummary]:
        """Ver ``CaseStorePort.list_cases``."""
        async with self._engine.connect() as conn:
            rows = await conn.execute(_LIST, {"n": MAX_CASES_LISTED})
            return [_summary(row) for row in rows.mappings()]

    async def get_case(self, case_id: int) -> CaseDetail | None:
        """Ver ``CaseStorePort.get_case``."""
        async with self._engine.connect() as conn:
            row = (await conn.execute(_GET, {"id": case_id})).mappings().first()
            if row is None:
                return None
            numbers = await conn.execute(_NUMBERS, {"id": case_id, "statuses": _TRACK_STATUSES})
            return CaseDetail(_summary(row), tuple(_number(item) for item in numbers.mappings()))

    async def create_case(self, draft: CaseDraft, audit: AuditEntry) -> int:
        """Ver ``CaseStorePort.create_case``."""
        async with self._engine.begin() as conn:
            values = {"name": draft.name, "notes": draft.notes, "status": draft.status.value}
            case_id = int((await conn.execute(_CREATE, values)).scalar_one())
            await _audit(conn, audit, case_id)
        return case_id

    async def update_case(self, case_id: int, draft: CaseDraft, audit: AuditEntry) -> bool:
        """Ver ``CaseStorePort.update_case``."""
        values = {
            "id": case_id,
            "name": draft.name,
            "notes": draft.notes,
            "status": draft.status.value,
        }
        async with self._engine.begin() as conn:
            if (await conn.execute(_UPDATE, values)).rowcount == 0:
                return False
            await _audit(conn, audit, case_id)
        return True

    async def delete_case(self, case_id: int, audit: AuditEntry) -> bool:
        """Ver ``CaseStorePort.delete_case``."""
        async with self._engine.begin() as conn:
            if (await conn.execute(_DELETE, {"id": case_id})).rowcount == 0:
                return False
            await _audit(conn, audit, case_id)
        return True

    async def add_number(self, case_id: int, query: str, label: str, audit: AuditEntry) -> bool:
        """Ver ``CaseStorePort.add_number``."""
        values = {"id": case_id, "query": query, "label": label}
        async with self._engine.begin() as conn:
            if (await conn.execute(_ADD_NUMBER, values)).first() is None:
                return False
            await conn.execute(_TOUCH, {"id": case_id})
            await _audit(conn, audit, case_id)
        return True

    async def remove_number(self, case_id: int, query: str, audit: AuditEntry) -> bool:
        """Ver ``CaseStorePort.remove_number``."""
        values = {"id": case_id, "query": query}
        async with self._engine.begin() as conn:
            if (await conn.execute(_REMOVE_NUMBER, values)).rowcount == 0:
                return False
            await conn.execute(_TOUCH, {"id": case_id})
            await _audit(conn, audit, case_id)
        return True

    async def set_label(self, case_id: int, query: str, label: str, audit: AuditEntry) -> bool:
        """Ver ``CaseStorePort.set_label``."""
        values = {"id": case_id, "query": query, "label": label}
        async with self._engine.begin() as conn:
            if (await conn.execute(_SET_LABEL, values)).rowcount == 0:
                return False
            await conn.execute(_TOUCH, {"id": case_id})
            await _audit(conn, audit, case_id)
        return True

    async def set_follow(
        self, case_id: int, query: str, automatic_lookup_id: int, audit: AuditEntry
    ) -> bool:
        """Ver ``CaseStorePort.set_follow``."""
        values = {"id": case_id, "query": query, "automatic_id": automatic_lookup_id}
        async with self._engine.begin() as conn:
            if (await conn.execute(_SET_FOLLOW, values)).rowcount == 0:
                return False
            await conn.execute(_TOUCH, {"id": case_id})
            await _audit(conn, audit, case_id)
        return True

    async def track(self, case_id: int, query: str, window: Window) -> TrackPoints | None:
        """Ver ``CaseStorePort.track``."""
        since, until = window
        async with self._engine.connect() as conn:
            number = (
                (await conn.execute(_TRACK_NUMBER, {"id": case_id, "query": query}))
                .mappings()
                .first()
            )
            if number is None:
                return None
            rows = await conn.execute(
                _TRACK,
                {
                    "owner": number["user_id"],
                    "query": query,
                    "statuses": _TRACK_STATUSES,
                    "since": since,
                    "until": until,
                    "n": MAX_TRACK_POINTS + 1,
                },
            )
            points = [track_point(row) for row in rows.mappings()]
        # Vienen de la más vieja a la más nueva: la de más es la más vieja.
        truncated = len(points) > MAX_TRACK_POINTS
        if truncated:
            points = points[-MAX_TRACK_POINTS:]
        return TrackPoints(tuple(points), truncated)

    async def history_numbers(
        self, case_id: int, prefix: str, limit: int, *, located: bool | None = None
    ) -> list[HistoryNumber]:
        """Ver ``CaseStorePort.history_numbers``."""
        async with self._engine.connect() as conn:
            rows = await conn.execute(
                _HISTORY_NUMBERS,
                {
                    "id": case_id,
                    "prefix": prefix,
                    "digits": PHONE_DIGITS,
                    "statuses": _TRACK_STATUSES,
                    "located": located,
                    "n": limit,
                },
            )
            return [
                HistoryNumber(
                    query=row["query"],
                    lookups=int(row["lookups"]),
                    located=int(row["located"]),
                    last_at=row["last_at"],
                    in_case=bool(row["in_case"]),
                )
                for row in rows.mappings()
            ]

    async def get_view(self, case_id: int) -> CaseView | None:
        """Ver ``CaseStorePort.get_view``."""
        async with self._engine.connect() as conn:
            return await _read_view(conn, case_id)

    async def save_view(self, case_id: int, view: CaseView) -> CaseView | None:
        """Ver ``CaseStorePort.save_view``."""
        async with self._engine.begin() as conn:
            if (await conn.execute(_VISIBLE, {"id": case_id})).first() is None:
                return None
            await conn.execute(_VIEW_LOCK, {"id": case_id})
            await conn.execute(_CLEAR_VIEW, {"id": case_id})
            if view.shown:
                await conn.execute(
                    _SAVE_VIEW,
                    {"id": case_id, "shown": list(view.shown), "watching": view.watching},
                )
            return await _read_view(conn, case_id)


async def _read_view(conn: AsyncConnection, case_id: int) -> CaseView | None:
    """La vista de quien pide, o ``None`` si no ve la carpeta."""
    if (await conn.execute(_VISIBLE, {"id": case_id})).first() is None:
        return None
    rows = (await conn.execute(_VIEW, {"id": case_id})).mappings().all()
    watching = next((row["query"] for row in rows if row["watching"]), None)
    return CaseView(tuple(row["query"] for row in rows), watching)
