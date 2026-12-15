"""La IA de OpenAI: hablantes, dudas, análisis y «Volver a transcribir» (F7, ADR-0007).

Revisión: 0004
Anterior: 0003
Fecha: 2026-12-14

No crea tablas; agrega columnas y vuelve a crear un CHECK:

- ``audios.status`` acepta ``diarizing`` («Separando hablantes»): el texto
  ya llegó y solo falta separar a los hablantes. El índice de lo que el
  trabajador tiene a medias la incluye, para recuperarla si se cae.
- ``audios.redo_requested_at`` y ``audios.redo_charge``: alguien pidió
  «Volver a transcribir» y si se le cobra (la dueña paga; un superusuario
  sobre un audio ajeno, no). Sin petición, ``redo_charge`` queda en
  ``true``: el CHECK impide un «no se cobra» suelto.
- ``transcript_segments.doubts``: las palabras dudosas de cada renglón
  (letras de inicio y fin, y su probabilidad), siempre una lista.
- ``analyses.insight``: el análisis de la IA (tema, categoría, papel de
  cada hablante, temas con su cita, claves sugeridas, lugares y horas),
  un documento JSON con ``version: 1`` que la base revisa por encima.

Seguridad por filas: sin tablas nuevas, las políticas que ya existen
cubren las columnas nuevas. El análisis y los renglones se leen si se lee
su audio y solo el sistema (el trabajador) los escribe; el audio lo cambia
su dueña o el sistema.

Sin índices nuevos: nada de esto se filtra ni se ordena (CLAUDE.md §6.3).
La lista de audios lee ``insight #>> '{subject,title}'`` del renglón que
ya trae.

No hace: no transcribe ni analiza otra vez lo que ya estaba; para eso
están «Volver a transcribir» y «Volver a analizar».
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Los de app/domain/audios.py y app/domain/insight.py, copiados para que la
# migración no cambie si cambia el código de la aplicación.
AUDIO_STATUSES = ("queued", "transcribing", "diarizing", "analyzing", "done", "failed")
OLD_AUDIO_STATUSES = ("queued", "transcribing", "analyzing", "done", "failed")
IN_PROGRESS = ("transcribing", "diarizing", "analyzing")
OLD_IN_PROGRESS = ("transcribing", "analyzing")
CATEGORIES = (
    "drug_trafficking",
    "extortion_kidnapping",
    "homicide_weapons",
    "laundering_fraud",
    "fuel_theft",
    "human_trafficking",
    "corruption",
    "other_crime",
    "none",
)
INTEREST_LABELS = ("none", "low", "medium", "high")
# La forma del análisis que lee insight_from_json; si cambia, sube la versión.
INSIGHT_VERSION = 1
# Las listas que siempre trae el análisis (vacías si no hay nada).
INSIGHT_LISTS = ("speakers", "topics", "code_suggestions", "places", "times")


def _in_list(column: str, values: Sequence[str]) -> str:
    # Valores fijos de esta migración, no datos de nadie.
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _status_check(statuses: Sequence[str], in_progress: Sequence[str]) -> None:
    """Vuelve a crear el CHECK de ``audios.status`` y el índice de lo que está a medias."""
    op.execute("ALTER TABLE audios DROP CONSTRAINT audios_status")
    op.execute(
        f"ALTER TABLE audios ADD CONSTRAINT audios_status CHECK ({_in_list('status', statuses)})"
    )
    op.execute("DROP INDEX audios_in_progress")
    # Los que el trabajador tiene a medias (para recuperarlos si se cae).
    op.execute(
        "CREATE INDEX audios_in_progress ON audios (started_at) "
        f"WHERE {_in_list('status', in_progress)}"
    )


def _insight_check() -> str:
    """La condición del CHECK de ``analyses.insight``.

    Revisa la forma por encima (versión, categoría, nivel de la IA y que las
    listas sean listas); lo de adentro lo valida la aplicación al guardarlo.

    Va dentro de ``coalesce(…, false)`` porque una llave que falta da NULL
    y un CHECK que da NULL deja pasar el renglón: sin eso, un análisis sin
    ``version`` o sin ``times`` entraría (lo prueba test_migrations).
    """
    category = _in_list("insight ->> 'category'", CATEGORIES)
    level = _in_list("insight ->> 'ai_level'", INTEREST_LABELS)
    lists = " AND ".join(f"jsonb_typeof(insight -> '{name}') = 'array'" for name in INSIGHT_LISTS)
    return (
        "insight IS NULL OR coalesce("
        "jsonb_typeof(insight) = 'object' "
        f"AND insight ->> 'version' = '{INSIGHT_VERSION}' "
        f"AND {category} "
        f"AND {level} "
        "AND jsonb_typeof(insight -> 'subject') = 'object' "
        f"AND {lists}, false)"
    )


def upgrade() -> None:
    """Agrega la etapa ``diarizing``, «Volver a transcribir», las dudas y el análisis de la IA."""
    _status_check(AUDIO_STATUSES, IN_PROGRESS)

    op.execute("ALTER TABLE audios ADD COLUMN redo_requested_at timestamptz NULL")
    op.execute("ALTER TABLE audios ADD COLUMN redo_charge boolean NOT NULL DEFAULT true")
    # «No se cobra» solo tiene sentido con una petición de por medio.
    op.execute(
        "ALTER TABLE audios ADD CONSTRAINT audios_redo_charge "
        "CHECK (redo_requested_at IS NOT NULL OR redo_charge)"
    )

    op.execute(
        "ALTER TABLE transcript_segments ADD COLUMN doubts jsonb NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute(
        "ALTER TABLE transcript_segments ADD CONSTRAINT transcript_segments_doubts "
        "CHECK (jsonb_typeof(doubts) = 'array')"
    )

    op.execute("ALTER TABLE analyses ADD COLUMN insight jsonb NULL")
    op.execute(f"ALTER TABLE analyses ADD CONSTRAINT analyses_insight CHECK ({_insight_check()})")


def downgrade() -> None:
    """Quita lo de esta migración (se pierden las dudas y el análisis de la IA).

    Un audio que estaba separando hablantes regresa a «Transcribiendo»: el
    trabajador lo recupera como cualquier otro que quedó a medias.
    """
    op.execute("UPDATE audios SET status = 'transcribing' WHERE status = 'diarizing'")
    _status_check(OLD_AUDIO_STATUSES, OLD_IN_PROGRESS)

    op.execute("ALTER TABLE audios DROP CONSTRAINT audios_redo_charge")
    op.execute("ALTER TABLE audios DROP COLUMN redo_charge")
    op.execute("ALTER TABLE audios DROP COLUMN redo_requested_at")

    op.execute("ALTER TABLE transcript_segments DROP CONSTRAINT transcript_segments_doubts")
    op.execute("ALTER TABLE transcript_segments DROP COLUMN doubts")

    op.execute("ALTER TABLE analyses DROP CONSTRAINT analyses_insight")
    op.execute("ALTER TABLE analyses DROP COLUMN insight")
