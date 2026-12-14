"""Corrección manual de la transcripción (F7, parte 2; ADR-0008).

Revisión: 0005
Anterior: 0004
Fecha: 2026-12-14

No crea tablas; agrega columnas a ``transcript_segments``, un CHECK y una
política:

- ``original_text`` y ``original_speaker``: lo que escribió la máquina
  antes de la primera corrección del renglón (la transcripción es
  evidencia: el original no se pierde). Vacíos si nunca se corrigió.
- ``edited_by`` (persona de ``users``) y ``edited_at``: quién hizo la
  última corrección y cuándo.
- ``text`` y ``speaker`` siguen guardando lo **vigente** (lo corregido, si
  lo hay): el análisis, los reportes y la búsqueda no cambian.

El CHECK ``transcript_segments_edited`` amarra las cuatro columnas: o el
renglón nunca se corrigió (las cuatro vacías) o trae quién, cuándo y al
menos uno de los originales.

Seguridad por filas: la política nueva ``transcript_segments_edit`` (FOR
UPDATE, permisiva) deja cambiar los renglones a la dueña del audio, además
del sistema y el superusuario (``app_privileged()``, como en la 0002). Una
persona con la carpeta compartida solo los lee. Insertar y borrar
renglones sigue siendo solo del sistema (``transcript_segments_write``, sin
cambios).

Sin índices nuevos (CLAUDE.md §6.3): nada filtra ni une por estas columnas;
el conteo de corregidos de un audio usa ``transcript_segments_audio``. El
nombre de quien corrigió se pide aparte por su id. Las personas no se
borran (se desactivan), así que ``edited_by`` no necesita ``ON DELETE``.

No hace: no corrige nada; eso lo hace la API (``CorrectTranscript``).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PRIVILEGED = "app_privileged()"
_ME = "app_user_id()"
# La dueña del audio del renglón (la política de audios se aplica en la subconsulta).
_OWNS_AUDIO = f"EXISTS (SELECT 1 FROM audios a WHERE a.id = audio_id AND a.user_id = {_ME})"  # noqa: S608 — texto fijo
_CAN_EDIT = f"({_PRIVILEGED} OR {_OWNS_AUDIO})"
# Las cuatro columnas van juntas: sin corregir, vacías; corregido, con quién,
# cuándo y al menos un original.
_EDITED_CHECK = (
    "(edited_at IS NULL) = (edited_by IS NULL) "
    "AND (edited_at IS NULL) = (original_text IS NULL AND original_speaker IS NULL)"
)


def upgrade() -> None:
    """Agrega el original, quién y cuándo, su CHECK y la política de corregir."""
    op.execute(
        "ALTER TABLE transcript_segments "
        "ADD COLUMN original_text text NULL, "
        "ADD COLUMN original_speaker text NULL, "
        "ADD COLUMN edited_by bigint NULL REFERENCES users (id), "
        "ADD COLUMN edited_at timestamptz NULL"
    )
    op.execute(
        "ALTER TABLE transcript_segments ADD CONSTRAINT transcript_segments_edited "
        f"CHECK ({_EDITED_CHECK})"
    )
    op.execute(
        "CREATE POLICY transcript_segments_edit ON transcript_segments FOR UPDATE "
        f"USING {_CAN_EDIT} WITH CHECK {_CAN_EDIT}"
    )


def downgrade() -> None:
    """Deja la tabla como en la 0004.

    Sin las columnas del original, lo que se conserva es lo de la máquina:
    cada renglón corregido regresa a su texto y su hablante originales (las
    correcciones se pierden; las dudas que se borraron al corregir, también).
    Sus audios recuentan sus hablantes y quedan pedidos para volver a
    analizar, para que los hallazgos cuadren con el texto.
    """
    op.execute(
        "UPDATE audios SET "
        "speakers = (SELECT count(DISTINCT coalesce(s.original_speaker, s.speaker)) "
        "FROM transcript_segments s WHERE s.audio_id = audios.id), "
        "analysis_requested_at = CASE WHEN status = 'done' THEN now() "
        "ELSE analysis_requested_at END "
        "WHERE EXISTS (SELECT 1 FROM transcript_segments s "
        "WHERE s.audio_id = audios.id AND s.edited_at IS NOT NULL)"
    )
    op.execute(
        "UPDATE transcript_segments "
        "SET text = coalesce(original_text, text), speaker = coalesce(original_speaker, speaker) "
        "WHERE edited_at IS NOT NULL"
    )
    op.execute("DROP POLICY transcript_segments_edit ON transcript_segments")
    op.execute("ALTER TABLE transcript_segments DROP CONSTRAINT transcript_segments_edited")
    op.execute(
        "ALTER TABLE transcript_segments "
        "DROP COLUMN edited_at, DROP COLUMN edited_by, "
        "DROP COLUMN original_speaker, DROP COLUMN original_text"
    )
