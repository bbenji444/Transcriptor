"""Las claves sugeridas que cada persona descartó (F9, ADR-0014).

Revisión: 0009
Anterior: 0008
Fecha: 2026-12-22

La bandeja «Claves sugeridas» del diccionario junta las posibles claves
que el análisis de cada audio dejó anotadas. Lo que una persona descarta
no le vuelve a salir: se guarda aquí, por persona y por la forma
normalizada de la clave (sin mayúsculas, acentos ni signos).

- ``dismissed_suggestions``: llave ``(user_id, normalized)``, que es por lo
  único que se busca (no hace falta otro índice);
- seguridad por filas: cada quien lee, guarda y borra solo lo suyo.

No hace: no toca los análisis ni el diccionario.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# El largo de una clave del diccionario (``MAX_TERM_CHARS``); una sugerencia
# más larga no se podría aceptar, pero sí descartar: se guarda holgado.
_MAX_CHARS = 400
_MINE = "user_id = app_user_id()"


def upgrade() -> None:
    """Crea la tabla con su seguridad por filas."""
    op.create_table(
        "dismissed_suggestions",
        sa.Column(
            "user_id", sa.BigInteger, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("normalized", sa.Text, nullable=False),
        sa.Column("term", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("user_id", "normalized"),
        sa.CheckConstraint(
            f"char_length(normalized) BETWEEN 1 AND {_MAX_CHARS} "
            f"AND char_length(term) BETWEEN 1 AND {_MAX_CHARS}",
            name="dismissed_suggestions_length",
        ),
    )
    op.execute("ALTER TABLE dismissed_suggestions ENABLE ROW LEVEL SECURITY")
    # FORCE: también aplica al dueño de la tabla, que es el usuario de la API.
    op.execute("ALTER TABLE dismissed_suggestions FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY dismissed_suggestions_own ON dismissed_suggestions "
        f"USING ({_MINE}) WITH CHECK ({_MINE})"
    )


def downgrade() -> None:
    """Quita la tabla: lo descartado vuelve a salir en la bandeja."""
    op.drop_table("dismissed_suggestions")
