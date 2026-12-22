"""El diccionario de temas y claves en PostgreSQL (F4, migración 0003).

Implementa tres puertos (el tercero, ``DictionaryInsightsStore``, en
``PostgresDictionaryInsights``: lo que se lee de los audios ya analizados,
F9):

- ``DictionaryStore``, a nombre de quien pide: la seguridad por filas deja
  ver lo del equipo y lo propio (al superusuario, todo) y solo deja
  escribir lo del equipo al superusuario y lo personal a su dueño;
- ``KeywordSource``, como el sistema: las palabras con las que el
  trabajador analiza el audio de una persona (las del equipo y las suyas).

Los nombres de quien creó un tema o una palabra salen de ``users``, que una
persona normal no lee: se piden aparte, como el sistema, solo el nombre
(``display_names``). Una palabra sin ``created_by`` es del «Sistema».

Cada cambio deja su registro en ``audit_log`` en la misma transacción. Si
la base rechaza un nombre o una palabra repetidos (dos personas al mismo
tiempo), se avisa con el mismo error que da el caso de uso.

No hace: no decide quién puede qué (``ManageDictionary``) ni busca las
palabras en el texto (``domain/analysis.py``).
"""

import json
from collections.abc import Sequence

from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.persistence.access_scope import as_system
from app.adapters.persistence.audios_repository import display_names
from app.application.audit import AuditEntry
from app.domain.dictionary import (
    Keyword,
    KeywordDraft,
    KeywordKind,
    KeywordTakenError,
    Topic,
    TopicDraft,
    TopicNameTakenError,
)
from app.domain.dictionary_insights import KeywordUsage, RawSuggestion

ENTITY_TOPIC = "topics"
ENTITY_KEYWORD = "keywords"
# Así se muestra quien agregó las palabras de inicio.
SYSTEM_NAME = "Sistema"
# Los índices únicos de la migración 0003.
_TOPIC_NAME_INDEX = "topics_name"
_KEYWORD_TERM_INDEX = "keywords_term"

_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)

_TOPIC_COLUMNS = "t.id, t.owner_id, t.name, t.color, t.created_by"
_KEYWORD_COLUMNS = (
    "k.id, k.topic_id, k.owner_id, k.term, k.normalized, k.meaning, k.kind, "
    "k.created_by, k.created_at"
)

# Primero los del equipo, luego los propios; cada grupo por nombre.
_TOPICS = text(
    f"SELECT {_TOPIC_COLUMNS} FROM topics t "  # noqa: S608 — columnas fijas de este módulo
    "ORDER BY t.owner_id IS NOT NULL, lower(t.name), t.id"
)
_TOPIC = text(f"SELECT {_TOPIC_COLUMNS} FROM topics t WHERE t.id = :id")  # noqa: S608 — texto fijo

_KEYWORDS_OF = text(
    f"SELECT {_KEYWORD_COLUMNS} FROM keywords k "  # noqa: S608 — columnas fijas de este módulo
    "WHERE k.topic_id IN :ids ORDER BY k.owner_id IS NOT NULL, lower(k.term), k.id"
).bindparams(bindparam("ids", expanding=True))
_KEYWORD = text(f"SELECT {_KEYWORD_COLUMNS} FROM keywords k WHERE k.id = :id")  # noqa: S608 — texto fijo

_INSERT_TOPIC = text(
    """
    INSERT INTO topics (owner_id, name, color, created_by)
    VALUES (:owner_id, :name, :color, :created_by)
    RETURNING id
    """
)
_UPDATE_TOPIC = text(
    """
    UPDATE topics SET name = :name, color = :color, updated_at = now()
    WHERE id = :id
    RETURNING id
    """
)
_DELETE_TOPIC = text("DELETE FROM topics WHERE id = :id RETURNING id")

_INSERT_KEYWORD = text(
    """
    INSERT INTO keywords (topic_id, owner_id, term, normalized, meaning, kind, created_by)
    VALUES (:topic_id, :owner_id, :term, :normalized, :meaning, :kind, :created_by)
    RETURNING id
    """
)
_UPDATE_KEYWORD = text(
    """
    UPDATE keywords SET term = :term, normalized = :normalized, meaning = :meaning, kind = :kind
    WHERE id = :id
    RETURNING id
    """
)
_DELETE_KEYWORD = text("DELETE FROM keywords WHERE id = :id RETURNING id")
_SHARE_KEYWORD = text(
    "UPDATE keywords SET owner_id = NULL WHERE id = :id AND owner_id IS NOT NULL RETURNING id"
)

