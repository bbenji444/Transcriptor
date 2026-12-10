"""Los audios y su transcripción en PostgreSQL (F3, migración 0002).

Dos clases sobre las mismas tablas:

- ``PostgresAudioStore`` (``AudioStore``): lo que pide la API, con el
  contexto de la persona (``access_scope``). La seguridad por filas decide
  qué audios ve: los suyos, los de carpetas compartidas con ella y, si es
  superusuario, todos. Cambiar o borrar solo toca los propios
  (``user_id = :user_id``): la base deja escribir al superusuario en
  todas las filas, pero ni así se cambia un audio ajeno.
- ``PostgresAudioJobs`` (``AudioJobs``): la cola del trabajador, como el
  sistema. Toma el siguiente audio con ``FOR UPDATE SKIP LOCKED``: dos
  trabajadores nunca toman el mismo.

El nombre de quien subió el audio sale de ``users``, que una persona normal
no puede leer; se pide aparte, como el sistema, y solo el nombre.

Cada cambio deja su registro en ``audit_log`` en la misma transacción.

No hace: no decide quién puede qué ni toca los archivos (casos de uso y
``AudioVault``).
"""

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import RowMapping, bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.persistence.access_scope import as_system
from app.application.audit import AuditEntry
from app.application.ports.audios import AudioFile, AudioFilter, ExpiredFile
from app.domain.audios import (
    ACTIVE_STATUSES,
    Audio,
    AudioDetail,
    AudioJob,
    AudioStatus,
    NewAudio,
)
from app.domain.transcription import Segment, Transcript

ENTITY_AUDIO = "audios"
# Lo que se busca por nombre: los comodines de LIKE se toman literales.
_LIKE_ESCAPE = str.maketrans({"%": r"\%", "_": r"\_", "\\": r"\\"})

_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)

_COLUMNS = """
    a.id, a.user_id, a.case_id, a.name, a.mime_type, a.size_bytes, a.duration_seconds,
    a.status, a.cost, a.engine, a.language, a.speakers, a.error, a.attempts,
    a.created_at, a.finished_at, a.purge_at, a.file_deleted_at
"""

_INSERT = text(
    """
    INSERT INTO audios (user_id, case_id, name, mime_type, size_bytes, duration_seconds,
                        sha256, storage_key, cost, purge_at)
    VALUES (:user_id, :case_id, :name, :mime_type, :size_bytes, :duration_seconds,
            :sha256, :storage_key, :cost, :purge_at)
    RETURNING id
    """
)

_ONE = text(f"SELECT {_COLUMNS} FROM audios a WHERE a.id = :id")  # noqa: S608 — _COLUMNS es texto fijo

_RESERVED = text("SELECT cost FROM audios WHERE user_id = :user_id AND status = ANY(:statuses)")

_OWNS_CASE = text(
    "SELECT EXISTS (SELECT 1 FROM cases WHERE id = :case_id AND user_id = :user_id "
    "AND deleted_at IS NULL)"
)

# Los filtros vacíos no filtran: un solo texto para todas las combinaciones.
_LIST = text(
    f"""
    SELECT {_COLUMNS}
    FROM audios a
    WHERE (cardinality(CAST(:statuses AS text[])) = 0 OR a.status = ANY(:statuses))
      AND (CAST(:case_id AS bigint) IS NULL OR a.case_id = :case_id)
      AND (NOT :mine OR a.user_id = :user_id)
      AND (CAST(:pattern AS text) IS NULL OR a.name ILIKE :pattern ESCAPE '\\')
      AND (CAST(:before_id AS bigint) IS NULL OR a.id < :before_id)
    ORDER BY a.id DESC
    LIMIT :n
    """  # noqa: S608 — _COLUMNS es texto fijo de este módulo
)

_SEGMENTS = text(
    """
    SELECT speaker, start_seconds, end_seconds, text
    FROM transcript_segments
    WHERE audio_id = :id
    ORDER BY position
    """
)

_FILE = text("SELECT storage_key, mime_type, file_deleted_at FROM audios WHERE id = :id")

_UPDATE = text(
    """
    UPDATE audios SET name = :name, case_id = :case_id
    WHERE id = :id AND user_id = :user_id
    RETURNING id
    """
)

