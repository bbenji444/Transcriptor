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

El análisis de la IA (``analyses.insight``) y las palabras dudosas
(``transcript_segments.doubts``) van como JSONB (F7, migración 0004); su forma
vive en ``insight_json.py``.

«Volver a transcribir» (F7) regresa un audio listo a la cola con
``redo_requested_at`` y ``redo_charge`` (si se cobra). Su texto de antes se
queda hasta que el nuevo esté listo; si falla, el audio regresa a listo con
ese texto. Al terminar se borra el análisis viejo, que apuntaba a los
renglones de antes.

La corrección a mano (F7, parte 2; migración 0005) corre con el contexto de
quien corrige: la política ``transcript_segments_edit`` deja a la dueña y al
superusuario. En una sola transacción revisa que el audio siga listo (y lo
pide para volver a analizar), cambia el renglón solo si su texto sigue
siendo el que la persona tenía en pantalla, recuenta los hablantes y anota
en la bitácora; si algo no cuadra no escribe nada. El texto de la máquina se
copia a ``original_*`` la primera vez y ahí se queda. «Unir letras» y
«Separar» (ADR-0008) cambian la letra de varios renglones con las mismas
reglas, en una transacción y solo si los renglones siguen siendo los que se
revisaron.

No hace: no decide quién puede qué ni toca los archivos (casos de uso y
``AudioVault``).
"""

import json
import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import RowMapping, TextClause, bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.adapters.persistence.access_scope import as_system
from app.adapters.persistence.insight_json import (
    doubts_from_json,
    doubts_to_json,
    insight_from_json,
    insight_to_json,
    joins_from_json,
    joins_to_json,
)
from app.application.audit import AuditEntry
from app.application.ports.audios import (
    AudioFile,
    AudioFilter,
    ExpiredFile,
    SegmentChange,
    SpeakerMerge,
    SpeakerSplit,
)
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel, TopicResult
from app.domain.audios import (
    ACTIVE_STATUSES,
    AnalysisJob,
    Audio,
    AudioDetail,
    AudioJob,
    AudioStatus,
    NewAudio,
)
from app.domain.insight import AiInsight
from app.domain.joining import (
    JOINER,
    insight_after_join,
    insight_after_unjoin,
    join_segments,
    unjoin_segment,
)
from app.domain.transcription import ManualEdit, Segment, Transcript

logger = logging.getLogger(__name__)


class _NotWrittenError(Exception):
    """Algo no cuadró a media corrección: la transacción se deshace."""


ENTITY_AUDIO = "audios"
# Lo que se busca por nombre: los comodines de LIKE se toman literales.
_LIKE_ESCAPE = str.maketrans({"%": r"\%", "_": r"\_", "\\": r"\\"})

_AUDIT = text(
    "INSERT INTO audit_log (user_id, action, entity_type, entity_id, payload, ip) "
    "VALUES (:user_id, :action, :entity_type, :entity_id, CAST(:payload AS jsonb), "
    "CAST(:ip AS inet))"
)

# El análisis (F4) se une a cada audio: la lista muestra su nivel y sus temas,
# y el título y la categoría de la IA (F7, sin índice: no se filtra por ellos;
# la valoración sí se filtra desde la F9 y tiene el suyo, migración 0008).
# La política de analyses deja leerlo si se ve su audio.
_COLUMNS = """
    a.id, a.user_id, a.case_id, a.name, a.mime_type, a.size_bytes, a.duration_seconds,
    a.status, a.cost, a.engine, a.language, a.speakers, a.error, a.attempts,
    a.created_at, a.finished_at, a.purge_at, a.file_deleted_at, a.analysis_requested_at,
    an.level AS interest_level, an.label AS interest_label, an.topics AS interest_topics,
    coalesce(an.finding_count, 0) AS finding_count,
    coalesce(an.insight #>> '{subject,title}', '') AS subject,
    an.insight ->> 'category' AS category,
    an.insight ->> 'ai_level' AS ai_level,
    a.redo_requested_at, a.speaker_names
"""
_FROM = "audios a LEFT JOIN analyses an ON an.audio_id = a.id"

_INSERT = text(
    """
    INSERT INTO audios (user_id, case_id, name, mime_type, size_bytes, duration_seconds,
                        sha256, storage_key, cost, purge_at)
    VALUES (:user_id, :case_id, :name, :mime_type, :size_bytes, :duration_seconds,
            :sha256, :storage_key, :cost, :purge_at)
    RETURNING id
    """
)

_ONE = text(f"SELECT {_COLUMNS} FROM {_FROM} WHERE a.id = :id")  # noqa: S608 — texto fijo

# Volver a transcribir sin cobro (un superusuario en un audio ajeno) no aparta
# créditos de la dueña.
_RESERVED = text(
    """
    SELECT cost FROM audios
    WHERE user_id = :user_id AND status = ANY(:statuses)
      AND (redo_requested_at IS NULL OR redo_charge)
    """
)

_OWNS_CASE = text(
    "SELECT EXISTS (SELECT 1 FROM cases WHERE id = :case_id AND user_id = :user_id "
    "AND deleted_at IS NULL)"
)

# Los filtros vacíos no filtran: un solo texto para todas las combinaciones.
_LIST = text(
    f"""
    SELECT {_COLUMNS}
    FROM {_FROM}
    WHERE (cardinality(CAST(:statuses AS text[])) = 0 OR a.status = ANY(:statuses))
      AND (CAST(:case_id AS bigint) IS NULL OR a.case_id = :case_id)
      AND (NOT :mine OR a.user_id = :user_id)
      AND (CAST(:pattern AS text) IS NULL OR a.name ILIKE :pattern ESCAPE '\\')
      AND (cardinality(CAST(:interest AS text[])) = 0 OR an.label = ANY(:interest))
      AND (cardinality(CAST(:valuation AS text[])) = 0
           OR an.insight ->> 'ai_level' = ANY(:valuation))
      AND (CAST(:before_id AS bigint) IS NULL OR a.id < :before_id)
    ORDER BY a.id DESC
    LIMIT :n
    """  # noqa: S608 — _COLUMNS y _FROM son texto fijo de este módulo
)

_ANALYSIS = text(
    """
    SELECT level, label, summary, summary_engine, topics, analyzed_at, insight
    FROM analyses WHERE audio_id = :id
    """
)

_FINDINGS = text(
    """
    SELECT segment, start_char, end_char, seconds, term, meaning, topic_id, topic_name,
           topic_color
    FROM findings WHERE audio_id = :id
    ORDER BY position
    """
)

# Solo los ya transcritos; la seguridad por filas deja pedirlo a su dueño y al
# superusuario.
_REQUEST_ANALYSIS = text(
    """
    UPDATE audios SET analysis_requested_at = now()
    WHERE id = :id AND status = 'done'
    RETURNING id
    """
)

_REQUEST_ANALYSIS_ALL = text(
    """
    UPDATE audios SET analysis_requested_at = now()
    WHERE status = 'done' AND (CAST(:owner_id AS bigint) IS NULL OR user_id = :owner_id)
    RETURNING id
    """
)

# Lo que se lee de cada renglón (con su corrección, F7).
_SEGMENT_COLUMNS = """
    speaker, start_seconds, end_seconds, text, doubts,
    original_text, original_speaker, edited_by, edited_at, changed_at, joined_parts
"""

_SEGMENTS = text(
    f"""
    SELECT {_SEGMENT_COLUMNS}
    FROM transcript_segments
    WHERE audio_id = :id
    ORDER BY position
    """  # noqa: S608 — _SEGMENT_COLUMNS es texto fijo de este módulo
)

# --- corrección a mano (F7, parte 2) ---------------------------------------------------

# Solo un audio listo y sin «volver a transcribir» pendiente; lo pide para
# volver a analizar (sin cobro, como la F4). Bloquea el audio: el trabajador
# revisa esta marca antes de guardar un análisis (save_analysis).
# El nombre de un participante (16/12/2026): solo con el audio listo y sin
# «Volver a transcribir» pendiente, como las correcciones. No pide volver a
# analizar: el nombre no cambia el texto. Vacío quita la llave.
_NAME_SPEAKER = text(
    """
    UPDATE audios
    SET speaker_names = CASE
        WHEN :name = '' THEN speaker_names - CAST(:letter AS text)
        ELSE jsonb_set(speaker_names, ARRAY[CAST(:letter AS text)], to_jsonb(CAST(:name AS text)))
    END
    WHERE id = :id AND status = 'done' AND redo_requested_at IS NULL
    RETURNING id
    """
)

_EDIT_AUDIO = text(
    """
    UPDATE audios SET analysis_requested_at = now()
    WHERE id = :id AND status = 'done' AND redo_requested_at IS NULL
    RETURNING id
    """
)

# A la derecha del SET las columnas tienen el valor de antes: la primera
# corrección (edited_at vacío) copia lo de la máquina; las demás no lo tocan.
# Lo que no se corrige llega en NULL y se queda como está en la base (no
# como se leyó antes): así no se revierte un cambio que entró en medio. El
# choque optimista revisa el texto y el hablante que había en pantalla.
_EDIT_SEGMENT = text(
    f"""
    UPDATE transcript_segments
    SET original_text = CASE WHEN edited_at IS NULL THEN text ELSE original_text END,
        original_speaker = CASE WHEN edited_at IS NULL THEN speaker ELSE original_speaker END,
        text = coalesce(CAST(:text AS text), text),
        speaker = coalesce(CAST(:speaker AS text), speaker),
        edited_by = :editor, edited_at = now(),
        doubts = CASE WHEN CAST(:text AS text) IS NULL THEN doubts ELSE '[]'::jsonb END
    WHERE audio_id = :id AND position = :position
      AND text = :base_text AND speaker = :base_speaker
    RETURNING {_SEGMENT_COLUMNS}
    """  # noqa: S608 — _SEGMENT_COLUMNS es texto fijo de este módulo
)

# Las dudas eran del texto de la máquina: se quedan solo si el texto no cambió.
_RESTORE_SEGMENT = text(
    f"""
    UPDATE transcript_segments
    SET text = coalesce(original_text, text), speaker = coalesce(original_speaker, speaker),
        doubts = CASE WHEN coalesce(original_text, text) = text THEN doubts ELSE '[]'::jsonb END,
        original_text = NULL, original_speaker = NULL, edited_by = NULL, edited_at = NULL
    WHERE audio_id = :id AND position = :position AND edited_at IS NOT NULL
    RETURNING {_SEGMENT_COLUMNS}
    """  # noqa: S608 — _SEGMENT_COLUMNS es texto fijo de este módulo
)

# --- «Unir letras» y «Separar» (F7, parte 2; ADR-0008) ---------------------------------

# Cambiar la letra de un renglón como corrección a mano (``reassign`` del
# dominio): la primera vez se copia lo de la máquina y después no se toca; el
# texto y las dudas se quedan. Si el renglón queda igual que lo de la máquina
# (texto y letra originales), deja de contar como corregido: así unir y luego
# separar lo deja como estaba. A la derecha del SET todo es el valor de antes.
_BACK_TO_MACHINE = (
    "(edited_at IS NOT NULL AND text = coalesce(original_text, text) "
    "AND CAST(:target AS text) = coalesce(original_speaker, speaker))"
)
_REASSIGN = f"""
    original_text = CASE WHEN {_BACK_TO_MACHINE} THEN NULL
        WHEN edited_at IS NULL THEN text ELSE original_text END,
    original_speaker = CASE WHEN {_BACK_TO_MACHINE} THEN NULL
        WHEN edited_at IS NULL THEN speaker ELSE original_speaker END,
    edited_by = CASE WHEN {_BACK_TO_MACHINE} THEN NULL ELSE CAST(:editor AS bigint) END,
    edited_at = CASE WHEN {_BACK_TO_MACHINE} THEN NULL ELSE now() END,
    speaker = :target
"""

# Unir: los renglones de la letra que se une, solo si siguen siendo de ella y
# la otra letra sigue teniendo renglones (si alguien la unió con una tercera
# en medio, no se revive).
_MERGE_SPEAKERS = text(
    f"""
    UPDATE transcript_segments
    SET {_REASSIGN}
    WHERE audio_id = :id AND position = ANY(CAST(:positions AS integer[]))
      AND speaker = :source
      AND EXISTS (SELECT 1 FROM transcript_segments t
                  WHERE t.audio_id = :id AND t.speaker = :target)
    RETURNING position
    """  # noqa: S608 — _REASSIGN es texto fijo de este módulo
)

# Lo que quedó de la letra unida: si otra persona le pasó un renglón en medio,
# la unión no está completa y se deshace.
_LEFT_BEHIND = text(
    "SELECT EXISTS (SELECT 1 FROM transcript_segments WHERE audio_id = :id AND speaker = :letter)"
)

# Separar: los que la máquina le puso a la letra y hoy están en otra.
_SPLIT_SPEAKER = text(
    f"""
    UPDATE transcript_segments
    SET {_REASSIGN}
    WHERE audio_id = :id AND position = ANY(CAST(:positions AS integer[]))
      AND edited_at IS NOT NULL AND original_speaker = :target AND speaker <> :target
    RETURNING position
    """  # noqa: S608 — _REASSIGN es texto fijo de este módulo
)

# Lo que quedó fuera de la letra separada: si otra persona movió otro renglón
# suyo en medio, la separación no está completa y se deshace.
_STILL_AWAY = text(
    "SELECT EXISTS (SELECT 1 FROM transcript_segments WHERE audio_id = :id "
    "AND edited_at IS NOT NULL AND original_speaker = :letter AND speaker <> :letter)"
)

# --- «Unir con el siguiente» y «Separar» renglones (F8; ADR-0009) -----------------------

# Unir y separar borran e insertan renglones, recorren posiciones y
# reacomodan los hallazgos y el análisis: solo lo puede el sistema (políticas
# de la 0002 y la 0003, disparador de la 0005). La transacción empieza a
# nombre de la persona (``_EDIT_AUDIO`` bloquea el audio y solo pasa si es su
# dueña o un superusuario) y después sigue como sistema, solo hasta que termina.
_AS_SYSTEM = text("SELECT set_config('app.role', 'system', true)")

_LOCK_SEGMENTS = text(
    f"""
    SELECT id, position, {_SEGMENT_COLUMNS}
    FROM transcript_segments
    WHERE audio_id = :id AND position = ANY(CAST(:positions AS integer[]))
    ORDER BY position
    FOR UPDATE
    """  # noqa: S608 — _SEGMENT_COLUMNS es texto fijo de este módulo
)

# El renglón que se queda, con su estado completo (el inicio no cambia).
_PUT_SEGMENT = text(
    """
    UPDATE transcript_segments
    SET speaker = :speaker, end_seconds = :end, text = :text, doubts = CAST(:doubts AS jsonb),
        original_text = :original_text, original_speaker = :original_speaker,
        edited_by = :edited_by, edited_at = :edited_at, joined_parts = CAST(:joins AS jsonb)
    WHERE id = :segment_id
    """
)

_DROP_SEGMENT = text("DELETE FROM transcript_segments WHERE id = :segment_id")

# El renglón que regresa al separar: cambió ahora (sus hallazgos no se marcan
# hasta rehacer el análisis).
_ADD_BACK_SEGMENT = text(
    """
    INSERT INTO transcript_segments (audio_id, position, speaker, start_seconds, end_seconds,
                                     text, doubts, original_text, original_speaker, edited_by,
                                     edited_at, changed_at, joined_parts)
    VALUES (:id, :position, :speaker, :start, :end, :text, CAST(:doubts AS jsonb),
            :original_text, :original_speaker, :edited_by, :edited_at, now(),
            CAST(:joins AS jsonb))
    """
)

# Recorrer los renglones de abajo en dos pasos: el índice único de
# (audio, posición) se revisa renglón por renglón, así que primero salen a
# números negativos (que nadie usa) y luego regresan ya recorridos.
_LIFT_BELOW = text(
    "UPDATE transcript_segments SET position = -position WHERE audio_id = :id AND position > :after"
)
_DROP_BELOW = text(
    "UPDATE transcript_segments SET position = -position + :shift "
    "WHERE audio_id = :id AND position < 0"
)

# Los hallazgos del renglón absorbido pasan al unido, con sus letras recorridas.
_FINDINGS_INTO_JOINED = text(
    """
    UPDATE findings
    SET segment = :position, start_char = start_char + :offset, end_char = end_char + :offset
    WHERE audio_id = :id AND segment = :position + 1
    """
)
_FINDINGS_SHIFT = text(
    "UPDATE findings SET segment = segment + :shift WHERE audio_id = :id AND segment > :after"
)
_INSIGHT_FOR_UPDATE = text("SELECT insight FROM analyses WHERE audio_id = :id FOR UPDATE")
_PUT_INSIGHT = text("UPDATE analyses SET insight = CAST(:insight AS jsonb) WHERE audio_id = :id")

# Un hablante nuevo («C») o uno que ya no dice nada cambian la cuenta.
_COUNT_SPEAKERS = text(
    """
    UPDATE audios
    SET speakers = (SELECT count(DISTINCT speaker) FROM transcript_segments WHERE audio_id = :id)
    WHERE id = :id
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

# Solo desde listo y con su archivo. La seguridad por filas deja a su dueña y
# al superusuario. Se borra un «volver a analizar» pendiente: el texto nuevo se
# analiza al terminar.
_REQUEST_REDO = text(
    """
    UPDATE audios
    SET status = 'queued', redo_requested_at = now(), redo_charge = :charge, error = '',
        attempts = 0, retry_at = NULL, started_at = NULL, analysis_requested_at = NULL
    WHERE id = :id AND status = 'done' AND file_deleted_at IS NULL
    RETURNING id
    """
)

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
              a.storage_key, a.cost, a.attempts,
              a.redo_requested_at IS NOT NULL AS redo,
              (a.redo_requested_at IS NULL OR a.redo_charge) AS chargeable
    """
)

# El texto ya llegó y solo falta separar a los hablantes (F7).
_ADVANCE = text("UPDATE audios SET status = 'diarizing' WHERE id = :id AND status = 'transcribing'")

# Al terminar de transcribir (también al volver a transcribir) los nombres de
# los participantes se quitan: las letras nuevas pueden ser otras personas.
_FINISH = text(
    """
    UPDATE audios
    SET status = :status, engine = :engine, language = :language, speakers = :speakers,
        error = '', finished_at = now(), redo_requested_at = NULL, redo_charge = true,
        speaker_names = '{}'::jsonb
    WHERE id = :id
    """
)

_CLEAR_SEGMENTS = text("DELETE FROM transcript_segments WHERE audio_id = :id")

# Un análisis viejo apunta a renglones que ya no existen (volver a transcribir).
_CLEAR_ANALYSIS = text("DELETE FROM analyses WHERE audio_id = :id")

_ADD_SEGMENT = text(
    """
    INSERT INTO transcript_segments (audio_id, position, speaker, start_seconds, end_seconds,
                                     text, doubts)
    VALUES (:audio_id, :position, :speaker, :start, :end, :text, CAST(:doubts AS jsonb))
    """
)

# Volver a transcribir que falla regresa a listo con su texto de antes (y su
# hora de terminado); a la derecha del SET, las columnas tienen el valor de antes.
_FAIL = text(
    """
    UPDATE audios
    SET status = CASE WHEN redo_requested_at IS NOT NULL THEN 'done' ELSE 'failed' END,
        error = :error,
        finished_at = CASE WHEN redo_requested_at IS NOT NULL THEN finished_at ELSE now() END,
        redo_requested_at = NULL,
        redo_charge = true
    WHERE id = :id
    RETURNING status
    """
)

_POSTPONE = text(
    """
    UPDATE audios SET status = 'queued', error = :error, retry_at = :retry_at, started_at = NULL
    WHERE id = :id
    """
)

# Lo que se transcribía o separaba hablantes regresa a la cola (un «volver a
# transcribir» sigue pendiente: su marca no se toca); lo que ya estaba
# transcrito (y cobrado) queda listo y pedido para volver a analizar: no se
# transcribe ni se cobra dos veces. A la derecha del SET, «status» es el valor
# de antes.
_RELEASE = text(
    """
    UPDATE audios
    SET status = CASE WHEN status = 'analyzing' THEN 'done' ELSE 'queued' END,
        analysis_requested_at = CASE WHEN status = 'analyzing' THEN now()
                                     ELSE analysis_requested_at END,
        started_at = CASE WHEN status = 'analyzing' THEN started_at END
    WHERE status IN ('transcribing', 'diarizing', 'analyzing') AND started_at < :before
    RETURNING id
    """
)

# --- análisis (F4) ------------------------------------------------------------------------

# SKIP LOCKED, igual que la cola. La petición se borra al tomarla: si el
# trabajador se cae a medias, la persona la vuelve a pedir.
_CLAIM_ANALYSIS = text(
    """
    UPDATE audios a SET analysis_requested_at = NULL
    WHERE a.id = (
        SELECT id FROM audios
        WHERE analysis_requested_at IS NOT NULL AND status = 'done'
        ORDER BY analysis_requested_at, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING a.id, a.user_id, a.language
    """
)

_CLEAR_FINDINGS = text("DELETE FROM findings WHERE audio_id = :id")

# Un análisis de un audio listo que se volvió a pedir mientras se hacía ya es
# viejo (el texto pudo cambiar, F7). FOR UPDATE: una corrección que llegue
# después de esta revisión espera a que se guarde y lo vuelve a pedir.
_ANALYSIS_STALE = text(
    """
    SELECT status = 'done' AND analysis_requested_at IS NOT NULL
    FROM audios WHERE id = :id
    FOR UPDATE
    """
)

_SAVE_ANALYSIS = text(
    """
    INSERT INTO analyses (audio_id, level, label, summary, summary_engine, topics,
                          finding_count, analyzed_at, insight)
    VALUES (:id, :level, :label, :summary, :summary_engine, CAST(:topics AS jsonb),
            :finding_count, now(), CAST(:insight AS jsonb))
    ON CONFLICT (audio_id) DO UPDATE
    SET level = EXCLUDED.level, label = EXCLUDED.label, summary = EXCLUDED.summary,
        summary_engine = EXCLUDED.summary_engine, topics = EXCLUDED.topics,
        finding_count = EXCLUDED.finding_count, analyzed_at = EXCLUDED.analyzed_at,
        insight = EXCLUDED.insight
    """
)

# Si el tema se borró mientras tanto, el hallazgo queda sin tema (con su
# nombre y color copiados), igual que al borrarlo después.
_ADD_FINDING = text(
    """
    INSERT INTO findings (audio_id, position, segment, start_char, end_char, seconds,
                          topic_id, topic_name, topic_color, term, meaning)
    VALUES (:audio_id, :position, :segment, :start, :end, :seconds,
            (SELECT t.id FROM topics t WHERE t.id = CAST(:topic_id AS bigint)),
            :topic_name, :topic_color, :term, :meaning)
    """
)

_ANALYZED = text("UPDATE audios SET status = 'done' WHERE id = :id AND status = 'analyzing'")

_EXPIRED = text(
    """
    SELECT id, storage_key FROM audios
    WHERE file_deleted_at IS NULL AND purge_at <= :now
    ORDER BY purge_at
    LIMIT :n
    """
)

_PURGED = text("UPDATE audios SET file_deleted_at = now() WHERE id = :id")


async def _audit(conn: AsyncConnection, audit: AuditEntry, entity_id: int | str) -> None:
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
        interest_level=row["interest_level"],
        interest_label=InterestLabel(label) if (label := row["interest_label"]) else None,
        topics=_topics(row["interest_topics"]),
        finding_count=row["finding_count"],
        analysis_requested=row["analysis_requested_at"] is not None,
        subject=row["subject"],
        category=row["category"],
        ai_level=row["ai_level"],
        redo_pending=row["redo_requested_at"] is not None,
        speaker_names=_names_by_letter(row["speaker_names"]),
    )


def _names_by_letter(raw: object) -> dict[str, str]:
    # psycopg entrega el jsonb como diccionario; el CHECK lo pide objeto.
    if not isinstance(raw, dict):
        return {}
    return {str(letter): str(name) for letter, name in raw.items() if name}


def _topics(raw: object) -> tuple[TopicResult, ...]:
    # psycopg ya entrega el jsonb como lista de diccionarios.
    if not isinstance(raw, list):
        return ()
    return tuple(
        TopicResult(
            topic_id=item.get("topic_id"),
            name=str(item.get("name", "")),
            color=str(item.get("color", "")),
            hits=int(item.get("hits", 0)),
            distinct=int(item.get("distinct", 0)),
            score=int(item.get("score", 0)),
        )
        for item in raw
        if isinstance(item, dict)
    )


def _topics_json(topics: Sequence[TopicResult]) -> str:
    return json.dumps(
        [
            {
                "topic_id": t.topic_id,
                "name": t.name,
                "color": t.color,
                "hits": t.hits,
                "distinct": t.distinct,
                "score": t.score,
            }
            for t in topics
        ],
        ensure_ascii=False,
    )


async def _analysis_of(conn: AsyncConnection, audio_id: int) -> AudioAnalysis | None:
    row = (await conn.execute(_ANALYSIS, {"id": audio_id})).mappings().one_or_none()
    if row is None:
        return None
    findings = tuple(
        FindingView(
            segment=f["segment"],
            start=f["start_char"],
            end=f["end_char"],
            seconds=f["seconds"],
            term=f["term"],
            meaning=f["meaning"],
            topic_id=f["topic_id"],
            topic_name=f["topic_name"],
            color=f["topic_color"],
        )
        for f in (await conn.execute(_FINDINGS, {"id": audio_id})).mappings()
    )
    insight = insight_from_json(row["insight"])
    if insight is None and row["insight"] is not None:
        logger.warning("Análisis de IA ilegible", extra={"audio_id": audio_id})
    return AudioAnalysis(
        level=row["level"],
        label=InterestLabel(row["label"]),
        summary=row["summary"],
        summary_engine=row["summary_engine"],
        topics=_topics(row["topics"]),
        findings=findings,
        analyzed_at=row["analyzed_at"],
        insight=insight,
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
            "interest": sorted(str(label) for label in wanted.interest),
            "valuation": sorted(str(label) for label in wanted.valuation),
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
        """Un audio con su transcripción (y quién corrigió cada renglón), si la persona lo ve."""
        async with self._engine.begin() as conn:
            row = (await conn.execute(_ONE, {"id": audio_id})).mappings().one_or_none()
            if row is None:
                return None
            segments = await _segments_of(conn, audio_id)
            analysis = await _analysis_of(conn, audio_id)
        editors = [s.edit.editor_id for s in segments if s.edit]
        names = await display_names(self._engine, [row["user_id"], *editors])
        return AudioDetail(_audio(row, names), _with_names(segments, names), analysis)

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

    async def request_analysis(self, audio_id: int, audit: AuditEntry) -> bool:
        """Pide volver a analizar un audio ya transcrito."""
        async with self._engine.begin() as conn:
            if await conn.scalar(_REQUEST_ANALYSIS, {"id": audio_id}) is None:
                return False
            await _audit(conn, audit, audio_id)
        return True

    async def request_analysis_all(self, owner_id: int | None, audit: AuditEntry) -> int:
        """Pide volver a analizar los transcritos de ``owner_id`` (``None``: todos los que ve)."""
        async with self._engine.begin() as conn:
            result = await conn.execute(_REQUEST_ANALYSIS_ALL, {"owner_id": owner_id})
            count = len(result.scalars().all())
            # Un solo registro para todos: «todos» en lugar del id.
            await _audit(conn, audit, "todos")
        return count

    async def request_redo(self, audio_id: int, charge: bool, audit: AuditEntry) -> Audio | None:
        """Regresa a la cola un audio listo para volver a transcribirlo (F7).

        Corre con el contexto de quien pide: la política ``audios_update``
        deja a la dueña y al superusuario. La bitácora va en la misma
        transacción.
        """
        async with self._engine.begin() as conn:
            changed = await conn.scalar(_REQUEST_REDO, {"id": audio_id, "charge": charge})
            if changed is None:
                return None
            await _audit(conn, audit, audio_id)
            row = (await conn.execute(_ONE, {"id": audio_id})).mappings().one()
        return _audio(row, await display_names(self._engine, [row["user_id"]]))

    async def edit_segment(
        self, audio_id: int, position: int, change: SegmentChange, audit: AuditEntry
    ) -> Segment | None:
        """Corrige un renglón y pide volver a analizar, todo o nada (F7)."""
        params = {
            "id": audio_id,
            "position": position,
            "text": change.text,
            "speaker": change.speaker,
            "editor": change.editor_id,
            "base_text": change.base_text,
            "base_speaker": change.base_speaker,
        }
        try:
            async with self._engine.begin() as conn:
                if await conn.scalar(_EDIT_AUDIO, {"id": audio_id}) is None:
                    raise _NotWrittenError
                result = await conn.execute(_EDIT_SEGMENT, params)
                row = result.mappings().one_or_none()
                if row is None:
                    raise _NotWrittenError
                await conn.execute(_COUNT_SPEAKERS, {"id": audio_id})
                await _audit(conn, audit, audio_id)
        except _NotWrittenError:
            return None
        return _segment(row, await display_names(self._engine, [change.editor_id]))

    async def restore_segment(
        self, audio_id: int, position: int, audit: AuditEntry
    ) -> Segment | None:
        """Regresa un renglón corregido a lo de la máquina, todo o nada (F7)."""
        try:
            async with self._engine.begin() as conn:
                if await conn.scalar(_EDIT_AUDIO, {"id": audio_id}) is None:
                    raise _NotWrittenError
                result = await conn.execute(
                    _RESTORE_SEGMENT, {"id": audio_id, "position": position}
                )
                row = result.mappings().one_or_none()
                if row is None:
                    raise _NotWrittenError
                await conn.execute(_COUNT_SPEAKERS, {"id": audio_id})
                await _audit(conn, audit, audio_id)
        except _NotWrittenError:
            return None
        return _segment(row, {})

    async def merge_speakers(self, audio_id: int, merge: SpeakerMerge, audit: AuditEntry) -> bool:
        """Pasa todos los renglones de una letra a otra, todo o nada (F7, «Unir letras»)."""
        params = {
            "id": audio_id,
            "positions": list(merge.positions),
            "source": merge.source,
            "target": merge.target,
            "editor": merge.editor_id,
        }
        leftover = (_LEFT_BEHIND, merge.source)
        return await self._move_speakers(_MERGE_SPEAKERS, params, merge.positions, audit, leftover)

    async def split_speaker(self, audio_id: int, split: SpeakerSplit, audit: AuditEntry) -> bool:
        """Regresa a su letra los renglones que la máquina le puso, todo o nada (F7, «Separar»)."""
        params = {
            "id": audio_id,
            "positions": list(split.positions),
            "target": split.letter,
            "editor": split.editor_id,
        }
        leftover = (_STILL_AWAY, split.letter)
        return await self._move_speakers(_SPLIT_SPEAKER, params, split.positions, audit, leftover)

    async def join_segments(
        self, audio_id: int, position: int, expected: tuple[Segment, Segment], audit: AuditEntry
    ) -> bool:
        """Une un renglón con el siguiente, todo o nada (F8, «Unir con el siguiente»)."""
        try:
            async with self._engine.begin() as conn:
                rows = await _locked_segments(conn, audio_id, [position, position + 1])
                if len(rows) != 2 or not all(  # noqa: PLR2004 - el renglón y el siguiente
                    _same(_segment(row, {}), seen) for row, seen in zip(rows, expected, strict=True)
                ):
                    raise _NotWrittenError
                head, absorbed = (_segment(row, {}) for row in rows)
                joined = join_segments(head, absorbed, datetime.now(UTC))
                await conn.execute(_DROP_SEGMENT, {"segment_id": rows[1]["id"]})
                await conn.execute(_PUT_SEGMENT, _state(joined) | {"segment_id": rows[0]["id"]})
                await _shift_below(conn, audio_id, after=position + 1, shift=-1)
                offset = len(head.text) + len(JOINER)
                await conn.execute(
                    _FINDINGS_INTO_JOINED, {"id": audio_id, "position": position, "offset": offset}
                )
                await conn.execute(
                    _FINDINGS_SHIFT, {"id": audio_id, "after": position + 1, "shift": -1}
                )
                await _move_insight(conn, audio_id, lambda i: insight_after_join(i, position))
                await conn.execute(_COUNT_SPEAKERS, {"id": audio_id})
                await _audit(conn, audit, audio_id)
        except _NotWrittenError:
            return False
        return True

    async def unjoin_segment(
        self, audio_id: int, position: int, expected: Segment, audit: AuditEntry
    ) -> bool:
        """Deshace la última unión de un renglón, todo o nada (F8, «Separar»)."""
        try:
            async with self._engine.begin() as conn:
                rows = await _locked_segments(conn, audio_id, [position])
                if len(rows) != 1 or not _same(_segment(rows[0], {}), expected):
                    raise _NotWrittenError
                current = _segment(rows[0], {})
                if not current.joins:
                    raise _NotWrittenError
                head, absorbed = unjoin_segment(current, datetime.now(UTC))
                await _shift_below(conn, audio_id, after=position, shift=1)
                await conn.execute(_PUT_SEGMENT, _state(head) | {"segment_id": rows[0]["id"]})
                await conn.execute(
                    _ADD_BACK_SEGMENT,
                    _state(absorbed)
                    | {"id": audio_id, "position": position + 1, "start": absorbed.start},
                )
                await conn.execute(_FINDINGS_SHIFT, {"id": audio_id, "after": position, "shift": 1})
                await _move_insight(conn, audio_id, lambda i: insight_after_unjoin(i, position))
                await conn.execute(_COUNT_SPEAKERS, {"id": audio_id})
                await _audit(conn, audit, audio_id)
        except _NotWrittenError:
            return False
        return True

    async def name_speaker(self, audio_id: int, letter: str, name: str, audit: AuditEntry) -> bool:
        """Le pone o le quita el nombre a una letra, con su registro en la bitácora."""
        params = {"id": audio_id, "letter": letter, "name": name}
        async with self._engine.begin() as conn:
            if await conn.scalar(_NAME_SPEAKER, params) is None:
                return False
            await _audit(conn, audit, audio_id)
        return True

    async def _move_speakers(
        self,
        statement: TextClause,
        params: dict[str, Any],
        positions: Sequence[int],
        audit: AuditEntry,
        leftover: tuple[TextClause, str],
    ) -> bool:
        """Cambia la letra de varios renglones en una transacción, o nada.

        Como la corrección de un renglón: primero bloquea el audio y lo pide
        para volver a analizar (si ya no está listo, no escribe); luego cambia
        exactamente ``positions`` (si alguno ya no cuadra, se deshace todo),
        recuenta los hablantes y anota en la bitácora. El bloqueo del audio
        también ordena esto contra una corrección de un renglón a la vez.
        ``leftover`` es la consulta que dice si quedó algo sin mover (un
        renglón que otra persona puso en medio en la letra que se une, o que
        sacó de la letra que se separa) y su letra: entonces se deshace todo.
        """
        try:
            async with self._engine.begin() as conn:
                if await conn.scalar(_EDIT_AUDIO, {"id": params["id"]}) is None:
                    raise _NotWrittenError
                moved = (await conn.execute(statement, params)).scalars().all()
                if sorted(moved) != sorted(positions):
                    raise _NotWrittenError
                check, letter = leftover
                if await conn.scalar(check, {"id": params["id"], "letter": letter}):
                    raise _NotWrittenError
                await conn.execute(_COUNT_SPEAKERS, {"id": params["id"]})
                await _audit(conn, audit, params["id"])
        except _NotWrittenError:
            return False
        return True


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
            redo=bool(row["redo"]),
            chargeable=bool(row["chargeable"]),
        )

    async def advance(self, audio_id: int, status: AudioStatus) -> None:
        """Anota «separando hablantes» (solo desde transcribiendo)."""
        if status is not AudioStatus.DIARIZING:
            # Hoy es la única etapa intermedia; otra necesitaría su propia consulta.
            msg = f"Etapa intermedia desconocida: {status}"
            raise ValueError(msg)
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(_ADVANCE, {"id": audio_id})

    async def finish(
        self, audio_id: int, transcript: Transcript, status: AudioStatus = AudioStatus.DONE
    ) -> None:
        """Guarda la transcripción (reemplaza la de antes) y la etapa siguiente.

        Borra el análisis de antes y sus hallazgos, que apuntaban a los
        renglones viejos, y la marca de «volver a transcribir».
        """
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(_CLEAR_FINDINGS, {"id": audio_id})
                await conn.execute(_CLEAR_ANALYSIS, {"id": audio_id})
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

    async def fail(self, audio_id: int, message: str) -> AudioStatus:
        """Marca el audio como fallido (o listo, si era volver a transcribir)."""
        with as_system():
            async with self._engine.begin() as conn:
                status = await conn.scalar(_FAIL, {"id": audio_id, "error": message})
        return AudioStatus(status) if status else AudioStatus.FAILED

    async def save_analysis(self, audio_id: int, analysis: AudioAnalysis) -> bool:
        """Guarda el análisis (reemplaza el de antes) y deja el audio listo.

        Si mientras se hacía alguien lo volvió a pedir, no guarda nada: el
        pendiente lo rehace con el texto de ahora.
        """
        with as_system():
            async with self._engine.begin() as conn:
                if await conn.scalar(_ANALYSIS_STALE, {"id": audio_id}):
                    return False
                await conn.execute(_CLEAR_FINDINGS, {"id": audio_id})
                await conn.execute(
                    _SAVE_ANALYSIS,
                    {
                        "id": audio_id,
                        "level": analysis.level,
                        "label": str(analysis.label),
                        "summary": analysis.summary,
                        "summary_engine": analysis.summary_engine,
                        "topics": _topics_json(analysis.topics),
                        "finding_count": len(analysis.findings),
                        "insight": insight_to_json(analysis.insight),
                    },
                )
                if analysis.findings:
                    await conn.execute(_ADD_FINDING, _finding_rows(audio_id, analysis.findings))
                await conn.execute(_ANALYZED, {"id": audio_id})
        return True

    async def skip_analysis(self, audio_id: int) -> None:
        """Deja el audio listo sin análisis."""
        with as_system():
            async with self._engine.begin() as conn:
                await conn.execute(_ANALYZED, {"id": audio_id})

    async def claim_analysis(self) -> AnalysisJob | None:
        """Toma el siguiente audio que alguien pidió volver a analizar."""
        with as_system():
            async with self._engine.begin() as conn:
                row = (await conn.execute(_CLAIM_ANALYSIS)).mappings().one_or_none()
        if row is None:
            return None
        return AnalysisJob(id=row["id"], user_id=row["user_id"], language=row["language"])

    async def segments_of(self, audio_id: int) -> tuple[Segment, ...]:
        """La transcripción guardada de un audio."""
        with as_system():
            async with self._engine.begin() as conn:
                return await _segments_of(conn, audio_id)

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


def _segment(row: RowMapping, names: dict[int, str]) -> Segment:
    edit = None
    if row["edited_at"] is not None:
        editor_id = int(row["edited_by"])
        # El CHECK pide al menos un original; el que falte no cambió.
        original_text = row["original_text"]
        original_speaker = row["original_speaker"]
        edit = ManualEdit(
            editor_id=editor_id,
            editor_name=names.get(editor_id, ""),
            edited_at=row["edited_at"],
            original_text=row["text"] if original_text is None else original_text,
            original_speaker=row["speaker"] if original_speaker is None else original_speaker,
        )
    return Segment(
        row["speaker"],
        row["start_seconds"],
        row["end_seconds"],
        row["text"],
        doubts_from_json(row["doubts"]),
        edit,
        row["changed_at"],
        joins_from_json(row["joined_parts"]),
    )


async def _locked_segments(
    conn: AsyncConnection, audio_id: int, positions: Sequence[int]
) -> list[RowMapping]:
    """Bloquea el audio y esos renglones para unir o separar (F8).

    Primero, a nombre de la persona, bloquea el audio y lo pide para volver
    a analizar (si no está listo o no es suyo, no pasa); desde ahí la
    transacción sigue como sistema (``_AS_SYSTEM``).

    Raises:
        _NotWrittenError: Si el audio no deja corregir.
    """
    if await conn.scalar(_EDIT_AUDIO, {"id": audio_id}) is None:
        raise _NotWrittenError
    await conn.execute(_AS_SYSTEM)
    result = await conn.execute(_LOCK_SEGMENTS, {"id": audio_id, "positions": list(positions)})
    return list(result.mappings())


def _same(now: Segment, seen: Segment) -> bool:
    """Si el renglón de la base sigue como lo leyó el caso de uso."""
    return (now.text, now.speaker, len(now.joins)) == (seen.text, seen.speaker, len(seen.joins))


def _state(segment: Segment) -> dict[str, Any]:
    """Un renglón completo como parámetros de ``_PUT_SEGMENT`` y ``_ADD_BACK_SEGMENT``."""
    edit = segment.edit
    return {
        "speaker": segment.speaker,
        "end": max(segment.end, segment.start),
        "text": segment.text,
        "doubts": doubts_to_json(segment.doubts),
        "original_text": edit.original_text if edit else None,
        "original_speaker": edit.original_speaker if edit else None,
        "edited_by": edit.editor_id if edit else None,
        "edited_at": edit.edited_at if edit else None,
        "joins": joins_to_json(segment.joins),
    }


async def _shift_below(conn: AsyncConnection, audio_id: int, *, after: int, shift: int) -> None:
    """Recorre ``shift`` lugares los renglones que están después de ``after``."""
    await conn.execute(_LIFT_BELOW, {"id": audio_id, "after": after})
    await conn.execute(_DROP_BELOW, {"id": audio_id, "shift": shift})


async def _move_insight(
    conn: AsyncConnection, audio_id: int, moved: Callable[[AiInsight], AiInsight]
) -> None:
    """Reacomoda las citas del análisis guardado, si lo hay y se puede leer."""
    raw = await conn.scalar(_INSIGHT_FOR_UPDATE, {"id": audio_id})
    insight = insight_from_json(raw)
    if insight is None:
        return
    await conn.execute(_PUT_INSIGHT, {"id": audio_id, "insight": insight_to_json(moved(insight))})


def _with_names(segments: tuple[Segment, ...], names: dict[int, str]) -> tuple[Segment, ...]:
    """Los renglones con el nombre de quien los corrigió."""
    return tuple(
        replace(s, edit=replace(s.edit, editor_name=names.get(s.edit.editor_id, "")))
        if s.edit
        else s
        for s in segments
    )


async def _segments_of(conn: AsyncConnection, audio_id: int) -> tuple[Segment, ...]:
    rows = (await conn.execute(_SEGMENTS, {"id": audio_id})).mappings()
    return tuple(_segment(row, {}) for row in rows)


def _finding_rows(audio_id: int, findings: Sequence[FindingView]) -> list[dict[str, object]]:
    return [
        {
            "audio_id": audio_id,
            "position": position,
            "segment": f.segment,
            "start": f.start,
            "end": f.end,
            "seconds": f.seconds,
            "topic_id": f.topic_id,
            "topic_name": f.topic_name,
            "topic_color": f.color,
            "term": f.term,
            "meaning": f.meaning,
        }
        for position, f in enumerate(findings)
    ]


def _segment_rows(audio_id: int, segments: Sequence[Segment]) -> list[dict[str, object]]:
    return [
        {
            "audio_id": audio_id,
            "position": position,
            "speaker": segment.speaker,
            "start": segment.start,
            "end": max(segment.end, segment.start),
            "text": segment.text,
            "doubts": doubts_to_json(segment.doubts),
        }
        for position, segment in enumerate(segments)
    ]
