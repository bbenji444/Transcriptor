"""Índice para filtrar los audios por su valoración (F9).

Revisión: 0008
Anterior: 0007
Fecha: 2026-12-22

La carpeta abierta filtra sus audios por valoración (alta, media, baja o
sin interés) y la lista de carpetas los cuenta por ese mismo dato, que vive
dentro de ``analyses.insight`` (``ai_level``). Hasta la F8 nada filtraba por
él («sin índice», comentario de ``audios_repository``); ahora sí, así que
lleva su índice en esta misma migración (CLAUDE.md §6.3).

No crea tablas ni columnas.

No hace: no cambia ningún análisis guardado.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Crea el índice sobre la valoración guardada en ``insight``."""
    op.execute("CREATE INDEX analyses_ai_level ON analyses ((insight ->> 'ai_level'))")


def downgrade() -> None:
    """Quita el índice; nada más depende de él."""
    op.execute("DROP INDEX analyses_ai_level")
