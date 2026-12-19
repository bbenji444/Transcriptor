"""Nombres de los participantes de un audio (F7, 16/12/2026).

Revisión: 0006
Anterior: 0005
Fecha: 2026-12-16

Benji pidió poder editar el nombre de los participantes: a la letra «A» se
le pone «Juan Pérez». Agrega a ``audios`` la columna ``speaker_names``
(jsonb, ``{"A": "Juan Pérez"}``; vacía de fábrica) y su CHECK
``audios_speaker_names_object`` (siempre un objeto).

Va en ``audios`` y no en una tabla aparte: son pocas llaves por audio, se
leen siempre junto con él y quién puede cambiarlas es quien puede cambiar el
audio (la política ``audios_update`` de la 0002: la dueña, el sistema y el
superusuario). Sin índice (CLAUDE.md §6.3): nada filtra ni une por esta
columna.

Al terminar de transcribir (también al volver a transcribir) se vacía: las
letras nuevas pueden ser otras personas.

No hace: no limpia los nombres; eso lo hace la API (``CorrectTranscript``).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Agrega ``audios.speaker_names`` con su CHECK."""
    op.execute("ALTER TABLE audios ADD COLUMN speaker_names jsonb NOT NULL DEFAULT '{}'::jsonb")
    op.execute(
        "ALTER TABLE audios ADD CONSTRAINT audios_speaker_names_object "
        "CHECK (jsonb_typeof(speaker_names) = 'object')"
    )


def downgrade() -> None:
    """Quita la columna (los nombres se pierden; las letras se quedan)."""
    op.execute("ALTER TABLE audios DROP CONSTRAINT audios_speaker_names_object")
    op.execute("ALTER TABLE audios DROP COLUMN speaker_names")
