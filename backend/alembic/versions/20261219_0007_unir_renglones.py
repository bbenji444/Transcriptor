"""Unir renglones seguidos de la transcripción (F8; ADR-0009).

Revisión: 0007
Anterior: 0006
Fecha: 2026-12-19

La máquina a veces parte en dos la oración de una misma persona. «Unir con
el siguiente» deja los dos renglones en uno solo. No crea tablas; agrega a
``transcript_segments`` la columna ``joined_parts`` (jsonb, lista vacía de
fábrica) y su CHECK ``transcript_segments_joined_parts_array``.

``joined_parts`` guarda, por cada unión que lleva el renglón, cómo estaban
los dos renglones antes de unirlos (texto, hablante, tiempos, dudas, su
corrección a mano y sus propias uniones): la transcripción es evidencia y
lo de la máquina no se pierde aunque el renglón absorbido se borre de la
tabla. «Separar» los regresa de ahí. Va en el mismo renglón y no en una
tabla aparte: se lee y se escribe siempre junto con él, lo cuida la misma
seguridad por filas y se va con él al volver a transcribir.

El renglón unido es un renglón como cualquier otro (``text`` y ``speaker``
vigentes), así que el análisis, la búsqueda y los reportes no cambian su
forma de leer (la misma idea del ADR-0008).

El disparador ``transcript_segments_evidence`` (0005) se vuelve a crear con
una regla más: fuera del modo sistema, ``joined_parts`` no cambia. Unir y
separar borran e insertan renglones y recorren posiciones, lo que solo
puede el sistema: la API lo hace en modo sistema dentro de la transacción,
después de bloquear el audio a nombre de la persona (la política
``audios_update`` solo deja a la dueña y al superusuario).

Sin índices nuevos (CLAUDE.md §6.3): nada filtra ni une por esta columna.

No hace: no une nada; eso lo hace la API (``CorrectTranscript``).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# El disparador de la 0005 con una regla más (``joined_parts``). ``{joined}``
# es esa regla: vacía al regresar a la 0006.
_EVIDENCE_FUNCTION = """
CREATE OR REPLACE FUNCTION transcript_segments_evidence() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    ok boolean;
BEGIN
    IF NEW.text IS DISTINCT FROM OLD.text OR NEW.speaker IS DISTINCT FROM OLD.speaker THEN
        NEW.changed_at := now();
    ELSE
        NEW.changed_at := OLD.changed_at;
    END IF;
    IF coalesce(current_setting('app.role', true), '') IN ('', 'system') THEN
        RETURN NEW;
    END IF;
    IF NEW.audio_id IS DISTINCT FROM OLD.audio_id
        OR NEW.position IS DISTINCT FROM OLD.position
        OR NEW.start_seconds IS DISTINCT FROM OLD.start_seconds
        OR NEW.end_seconds IS DISTINCT FROM OLD.end_seconds{joined} THEN
        ok := false;
    ELSIF OLD.edited_at IS NULL AND NEW.edited_at IS NULL THEN
        ok := NEW.text = OLD.text AND NEW.speaker = OLD.speaker;
    ELSIF OLD.edited_at IS NULL THEN
        ok := coalesce(NEW.original_text, NEW.text) = OLD.text
            AND coalesce(NEW.original_speaker, NEW.speaker) = OLD.speaker;
    ELSIF NEW.edited_at IS NOT NULL THEN
        ok := NEW.original_text IS NOT DISTINCT FROM OLD.original_text
            AND NEW.original_speaker IS NOT DISTINCT FROM OLD.original_speaker;
    ELSE
        ok := NEW.text = coalesce(OLD.original_text, OLD.text)
            AND NEW.speaker = coalesce(OLD.original_speaker, OLD.speaker);
    END IF;
    IF NOT ok THEN
        RAISE EXCEPTION 'transcript_segments_evidence: el original de la máquina no se pisa'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
"""
_JOINED_RULE = "\n        OR NEW.joined_parts IS DISTINCT FROM OLD.joined_parts"


def upgrade() -> None:
    """Agrega ``joined_parts`` con su CHECK y la regla del disparador."""
    op.execute(
        "ALTER TABLE transcript_segments ADD COLUMN joined_parts jsonb NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute(
        "ALTER TABLE transcript_segments ADD CONSTRAINT transcript_segments_joined_parts_array "
        "CHECK (jsonb_typeof(joined_parts) = 'array')"
    )
    op.execute(_EVIDENCE_FUNCTION.format(joined=_JOINED_RULE))


def downgrade() -> None:
    """Quita la columna y deja el disparador como en la 0005.

    Los renglones unidos se quedan unidos, con su texto vigente, pero ya no
    se pueden separar: lo que había antes de unirlos se pierde con la
    columna. Antes de regresar de versión conviene separarlos desde la
    pantalla.
    """
    op.execute(_EVIDENCE_FUNCTION.format(joined=""))
    op.execute(
        "ALTER TABLE transcript_segments DROP CONSTRAINT transcript_segments_joined_parts_array"
    )
    op.execute("ALTER TABLE transcript_segments DROP COLUMN joined_parts")
