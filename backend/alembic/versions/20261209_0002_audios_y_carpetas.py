"""Audios, su transcripción y las carpetas de casos (F3).

Revisión: 0002
Anterior: 0001
Fecha: 2026-12-09

- ``cases``: carpetas (nombre, notas, abierta o cerrada), como las del
  localizador (su migración 0006). Borrar es poner ``deleted_at``.
- ``case_shares``: con quién comparte su dueña cada carpeta. Lleva
  ``owner_id`` para que su política no tenga que leer ``cases`` (si las
  políticas de dos tablas se leen entre sí, PostgreSQL entra en un ciclo).
- ``audios``: el archivo que subió alguien (nombre, tipo, tamaño, duración
  medida en el servidor, huella), su etapa en la cola, el motor, el error,
  lo que cuesta y cuándo se borra el archivo (ADR-0004 y ADR-0005). El
  archivo cifrado vive en ``AUDIO_DIR`` con el nombre al azar
  ``storage_key``.
- ``transcript_segments``: lo que dijo cada hablante, con su inicio y fin.

Seguridad por filas:

- **leer** una carpeta o un audio: su dueña, las personas con quienes se
  compartió la carpeta y el superusuario o el sistema (el trabajador);
- **cambiar**: la dueña (carpetas y audios propios) y el sistema; el
  superusuario ve todo pero sus cambios los revisa el caso de uso;
- **los segmentos** se leen si se lee su audio y solo el sistema los escribe.

No hace: no crea el diccionario ni el análisis (F4).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Los de app/domain/cases.py y app/domain/audios.py: la base los vuelve a
# revisar por si alguien escribe sin pasar por la API.
CASE_STATUSES = ("open", "closed")
AUDIO_STATUSES = ("queued", "transcribing", "analyzing", "done", "failed")
MAX_CASE_NAME_CHARS = 120
MAX_NOTES_CHARS = 4000
MAX_AUDIO_NAME_CHARS = 200
STORAGE_KEY_PATTERN = "^[0-9a-f]{32}$"
SHA256_PATTERN = "^[0-9a-f]{64}$"

_PRIVILEGED = "app_privileged()"
_ME = "app_user_id()"
# Una carpeta compartida conmigo.
_SHARED_CASE = (
    "EXISTS (SELECT 1 FROM case_shares s WHERE s.case_id = {case} AND s.user_id = app_user_id())"
)
# Un audio solo va suelto o en una carpeta viva de quien lo subió: ni a mano
# se mete en la carpeta de otra persona (el caso de uso ya lo revisa).
_IN_OWNERS_CASE = (
    "(audios.case_id IS NULL OR EXISTS (SELECT 1 FROM cases c WHERE c.id = audios.case_id "
    "AND c.user_id = audios.user_id AND c.deleted_at IS NULL))"
)


def _now() -> sa.TextClause:
    return sa.text("now()")


def _in_list(column: str, values: Sequence[str]) -> str:
    # Valores fijos de esta migración, no datos de nadie.
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    # FORCE: también aplica al dueño de la tabla, que es el usuario de la API.
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def _create_cases() -> None:
    op.create_table(
        "cases",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.Text(), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in_list("status", CASE_STATUSES), name="cases_status"),
        sa.CheckConstraint(
            f"char_length(btrim(name)) BETWEEN 1 AND {MAX_CASE_NAME_CHARS}",
            name="cases_name_length",
        ),
        sa.CheckConstraint(f"char_length(notes) <= {MAX_NOTES_CHARS}", name="cases_notes_length"),
    )
    # La lista de cada persona, por cursor sobre id.
    op.create_index("cases_user_id", "cases", ["user_id", "id"])

    op.create_table(
        "case_shares",
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("owner_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.PrimaryKeyConstraint("case_id", "user_id", name="case_shares_pkey"),
        sa.CheckConstraint("user_id <> owner_id", name="case_shares_not_owner"),
    )
    # «Carpetas compartidas conmigo».
    op.create_index("case_shares_user_id", "case_shares", ["user_id", "case_id"])


def _create_audios() -> None:
    op.create_table(
        "audios",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("cases.id"), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_seconds", sa.Double(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="queued"),
        sa.Column("cost", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("engine", sa.Text(), nullable=False, server_default=""),
        sa.Column("language", sa.Text(), nullable=False, server_default=""),
        sa.Column("speakers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=False, server_default=""),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("purge_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("file_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in_list("status", AUDIO_STATUSES), name="audios_status"),
        sa.CheckConstraint(
            f"char_length(name) BETWEEN 1 AND {MAX_AUDIO_NAME_CHARS}", name="audios_name_length"
        ),
        sa.CheckConstraint("size_bytes > 0", name="audios_size_positive"),
        sa.CheckConstraint("duration_seconds > 0", name="audios_duration_positive"),
        sa.CheckConstraint("cost >= 0", name="audios_cost_not_negative"),
        sa.CheckConstraint("attempts >= 0", name="audios_attempts_not_negative"),
        sa.CheckConstraint(f"storage_key ~ '{STORAGE_KEY_PATTERN}'", name="audios_storage_key"),
        sa.CheckConstraint(f"sha256 ~ '{SHA256_PATTERN}'", name="audios_sha256"),
    )
    # La lista de cada persona, por cursor sobre id.
    op.create_index("audios_user_id", "audios", ["user_id", "id"])
    # Los audios de una carpeta.
    op.create_index("audios_case_id", "audios", ["case_id", "id"])
    # La cola: solo los que esperan, en orden de llegada.
    op.create_index(
        "audios_queue",
        "audios",
        ["id"],
        postgresql_where=sa.text("status = 'queued'"),
    )
    # Los que el trabajador tiene a medias (para recuperarlos si se cae).
    op.create_index(
        "audios_in_progress",
        "audios",
        ["started_at"],
        postgresql_where=sa.text("status IN ('transcribing', 'analyzing')"),
    )
    # Los archivos por borrar (ADR-0004).
    op.create_index(
        "audios_purge",
        "audios",
        ["purge_at"],
        postgresql_where=sa.text("file_deleted_at IS NULL"),
    )

    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "audio_id",
            sa.BigInteger(),
            sa.ForeignKey("audios.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.Text(), nullable=False),
        sa.Column("start_seconds", sa.Double(), nullable=False),
        sa.Column("end_seconds", sa.Double(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.CheckConstraint("end_seconds >= start_seconds", name="transcript_segments_times"),
    )
    # La transcripción de un audio, en orden; también impide repetir posición.
    op.create_index(
        "transcript_segments_audio",
        "transcript_segments",
        ["audio_id", "position"],
        unique=True,
    )


def _create_policies() -> None:
    _enable_rls("cases")
    can_read_case = f"({_PRIVILEGED} OR user_id = {_ME} OR {_SHARED_CASE.format(case='id')})"
    own = f"(user_id = {_ME})"
    op.execute(f"CREATE POLICY cases_read ON cases FOR SELECT USING {can_read_case}")
    op.execute(f"CREATE POLICY cases_insert ON cases FOR INSERT WITH CHECK {own}")
    # Una persona borra poniendo deleted_at (UPDATE). DELETE de verdad, solo el
    # sistema o el superusuario por SQL: limpiezas y pruebas, nunca la API.
    op.execute(f"CREATE POLICY cases_delete ON cases FOR DELETE USING ({_PRIVILEGED})")
    op.execute(
        f"CREATE POLICY cases_update ON cases FOR UPDATE "
        f"USING ({_PRIVILEGED} OR user_id = {_ME}) WITH CHECK ({_PRIVILEGED} OR user_id = {_ME})"
    )

    _enable_rls("case_shares")
    # Sin leer cases (ver el docstring): la dueña y la invitada ven la fila.
    op.execute(
        f"CREATE POLICY case_shares_read ON case_shares FOR SELECT "
        f"USING ({_PRIVILEGED} OR user_id = {_ME} OR owner_id = {_ME})"
    )
    owns_case = (
        f"(owner_id = {_ME} AND EXISTS "  # noqa: S608 — texto fijo
        f"(SELECT 1 FROM cases c WHERE c.id = case_id AND c.user_id = {_ME}))"
    )
    op.execute(f"CREATE POLICY case_shares_insert ON case_shares FOR INSERT WITH CHECK {owns_case}")
    op.execute(
        f"CREATE POLICY case_shares_delete ON case_shares FOR DELETE "
        f"USING ({_PRIVILEGED} OR owner_id = {_ME})"
    )

    _enable_rls("audios")
    can_read_audio = (
        f"({_PRIVILEGED} OR user_id = {_ME} "
        f"OR (case_id IS NOT NULL AND {_SHARED_CASE.format(case='audios.case_id')}))"
    )
    mine_or_system = f"({_PRIVILEGED} OR user_id = {_ME})"
    op.execute(f"CREATE POLICY audios_read ON audios FOR SELECT USING {can_read_audio}")
    op.execute(
        f"CREATE POLICY audios_insert ON audios FOR INSERT WITH CHECK ({own} AND {_IN_OWNERS_CASE})"
    )
    op.execute(
        f"CREATE POLICY audios_update ON audios FOR UPDATE "
        f"USING {mine_or_system} WITH CHECK ({mine_or_system} AND {_IN_OWNERS_CASE})"
    )
    # La API borra solo los propios (el repositorio además pide user_id); el
    # sistema, para limpiezas y pruebas.
    op.execute(f"CREATE POLICY audios_delete ON audios FOR DELETE USING {mine_or_system}")

    _enable_rls("transcript_segments")
    # Se ve si se ve su audio (la política de audios se aplica en la subconsulta).
    op.execute(
        "CREATE POLICY transcript_segments_read ON transcript_segments FOR SELECT "
        "USING (EXISTS (SELECT 1 FROM audios a WHERE a.id = audio_id))"
    )
    op.execute(
        f"CREATE POLICY transcript_segments_write ON transcript_segments "
        f"USING ({_PRIVILEGED}) WITH CHECK ({_PRIVILEGED})"
    )


def upgrade() -> None:
    """Crea las cuatro tablas y sus políticas."""
    _create_cases()
    _create_audios()
    _create_policies()


def downgrade() -> None:
    """Quita todo lo de esta migración (se pierden audios, textos y carpetas)."""
    op.drop_table("transcript_segments")
    op.drop_table("audios")
    # La política de lectura de cases consulta case_shares: va primero.
    op.execute("DROP POLICY cases_read ON cases")
    op.drop_table("case_shares")
    op.drop_table("cases")
