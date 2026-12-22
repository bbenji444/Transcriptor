"""Las carpetas de casos en PostgreSQL (F3, migración 0002).

Implementa ``CaseStore`` con el contexto de quien pide: la seguridad por
filas deja leer las carpetas propias, las compartidas con la persona y, al
superusuario, todas. Los cambios llevan ``user_id = :user_id``: ni el
superusuario cambia una carpeta ajena (como en el localizador, su ADR-0003).

Borrar una carpeta es poner ``deleted_at``; en la misma transacción deja de
compartirse y sus audios quedan sueltos (no se borran).

Los nombres de la dueña y de las personas con quienes se comparte salen de
``users``, que una persona normal no lee: se piden aparte, como el sistema,
solo el nombre (``display_names``).

No hace: no decide quién puede qué (``ManageCases``).
"""

import json
from collections.abc import Sequence

from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.persistence.access_scope import as_system
from app.adapters.persistence.audios_repository import display_names
from app.application.audit import AuditEntry
from app.domain.cases import Case, CaseDraft, CaseStatus, CaseTopic, CaseValuation, Person

ENTITY_CASE = "cases"

_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)

# Los audios se cuentan con la seguridad por filas: quien tiene la carpeta
# compartida ve (y cuenta) los audios de la dueña que están en ella.
# F9: con la misma seguridad se cuentan por valoración (la de la lista de
# audios: ``insight ->> 'ai_level'``; sin ella, «pendiente»), se suma lo que
# duran y se busca el tema del diccionario que sale en más audios.
_COLUMNS = """
    c.id, c.user_id, c.name, c.notes, c.status, c.created_at, c.updated_at,
    s.audio_count, s.high, s.medium, s.low, s.none_count, s.pending, s.duration_seconds,
    t.top_topic_name, t.top_topic_color
"""

_STATS = """
    LEFT JOIN LATERAL (
        SELECT count(*) AS audio_count,
               count(*) FILTER (WHERE an.insight ->> 'ai_level' = 'high') AS high,
               count(*) FILTER (WHERE an.insight ->> 'ai_level' = 'medium') AS medium,
               count(*) FILTER (WHERE an.insight ->> 'ai_level' = 'low') AS low,
               count(*) FILTER (WHERE an.insight ->> 'ai_level' = 'none') AS none_count,
               count(*) FILTER (
                   WHERE an.insight ->> 'ai_level' IS NULL
                      OR an.insight ->> 'ai_level' NOT IN ('high', 'medium', 'low', 'none')
               ) AS pending,
               coalesce(sum(a.duration_seconds), 0) AS duration_seconds
        FROM audios a LEFT JOIN analyses an ON an.audio_id = a.id
        WHERE a.case_id = c.id
    ) s ON true
    LEFT JOIN LATERAL (
        SELECT topic ->> 'name' AS top_topic_name, min(topic ->> 'color') AS top_topic_color
        FROM audios a
        JOIN analyses an ON an.audio_id = a.id
        CROSS JOIN LATERAL jsonb_array_elements(an.topics) AS topic
        WHERE a.case_id = c.id AND coalesce(topic ->> 'name', '') <> ''
        GROUP BY topic ->> 'name'
        ORDER BY count(*) DESC, topic ->> 'name'
        LIMIT 1
    ) t ON true
"""

_LIST = text(
    f"""
    SELECT {_COLUMNS}
    FROM cases c
    {_STATS}
    WHERE c.deleted_at IS NULL AND (NOT :mine OR c.user_id = :user_id)
    ORDER BY c.updated_at DESC, c.id DESC
    """  # noqa: S608 — _COLUMNS y _STATS son texto fijo de este módulo
)

_ONE = text(
    f"SELECT {_COLUMNS} FROM cases c {_STATS} "  # noqa: S608 — texto fijo
    "WHERE c.id = :id AND c.deleted_at IS NULL"
)