_RETRY = text(
    """
    UPDATE audios
    SET status = 'queued', error = '', attempts = 0, retry_at = NULL,
        started_at = NULL, finished_at = NULL
    WHERE id = :id AND user_id = :user_id AND status = 'failed'
    RETURNING id
    """
)

_DELETE = text("DELETE FROM audios WHERE id = :id AND user_id = :user_id RETURNING storage_key")

_NAMES = text("SELECT id, display_name FROM users WHERE id IN :ids").bindparams(
    bindparam("ids", expanding=True)
)

# --- cola del trabajador ----------------------------------------------------------------

# SKIP LOCKED: si otro trabajador ya tomó el primero, este toma el siguiente.
_CLAIM = text(
    """
    UPDATE audios a
    SET status = 'transcribing', started_at = now(), attempts = a.attempts + 1,
        retry_at = NULL
    FROM users u
    WHERE a.id = (
        SELECT id FROM audios
        WHERE status = 'queued' AND (retry_at IS NULL OR retry_at <= :now)
        ORDER BY id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
      AND u.id = a.user_id
    RETURNING a.id, a.user_id, u.role = 'superuser' AS is_superuser, a.mime_type,
              a.storage_key, a.cost, a.attempts
    """
)

_FINISH = text(
    """
    UPDATE audios
    SET status = :status, engine = :engine, language = :language, speakers = :speakers,
        error = '', finished_at = now()
    WHERE id = :id
    """
)

_CLEAR_SEGMENTS = text("DELETE FROM transcript_segments WHERE audio_id = :id")

_ADD_SEGMENT = text(
    """
    INSERT INTO transcript_segments (audio_id, position, speaker, start_seconds, end_seconds, text)
    VALUES (:audio_id, :position, :speaker, :start, :end, :text)
    """
)

_FAIL = text(
    "UPDATE audios SET status = 'failed', error = :error, finished_at = now() WHERE id = :id"
)

_POSTPONE = text(
    """
    UPDATE audios SET status = 'queued', error = :error, retry_at = :retry_at, started_at = NULL
    WHERE id = :id
    """
)

_RELEASE = text(
    """
    UPDATE audios SET status = 'queued', started_at = NULL
    WHERE status IN ('transcribing', 'analyzing') AND started_at < :before
    RETURNING id
    """
)

_EXPIRED = text(
    """
    SELECT id, storage_key FROM audios
    WHERE file_deleted_at IS NULL AND purge_at <= :now
    ORDER BY purge_at
    LIMIT :n
    """
)

_PURGED = text("UPDATE audios SET file_deleted_at = now() WHERE id = :id")


async def _audit(conn: AsyncConnection, audit: AuditEntry, entity_id: int) -> None:
    await conn.execute(
        _AUDIT,
        {
            "user_id": audit.actor.user_id,
            "action": audit.action,
            "entity_type": ENTITY_AUDIO,
            "entity_id": str(entity_id),
            "payload": json.dumps(dict(audit.payload), ensure_ascii=False, default=str),
            "ip": audit.actor.ip,
        },
    )