# Las del equipo y las del dueño del audio, en temas del equipo o suyos.
_KEYWORDS_FOR = text(
    f"""
    SELECT {_KEYWORD_COLUMNS}
    FROM keywords k JOIN topics t ON t.id = k.topic_id
    WHERE (k.owner_id IS NULL OR k.owner_id = :owner_id)
      AND (t.owner_id IS NULL OR t.owner_id = :owner_id)
    ORDER BY k.id
    """  # noqa: S608 — _KEYWORD_COLUMNS es texto fijo de este módulo
)
_STYLES = text("SELECT id, name, color FROM topics WHERE id IN :ids").bindparams(
    bindparam("ids", expanding=True)
)


async def _audit(conn: AsyncConnection, audit: AuditEntry, entity: str, entity_id: int) -> None:
    await conn.execute(
        _AUDIT,
        {
            "user_id": audit.actor.user_id,
            "action": audit.action,
            "entity_type": entity,
            "entity_id": str(entity_id),
            "payload": json.dumps(dict(audit.payload), ensure_ascii=False, default=str),
            "ip": audit.actor.ip,
        },
    )


def _violates(error: IntegrityError, index: str) -> bool:
    # psycopg pone el nombre del índice en el mensaje del error.
    return index in str(error.orig)


def _topic_taken(name: str) -> TopicNameTakenError:
    return TopicNameTakenError(f"Ya hay un tema «{name}».", {"field": "name"})


def _keyword_taken(term: str) -> KeywordTakenError:
    return KeywordTakenError(f"«{term}» ya está en ese tema.", {"field": "term"})


def _keyword(row: RowMapping, names: dict[int, str]) -> Keyword:
    created_by = row["created_by"]
    return Keyword(
        id=row["id"],
        topic_id=row["topic_id"],
        owner_id=row["owner_id"],
        term=row["term"],
        normalized=row["normalized"],
        meaning=row["meaning"],
        kind=KeywordKind(row["kind"]),
        created_by_name=SYSTEM_NAME if created_by is None else names.get(created_by, ""),
        created_at=row["created_at"],
    )