_SHARES = text(
    "SELECT case_id, user_id FROM case_shares WHERE case_id IN :ids ORDER BY created_at"
).bindparams(bindparam("ids", expanding=True))

_INSERT = text(
    """
    INSERT INTO cases (user_id, name, notes, status)
    VALUES (:user_id, :name, :notes, :status)
    RETURNING id
    """
)

_UPDATE = text(
    """
    UPDATE cases SET name = :name, notes = :notes, status = :status, updated_at = now()
    WHERE id = :id AND user_id = :user_id AND deleted_at IS NULL
    RETURNING id
    """
)

_DELETE = text(
    """
    UPDATE cases SET deleted_at = now(), updated_at = now()
    WHERE id = :id AND user_id = :user_id AND deleted_at IS NULL
    RETURNING id
    """
)

_UNSHARE_ALL = text("DELETE FROM case_shares WHERE case_id = :id AND owner_id = :user_id")

_RELEASE_AUDIOS = text(
    "UPDATE audios SET case_id = NULL WHERE case_id = :id AND user_id = :user_id"
)

_UNSHARE_OTHERS = text(
    """
    DELETE FROM case_shares
    WHERE case_id = :id AND owner_id = :user_id AND NOT (user_id = ANY(:keep))
    """
)

_SHARE = text(
    """
    INSERT INTO case_shares (case_id, user_id, owner_id)
    VALUES (:id, :share_with, :user_id)
    ON CONFLICT (case_id, user_id) DO NOTHING
    """
)

# Marca el cambio y, de paso, revisa que la carpeta sea de la persona.
_TOUCH = text(
    """
    UPDATE cases SET updated_at = now()
    WHERE id = :id AND user_id = :user_id AND deleted_at IS NULL
    RETURNING id
    """
)

_PEOPLE = text(
    """
    SELECT id, display_name FROM users
    WHERE is_active AND deleted_at IS NULL
    ORDER BY display_name, id
    """
)

_ACTIVE_IDS = text(
    "SELECT id FROM users WHERE id IN :ids AND is_active AND deleted_at IS NULL"
).bindparams(bindparam("ids", expanding=True))


async def _audit(conn: AsyncConnection, audit: AuditEntry, entity_id: int) -> None:
    await conn.execute(
        _AUDIT,
        {
            "user_id": audit.actor.user_id,
            "action": audit.action,
            "entity_type": ENTITY_CASE,
            "entity_id": str(entity_id),
            "payload": json.dumps(dict(audit.payload), ensure_ascii=False, default=str),
            "ip": audit.actor.ip,
        },
    )