def _audio(row: RowMapping, names: dict[int, str]) -> Audio:
    return Audio(
        id=row["id"],
        user_id=row["user_id"],
        owner_name=names.get(row["user_id"], ""),
        case_id=row["case_id"],
        name=row["name"],
        mime_type=row["mime_type"],
        size_bytes=row["size_bytes"],
        duration_seconds=row["duration_seconds"],
        status=AudioStatus(row["status"]),
        cost=row["cost"],
        engine=row["engine"],
        language=row["language"],
        speakers=row["speakers"],
        error=row["error"],
        attempts=row["attempts"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
        purge_at=row["purge_at"],
        file_deleted_at=row["file_deleted_at"],
    )


async def display_names(engine: AsyncEngine, user_ids: Iterable[int]) -> dict[int, str]:
    """Los nombres para mostrar de unas personas (solo el nombre, como el sistema).

    Args:
        engine: La base.
        user_ids: Las personas.

    Returns:
        Nombre por id.
    """
    ids = sorted(set(user_ids))
    if not ids:
        return {}
    with as_system():
        async with engine.begin() as conn:
            rows = (await conn.execute(_NAMES, {"ids": ids})).mappings()
            return {row["id"]: row["display_name"] for row in rows}


class PostgresAudioStore:
    """``AudioStore`` en PostgreSQL, a nombre de quien pide.

    Args:
        engine: El engine de la API (con el contexto de cada petición).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, new: NewAudio, storage_key: str, audit: AuditEntry) -> Audio:
        """Guarda el audio en cola con su registro de bitácora."""
        async with self._engine.begin() as conn:
            audio_id = await conn.scalar(
                _INSERT,
                {
                    "user_id": new.user_id,
                    "case_id": new.case_id,
                    "name": new.name,
                    "mime_type": new.mime_type,
                    "size_bytes": new.size_bytes,
                    "duration_seconds": new.duration_seconds,
                    "sha256": new.sha256,
                    "storage_key": storage_key,
                    "cost": new.cost,
                    "purge_at": new.purge_at,
                },
            )
            await _audit(conn, audit, audio_id)
            row = (await conn.execute(_ONE, {"id": audio_id})).mappings().one()
        return _audio(row, await display_names(self._engine, [new.user_id]))

    async def reserved_costs(self, user_id: int) -> list[int]:
        """Lo que costarán los audios de la persona que aún no terminan."""
        statuses = sorted(str(status) for status in ACTIVE_STATUSES)
        async with self._engine.begin() as conn:
            result = await conn.execute(_RESERVED, {"user_id": user_id, "statuses": statuses})
            return [int(cost) for cost in result.scalars()]

    async def owns_case(self, user_id: int, case_id: int) -> bool:
        """Si la carpeta es de la persona y no está borrada."""
        async with self._engine.begin() as conn:
            return bool(await conn.scalar(_OWNS_CASE, {"user_id": user_id, "case_id": case_id}))

    async def find(self, user_id: int, wanted: AudioFilter) -> list[Audio]:
        """Los audios que ve la persona, del más nuevo al más viejo."""
        text_filter = wanted.text.strip()
        params: dict[str, Any] = {
            "statuses": sorted(str(status) for status in wanted.statuses),
            "case_id": wanted.case_id,
            "mine": wanted.mine,
            "user_id": user_id,
            "pattern": f"%{text_filter.translate(_LIKE_ESCAPE)}%" if text_filter else None,
            "before_id": wanted.before_id,
            "n": wanted.limit,
        }
        async with self._engine.begin() as conn:
            rows = list((await conn.execute(_LIST, params)).mappings())
        names = await display_names(self._engine, (row["user_id"] for row in rows))
        return [_audio(row, names) for row in rows]

    async def get(self, audio_id: int) -> AudioDetail | None:
        """Un audio con su transcripción, si la persona lo ve."""
        async with self._engine.begin() as conn:
            row = (await conn.execute(_ONE, {"id": audio_id})).mappings().one_or_none()
            if row is None:
                return None
            segments = tuple(
                Segment(s["speaker"], s["start_seconds"], s["end_seconds"], s["text"])
                for s in (await conn.execute(_SEGMENTS, {"id": audio_id})).mappings()
            )
        names = await display_names(self._engine, [row["user_id"]])
        return AudioDetail(_audio(row, names), segments)

    async def file_of(self, audio_id: int) -> AudioFile | None:
        """El archivo de un audio, si la persona lo ve."""
        async with self._engine.begin() as conn:
            row = (await conn.execute(_FILE, {"id": audio_id})).mappings().one_or_none()
        if row is None:
            return None
        return AudioFile(row["storage_key"], row["mime_type"], row["file_deleted_at"] is not None)

    async def log(self, audio_id: int, audit: AuditEntry) -> None:
        """Deja un registro en la bitácora."""
        async with self._engine.begin() as conn:
            await _audit(conn, audit, audio_id)

    async def update(
        self, audio_id: int, user_id: int, name: str, case_id: int | None, audit: AuditEntry
    ) -> Audio | None:
        """Cambia el nombre o la carpeta de un audio de ``user_id``."""
        async with self._engine.begin() as conn:
            changed = await conn.scalar(
                _UPDATE, {"id": audio_id, "user_id": user_id, "name": name, "case_id": case_id}
            )
            if changed is None:
                return None
            await _audit(conn, audit, audio_id)
            row = (await conn.execute(_ONE, {"id": audio_id})).mappings().one()
        return _audio(row, await display_names(self._engine, [row["user_id"]]))

    async def retry(self, audio_id: int, user_id: int, audit: AuditEntry) -> Audio | None:
        """Vuelve a poner en cola un audio de ``user_id`` que falló."""
        async with self._engine.begin() as conn:
            changed = await conn.scalar(_RETRY, {"id": audio_id, "user_id": user_id})
            if changed is None:
                return None
            await _audit(conn, audit, audio_id)
            row = (await conn.execute(_ONE, {"id": audio_id})).mappings().one()
        return _audio(row, await display_names(self._engine, [row["user_id"]]))

    async def delete(self, audio_id: int, user_id: int, audit: AuditEntry) -> str | None:
        """Borra un audio de ``user_id`` y su texto; devuelve el archivo a borrar."""
        async with self._engine.begin() as conn:
            row = (
                (await conn.execute(_DELETE, {"id": audio_id, "user_id": user_id}))
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            await _audit(conn, audit, audio_id)
        return str(row["storage_key"])


class PostgresAudioJobs:
    """``AudioJobs``: la cola, como el sistema.

    Args:
        engine: Un engine sin contexto de persona (el del trabajador), o el
            de la API: todo corre dentro de ``as_system``.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def claim(self, now: datetime) -> AudioJob | None:
        """Toma el siguiente audio en cola."""
        with as_system():
            async with self._engine.begin() as conn:
                row = (await conn.execute(_CLAIM, {"now": now})).mappings().one_or_none()
        if row is None:
            return None
        return AudioJob(
            id=row["id"],
            user_id=row["user_id"],
            is_superuser=bool(row["is_superuser"]),
            mime_type=row["mime_type"],
            storage_key=row["storage_key"],
            cost=row["cost"],
            attempts=row["attempts"],
        )

    async def finish(
        self, audio_id: int, transcript: Transcript, status: AudioStatus = AudioStatus.DONE
    ) -> None:
        """Guarda la transcripción (reemplaza la de antes) y la etapa siguiente."""
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(_CLEAR_SEGMENTS, {"id": audio_id})
                if transcript.segments:
                    await conn.execute(_ADD_SEGMENT, _segment_rows(audio_id, transcript.segments))
                await conn.execute(
                    _FINISH,
                    {
                        "id": audio_id,
                        "status": str(status),
                        "engine": transcript.engine,
                        "language": transcript.language,
                        "speakers": len(transcript.speakers),
                    },
                )

    async def fail(self, audio_id: int, message: str) -> None:
        """Marca el audio como fallido."""
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(_FAIL, {"id": audio_id, "error": message})

    async def postpone(self, audio_id: int, retry_at: datetime, message: str) -> None:
        """Lo regresa a la cola para reintentar después."""
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(
                    _POSTPONE, {"id": audio_id, "retry_at": retry_at, "error": message}
                )

    async def release_stale(self, started_before: datetime) -> list[int]:
        """Regresa a la cola los que quedaron a medias."""
        with as_system():
            async with self._engine.begin() as conn:
                result = await conn.execute(_RELEASE, {"before": started_before})
                return [int(audio_id) for audio_id in result.scalars()]

    async def expired(self, now: datetime, limit: int) -> list[ExpiredFile]:
        """Archivos que ya pasaron sus días de guarda."""
        with as_system():
            async with self._engine.begin() as conn:
                rows = (await conn.execute(_EXPIRED, {"now": now, "n": limit})).mappings()
                return [ExpiredFile(row["id"], row["storage_key"]) for row in rows]

    async def mark_purged(self, audio_id: int, audit: AuditEntry) -> None:
        """Anota que el archivo se borró, con su registro."""
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(_PURGED, {"id": audio_id})
                await _audit(conn, audit, audio_id)


def _segment_rows(audio_id: int, segments: Sequence[Segment]) -> list[dict[str, object]]:
    return [
        {
            "audio_id": audio_id,
            "position": position,
            "speaker": segment.speaker,
            "start": segment.start,
            "end": max(segment.end, segment.start),
            "text": segment.text,
        }
        for position, segment in enumerate(segments)
    ]