class PostgresDictionary:
    """``DictionaryStore`` y ``KeywordSource`` en PostgreSQL.

    Args:
        engine: El engine de la API (con el contexto de cada petición) o del trabajador.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def topics(self) -> list[Topic]:
        """Los temas que ve quien pide, cada uno con las palabras que ve."""
        async with self._engine.begin() as conn:
            rows = list((await conn.execute(_TOPICS)).mappings())
            keywords = await _keywords_of(conn, [row["id"] for row in rows])
        return await self._topics(rows, keywords)

    async def topic(self, topic_id: int) -> Topic | None:
        """Un tema (``None`` si no existe o no lo ve)."""
        async with self._engine.begin() as conn:
            row = (await conn.execute(_TOPIC, {"id": topic_id})).mappings().one_or_none()
            if row is None:
                return None
            keywords = await _keywords_of(conn, [topic_id])
        return (await self._topics([row], keywords))[0]

    async def add_topic(
        self, owner_id: int | None, created_by: int, draft: TopicDraft, audit: AuditEntry
    ) -> Topic:
        """Crea un tema y su registro.

        Raises:
            TopicNameTakenError: Si ya hay uno con ese nombre en el mismo nivel.
        """
        try:
            async with self._engine.begin() as conn:
                topic_id = await conn.scalar(
                    _INSERT_TOPIC,
                    {
                        "owner_id": owner_id,
                        "name": draft.name,
                        "color": draft.color,
                        "created_by": created_by,
                    },
                )
                await _audit(conn, audit, ENTITY_TOPIC, topic_id)
        except IntegrityError as error:
            if _violates(error, _TOPIC_NAME_INDEX):
                raise _topic_taken(draft.name) from error
            raise
        return await self._topic_after_change(topic_id)

    async def update_topic(
        self, topic_id: int, draft: TopicDraft, audit: AuditEntry
    ) -> Topic | None:
        """Cambia nombre y color (``None`` si no lo puede cambiar).

        Raises:
            TopicNameTakenError: Si ya hay otro con ese nombre en el mismo nivel.
        """
        try:
            async with self._engine.begin() as conn:
                changed = await conn.scalar(
                    _UPDATE_TOPIC, {"id": topic_id, "name": draft.name, "color": draft.color}
                )
                if changed is None:
                    return None
                await _audit(conn, audit, ENTITY_TOPIC, topic_id)
        except IntegrityError as error:
            if _violates(error, _TOPIC_NAME_INDEX):
                raise _topic_taken(draft.name) from error
            raise
        return await self._topic_after_change(topic_id)

    async def delete_topic(self, topic_id: int, audit: AuditEntry) -> bool:
        """Borra el tema con sus palabras (los hallazgos guardados se quedan sin tema)."""
        async with self._engine.begin() as conn:
            if await conn.scalar(_DELETE_TOPIC, {"id": topic_id}) is None:
                return False
            await _audit(conn, audit, ENTITY_TOPIC, topic_id)
        return True

    async def keyword(self, keyword_id: int) -> Keyword | None:
        """Una palabra (``None`` si no existe o no la ve)."""
        async with self._engine.begin() as conn:
            row = (await conn.execute(_KEYWORD, {"id": keyword_id})).mappings().one_or_none()
        if row is None:
            return None
        names = await display_names(self._engine, _people([], [row]))
        return _keyword(row, names)

    async def add_keyword(
        self,
        topic_id: int,
        owner_id: int | None,
        created_by: int,
        draft: KeywordDraft,
        audit: AuditEntry,
    ) -> Keyword:
        """Agrega una palabra a un tema y su registro.

        Raises:
            KeywordTakenError: Si ya está en ese tema y nivel.
        """
        try:
            async with self._engine.begin() as conn:
                keyword_id = await conn.scalar(
                    _INSERT_KEYWORD,
                    {
                        "topic_id": topic_id,
                        "owner_id": owner_id,
                        "term": draft.term,
                        "normalized": draft.normalized,
                        "meaning": draft.meaning,
                        "kind": draft.kind.value,
                        "created_by": created_by,
                    },
                )
                await _audit(conn, audit, ENTITY_KEYWORD, keyword_id)
        except IntegrityError as error:
            if _violates(error, _KEYWORD_TERM_INDEX):
                raise _keyword_taken(draft.term) from error
            raise
        return await self._keyword_after_change(keyword_id)

    async def update_keyword(
        self, keyword_id: int, draft: KeywordDraft, audit: AuditEntry
    ) -> Keyword | None:
        """Cambia la palabra (``None`` si no la puede cambiar).

        Raises:
            KeywordTakenError: Si ya hay otra igual en ese tema y nivel.
        """
        try:
            async with self._engine.begin() as conn:
                changed = await conn.scalar(
                    _UPDATE_KEYWORD,
                    {
                        "id": keyword_id,
                        "term": draft.term,
                        "normalized": draft.normalized,
                        "meaning": draft.meaning,
                        "kind": draft.kind.value,
                    },
                )
                if changed is None:
                    return None
                await _audit(conn, audit, ENTITY_KEYWORD, keyword_id)
        except IntegrityError as error:
            if _violates(error, _KEYWORD_TERM_INDEX):
                raise _keyword_taken(draft.term) from error
            raise
        return await self._keyword_after_change(keyword_id)

    async def delete_keyword(self, keyword_id: int, audit: AuditEntry) -> bool:
        """Borra una palabra (``False`` si no la puede borrar)."""
        async with self._engine.begin() as conn:
            if await conn.scalar(_DELETE_KEYWORD, {"id": keyword_id}) is None:
                return False
            await _audit(conn, audit, ENTITY_KEYWORD, keyword_id)
        return True

    async def share_keyword(self, keyword_id: int, audit: AuditEntry) -> Keyword | None:
        """La pasa al equipo (``None`` si ya era del equipo o no se pudo).

        Raises:
            KeywordTakenError: Si el equipo ya tiene una igual en ese tema.
        """
        try:
            async with self._engine.begin() as conn:
                if await conn.scalar(_SHARE_KEYWORD, {"id": keyword_id}) is None:
                    return None
                await _audit(conn, audit, ENTITY_KEYWORD, keyword_id)
        except IntegrityError as error:
            if _violates(error, _KEYWORD_TERM_INDEX):
                msg = "El equipo ya tiene esa palabra en ese tema."
                raise KeywordTakenError(msg, {"field": "term"}) from error
            raise
        return await self._keyword_after_change(keyword_id)

    async def keywords_for(self, owner_id: int) -> list[Keyword]:
        """Las del equipo y las personales de ``owner_id`` (como el sistema)."""
        with as_system():
            async with self._engine.begin() as conn:
                rows = list((await conn.execute(_KEYWORDS_FOR, {"owner_id": owner_id})).mappings())
        # El análisis no muestra quién agregó cada una: no hace falta pedir nombres.
        return [_keyword(row, {}) for row in rows]

    async def topic_styles(self, topic_ids: list[int]) -> dict[int, tuple[str, str]]:
        """Nombre y color de cada tema (como el sistema)."""
        if not topic_ids:
            return {}
        with as_system():
            async with self._engine.begin() as conn:
                rows = (await conn.execute(_STYLES, {"ids": topic_ids})).mappings()
                return {row["id"]: (row["name"], row["color"]) for row in rows}

    async def _topic_after_change(self, topic_id: int) -> Topic:
        found = await self.topic(topic_id)
        if found is None:  # pragma: no cover - recién escrito en la misma petición
            msg = "El tema desapareció al guardarlo."
            raise RuntimeError(msg)
        return found

    async def _keyword_after_change(self, keyword_id: int) -> Keyword:
        found = await self.keyword(keyword_id)
        if found is None:  # pragma: no cover - recién escrita en la misma petición
            msg = "La palabra desapareció al guardarla."
            raise RuntimeError(msg)
        return found

    async def _topics(
        self, rows: Sequence[RowMapping], keywords: dict[int, list[RowMapping]]
    ) -> list[Topic]:
        all_keywords = [k for group in keywords.values() for k in group]
        names = await display_names(self._engine, _people(rows, all_keywords))
        return [
            Topic(
                id=row["id"],
                name=row["name"],
                color=row["color"],
                owner_id=row["owner_id"],
                owner_name="" if row["owner_id"] is None else names.get(row["owner_id"], ""),
                keywords=tuple(_keyword(k, names) for k in keywords.get(row["id"], [])),
            )
            for row in rows
        ]


def _people(topics: Sequence[RowMapping], keywords: Sequence[RowMapping]) -> set[int]:
    people = {row["owner_id"] for row in topics if row["owner_id"] is not None}
    people |= {row["created_by"] for row in keywords if row["created_by"] is not None}
    return people


async def _keywords_of(
    conn: AsyncConnection, topic_ids: Sequence[int]
) -> dict[int, list[RowMapping]]:
    if not topic_ids:
        return {}
    grouped: dict[int, list[RowMapping]] = {}
    for row in (await conn.execute(_KEYWORDS_OF, {"ids": list(topic_ids)})).mappings():
        grouped.setdefault(row["topic_id"], []).append(row)
    return grouped


# ── Lo que se lee de los audios ya analizados (F9, ADR-0012) ────────────────

ENTITY_SUGGESTION = "dictionary_suggestions"
# Cuántas anotaciones se leen para armar la bandeja: cada audio trae hasta
# 10, así que alcanza para los 500 audios más recientes (decisión de la F9).
_RAW_SUGGESTIONS_LIMIT = 5000

# La política de findings deja leer un hallazgo si se ve su audio.
_USAGE = text(
    """
    SELECT f.topic_id, f.term, count(DISTINCT f.audio_id) AS audios
    FROM findings f
    WHERE f.topic_id IS NOT NULL
    GROUP BY f.topic_id, f.term
    """
)
# Igual con analyses: solo salen las de los audios que ve quien pide.
_RAW_SUGGESTIONS = text(
    """
    SELECT an.audio_id, s ->> 'term' AS term, coalesce(s ->> 'meaning', '') AS meaning
    FROM analyses an
    CROSS JOIN LATERAL jsonb_array_elements(an.insight -> 'code_suggestions') AS s
    WHERE an.insight IS NOT NULL AND s ->> 'term' IS NOT NULL
    ORDER BY an.analyzed_at DESC, an.audio_id DESC
    LIMIT :limit
    """
)
_DISMISSED = text("SELECT normalized FROM dismissed_suggestions WHERE user_id = :user_id")
_DISMISS = text(
    """
    INSERT INTO dismissed_suggestions (user_id, normalized, term)
    VALUES (:user_id, :normalized, :term)
    ON CONFLICT (user_id, normalized) DO NOTHING
    RETURNING user_id
    """
)


class PostgresDictionaryInsights:
    """``DictionaryInsightsStore`` en PostgreSQL, a nombre de quien pide.

    Args:
        engine: El engine de la API (con el contexto de cada petición).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def usage(self) -> list[KeywordUsage]:
        """En cuántos de los audios que ve salió cada palabra de cada tema."""
        async with self._engine.begin() as conn:
            rows = (await conn.execute(_USAGE)).mappings()
            return [KeywordUsage(row["topic_id"], row["term"], row["audios"]) for row in rows]

    async def raw_suggestions(self) -> list[RawSuggestion]:
        """Las posibles claves anotadas en sus audios, de la más reciente a la más vieja."""
        async with self._engine.begin() as conn:
            rows = (
                await conn.execute(_RAW_SUGGESTIONS, {"limit": _RAW_SUGGESTIONS_LIMIT})
            ).mappings()
            return [RawSuggestion(row["audio_id"], row["term"], row["meaning"]) for row in rows]

    async def dismissed(self, user_id: int) -> frozenset[str]:
        """Las formas normalizadas que esa persona descartó."""
        async with self._engine.begin() as conn:
            rows = await conn.execute(_DISMISSED, {"user_id": user_id})
            return frozenset(row[0] for row in rows)

    async def dismiss(self, user_id: int, normalized: str, term: str, audit: AuditEntry) -> None:
        """Guarda lo descartado y su registro (si ya estaba, no repite el registro)."""
        async with self._engine.begin() as conn:
            saved = await conn.scalar(
                _DISMISS, {"user_id": user_id, "normalized": normalized, "term": term}
            )
            if saved is not None:
                await _audit(conn, audit, ENTITY_SUGGESTION, user_id)