class PostgresCases:
    """``CaseStore`` en PostgreSQL.

    Args:
        engine: El engine de la API (con el contexto de cada petición).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def find(self, user_id: int, mine: bool) -> list[Case]:
        """Las carpetas que ve la persona, la que cambió más reciente primero."""
        async with self._engine.begin() as conn:
            rows = list((await conn.execute(_LIST, {"user_id": user_id, "mine": mine})).mappings())
            shares = await _shares_of(conn, [row["id"] for row in rows])
        return await self._cases(rows, shares)

    async def get(self, case_id: int) -> Case | None:
        """Una carpeta, si la persona la ve."""
        async with self._engine.begin() as conn:
            row = (await conn.execute(_ONE, {"id": case_id})).mappings().one_or_none()
            if row is None:
                return None
            shares = await _shares_of(conn, [case_id])
        return (await self._cases([row], shares))[0]

    async def add(self, user_id: int, draft: CaseDraft, audit: AuditEntry) -> Case:
        """Crea la carpeta y su registro."""
        async with self._engine.begin() as conn:
            case_id = await conn.scalar(
                _INSERT,
                {
                    "user_id": user_id,
                    "name": draft.name,
                    "notes": draft.notes,
                    "status": str(draft.status),
                },
            )
            await _audit(conn, audit, case_id)
        return await self._after_change(case_id)

    async def update(
        self, case_id: int, user_id: int, draft: CaseDraft, audit: AuditEntry
    ) -> Case | None:
        """Cambia nombre, notas o estado."""
        async with self._engine.begin() as conn:
            changed = await conn.scalar(
                _UPDATE,
                {
                    "id": case_id,
                    "user_id": user_id,
                    "name": draft.name,
                    "notes": draft.notes,
                    "status": str(draft.status),
                },
            )
            if changed is None:
                return None
            await _audit(conn, audit, case_id)
        return await self._after_change(case_id)

    async def delete(self, case_id: int, user_id: int, audit: AuditEntry) -> bool:
        """Borra la carpeta (``deleted_at``), la deja de compartir y suelta sus audios."""
        params = {"id": case_id, "user_id": user_id}
        async with self._engine.begin() as conn:
            if await conn.scalar(_DELETE, params) is None:
                return False
            await conn.execute(_UNSHARE_ALL, params)
            await conn.execute(_RELEASE_AUDIOS, params)
            await _audit(conn, audit, case_id)
        return True

    async def set_shares(
        self, case_id: int, user_id: int, share_with: Sequence[int], audit: AuditEntry
    ) -> Case | None:
        """Deja la carpeta compartida exactamente con ``share_with``."""
        params = {"id": case_id, "user_id": user_id}
        async with self._engine.begin() as conn:
            if await conn.scalar(_TOUCH, params) is None:
                return None
            await conn.execute(_UNSHARE_OTHERS, {**params, "keep": list(share_with)})
            for other in share_with:
                await conn.execute(_SHARE, {**params, "share_with": other})
            await _audit(conn, audit, case_id)
        return await self._after_change(case_id)

    async def people(self) -> list[Person]:
        """Las personas activas (solo id y nombre)."""
        with as_system():
            async with self._engine.begin() as conn:
                rows = (await conn.execute(_PEOPLE)).mappings()
                return [Person(row["id"], row["display_name"]) for row in rows]

    async def active_ids(self, user_ids: Sequence[int]) -> set[int]:
        """Cuáles de estas personas existen y están activas."""
        if not user_ids:
            return set()
        with as_system():
            async with self._engine.begin() as conn:
                result = await conn.execute(_ACTIVE_IDS, {"ids": list(user_ids)})
                return {int(uid) for uid in result.scalars()}

    async def _after_change(self, case_id: int) -> Case:
        found = await self.get(case_id)
        if found is None:  # pragma: no cover - recién escrita en la misma petición
            msg = "La carpeta desapareció al guardarla."
            raise RuntimeError(msg)
        return found

    async def _cases(self, rows: Sequence[RowMapping], shares: dict[int, list[int]]) -> list[Case]:
        people = {row["user_id"] for row in rows} | {uid for ids in shares.values() for uid in ids}
        names = await display_names(self._engine, people)
        return [
            Case(
                id=row["id"],
                user_id=row["user_id"],
                owner_name=names.get(row["user_id"], ""),
                name=row["name"],
                notes=row["notes"],
                status=CaseStatus(row["status"]),
                audio_count=int(row["audio_count"]),
                shared_with=tuple(
                    Person(uid, names.get(uid, "")) for uid in shares.get(row["id"], [])
                ),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                valuation=CaseValuation(
                    high=int(row["high"]),
                    medium=int(row["medium"]),
                    low=int(row["low"]),
                    none=int(row["none_count"]),
                    pending=int(row["pending"]),
                ),
                duration_seconds=float(row["duration_seconds"]),
                top_topic=(
                    CaseTopic(row["top_topic_name"], row["top_topic_color"] or "")
                    if row["top_topic_name"]
                    else None
                ),
            )
            for row in rows
        ]


async def _shares_of(conn: AsyncConnection, case_ids: Sequence[int]) -> dict[int, list[int]]:
    if not case_ids:
        return {}
    shares: dict[int, list[int]] = {}
    for row in (await conn.execute(_SHARES, {"ids": list(case_ids)})).mappings():
        shares.setdefault(row["case_id"], []).append(row["user_id"])
    return shares
