"""Esquema inicial: acceso con llave, bitácora y créditos.

Revisión: 0001
Anterior: ninguna
Fecha: 2026-12-09

Crea de una vez, en el estado en que las dejó el localizador en ``main``
(sus migraciones 0001, 0004, 0013 y 0014), las tablas que usan las piezas
copiadas (docs/piezas-del-localizador.md):

- ``users``: personas, con su rol (``superuser`` o ``user``);
- ``access_keys``: solo la huella HMAC de cada llave ``orc_live_…``;
- ``auth_settings``: una sola fila con los ajustes de entrada;
- ``audit_log``: bitácora de accesos y cambios (quién, qué, cuándo, IP);
- ``user_credits`` y ``credit_requests``: el saldo de cada persona y lo que
  pide para tener más (ADR-0010 del localizador);
- ``credit_prices``: lo que cuesta transcribir. En el localizador había un
  precio por compañía; aquí hay uno solo, ``audio_minute``: créditos por
  cada minuto de audio, empezado (ADR-0005 del transcriptor).

Seguridad por filas, igual que el localizador: cada transacción de la API
dice quién pide (``app.role``, ``app.username``, ver
``adapters/persistence/access_scope.py``). ``users`` y ``access_keys`` solo
las ven el superusuario y el sistema. Cada quien lee su saldo y sus
solicitudes; cambiarlos es del superusuario o del sistema.

No hace: no crea las tablas de audios, transcripciones ni diccionario (van
en sus propias migraciones) ni le da saldo a nadie.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Superusuario inicial, el mismo que siembran el monitor y el localizador, y
# el DEV_USER por defecto: en la PC todo queda a nombre de Benji.
SUPERUSER = "benji"
SUPERUSER_NAME = "Benjamin"

BALANCES = "user_credits"
REQUESTS = "credit_requests"
PRICES = "credit_prices"
REQUEST_STATUSES = ("pending", "approved", "rejected")
# Topes de app/domain/credits.py (MAX_CREDIT_REQUEST, CREDIT_NOTE_MAX_CHARS,
# PRICE_CODE_MAX_CHARS, PRICE_NAME_MAX_CHARS y MAX_MINUTE_COST).
MAX_REQUEST = 100_000
NOTE_MAX_CHARS = 120
CODE_MAX_CHARS = 40
NAME_MAX_CHARS = 40
MAX_COST = 1_000
# El único precio: créditos por minuto de audio (Benji aprobó traer los
# créditos el 09/12/2026; 1 por minuto es el arranque, se cambia en «Accesos»).
STARTING_PRICES = (("audio_minute", "Minuto de audio", 1),)

# Funciones de la seguridad por filas, iguales a las de las migraciones 0001
# y 0004 del localizador: sin variable (Alembic, comandos de consola) cuenta
# como sistema.
_RLS_FUNCTIONS = """
CREATE FUNCTION app_privileged() RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT coalesce(current_setting('app.role', true), '') IN ('', 'system', 'superuser')
$$;
CREATE FUNCTION app_username() RETURNS text
LANGUAGE sql STABLE AS $$
    SELECT coalesce(current_setting('app.username', true), '')
$$;
"""

# El id en ``users`` de quien pide. No usa ``SET app.role`` en la definición:
# PostgreSQL pide superusuario para fijar ahí un parámetro propio, y
# ``set_config(…, true)`` lo puede hacer cualquiera. Se regresa al valor de
# antes antes de salir; si algo falla, la transacción se aborta y el valor
# muere con ella. STABLE: así el planificador usa los índices ``(user_id, id)``.
_USER_ID_FUNCTION = """
CREATE FUNCTION app_user_id() RETURNS bigint
LANGUAGE plpgsql STABLE
AS $$
DECLARE
    previous text := coalesce(current_setting('app.role', true), '');
    found_id bigint;
BEGIN
    IF app_username() = '' THEN
        RETURN NULL;
    END IF;
    PERFORM set_config('app.role', 'system', true);
    SELECT id INTO found_id FROM users WHERE username = app_username();
    PERFORM set_config('app.role', previous, true);
    RETURN found_id;
END
$$;
"""

_OWN_OR_PRIVILEGED = "(app_privileged() OR user_id = app_user_id())"


def _now() -> sa.TextClause:
    return sa.text("now()")


def _enable_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    # FORCE: también aplica al dueño de la tabla, que es el usuario de la API.
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def _create_access_tables() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("role", sa.Text(), nullable=False, server_default="user"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("totp_secret", sa.Text(), nullable=True),
        sa.Column("totp_enrolled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("totp_last_counter", sa.BigInteger(), nullable=True),
        sa.Column("failed_logins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('superuser', 'user')", name="users_role"),
        sa.CheckConstraint("btrim(username) <> ''", name="users_username_not_blank"),
    )
    op.create_index("users_username", "users", ["username"], unique=True)

    op.create_table(
        "access_keys",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("key_prefix", sa.Text(), nullable=False),
        sa.Column("key_hash", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_ip", postgresql.INET(), nullable=True),
        sa.Column("is_api_key", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("access_keys_prefix", "access_keys", ["key_prefix"], unique=True)
    op.create_index("access_keys_user", "access_keys", ["user_id"])
    # La llave de API vigente de cada persona (una sola, ADR-0124 del monitor).
    op.create_index(
        "access_keys_api_key_active",
        "access_keys",
        ["user_id"],
        postgresql_where=sa.text("is_api_key AND revoked_at IS NULL"),
    )

    op.create_table(
        "auth_settings",
        sa.Column("id", sa.SmallInteger(), primary_key=True, server_default="1"),
        sa.Column("totp_required", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("updated_by", sa.Text(), nullable=True),
        sa.CheckConstraint("id = 1", name="auth_settings_single_row"),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Text(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
    )
    op.create_index("audit_log_action", "audit_log", ["action", "created_at"])
    op.create_index("audit_log_created_id", "audit_log", ["created_at", "id"])
    op.create_index("audit_log_entity", "audit_log", ["entity_type", "entity_id", "created_at"])
    op.create_index("audit_log_user_created", "audit_log", ["user_id", "created_at"])


def _create_credit_tables() -> None:
    op.create_table(
        BALANCES,
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("balance", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.CheckConstraint("balance >= 0", name="user_credits_balance_not_negative"),
    )
    statuses = ", ".join(f"'{value}'" for value in REQUEST_STATUSES)
    op.create_table(
        REQUESTS,
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(NOTE_MAX_CHARS), nullable=False, server_default=""),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.CheckConstraint(
            f"amount BETWEEN 1 AND {MAX_REQUEST}", name="credit_requests_amount_range"
        ),
        sa.CheckConstraint(f"status IN ({statuses})", name="credit_requests_status"),
        # Pendiente = sin decidir; decidida = con fecha.
        sa.CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL)", name="credit_requests_decided"
        ),
    )
    # Las de una persona, de la más nueva a la más vieja («Mis créditos»).
    op.create_index("credit_requests_user_id", REQUESTS, ["user_id", "id"])
    # Las pendientes primero en la lista de los superusuarios.
    op.create_index("credit_requests_status_id", REQUESTS, ["status", "id"])

    prices = op.create_table(
        PRICES,
        sa.Column("code", sa.String(CODE_MAX_CHARS), primary_key=True),
        sa.Column("name", sa.String(NAME_MAX_CHARS), nullable=False),
        sa.Column("cost", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=_now()),
        sa.CheckConstraint(f"cost BETWEEN 0 AND {MAX_COST}", name="credit_prices_cost_range"),
        sa.CheckConstraint("code ~ '^[a-z0-9_]+$'", name="credit_prices_code_format"),
        sa.CheckConstraint("length(btrim(name)) > 0", name="credit_prices_name_not_blank"),
    )
    # Con FORCE, este INSERT también pasa por las políticas; pasa porque la
    # migración no pone ``app.role`` y eso cuenta como el sistema.
    op.bulk_insert(
        prices,
        [{"code": code, "name": name, "cost": cost} for code, name, cost in STARTING_PRICES],
    )


def upgrade() -> None:
    """Crea las tablas, la seguridad por filas y el superusuario inicial."""
    _create_access_tables()
    _create_credit_tables()
    op.execute(_RLS_FUNCTIONS)
    op.execute(_USER_ID_FUNCTION)
    for table in ("users", "access_keys"):
        _enable_rls(table)
        op.execute(
            f"CREATE POLICY {table}_admin ON {table} "
            "USING (app_privileged()) WITH CHECK (app_privileged())"
        )

    _enable_rls(BALANCES)
    op.execute(f"CREATE POLICY {BALANCES}_read ON {BALANCES} FOR SELECT USING {_OWN_OR_PRIVILEGED}")
    op.execute(
        f"CREATE POLICY {BALANCES}_admin ON {BALANCES} "
        "USING (app_privileged()) WITH CHECK (app_privileged())"
    )
    _enable_rls(REQUESTS)
    op.execute(f"CREATE POLICY {REQUESTS}_read ON {REQUESTS} FOR SELECT USING {_OWN_OR_PRIVILEGED}")
    op.execute(
        f"CREATE POLICY {REQUESTS}_insert_own ON {REQUESTS} FOR INSERT "
        "WITH CHECK (user_id = app_user_id() AND status = 'pending')"
    )
    op.execute(
        f"CREATE POLICY {REQUESTS}_admin ON {REQUESTS} "
        "USING (app_privileged()) WITH CHECK (app_privileged())"
    )
    _enable_rls(PRICES)
    # Todos leen el precio: la pantalla dice cuánto va a costar un audio.
    op.execute(f"CREATE POLICY {PRICES}_read ON {PRICES} FOR SELECT USING (true)")
    op.execute(
        f"CREATE POLICY {PRICES}_admin ON {PRICES} "
        "USING (app_privileged()) WITH CHECK (app_privileged())"
    )

    op.execute("INSERT INTO auth_settings (id, totp_required) VALUES (1, false)")
    op.execute(
        sa.text(
            "INSERT INTO users (username, display_name, role, created_by) "
            "VALUES (:u, :name, 'superuser', 'migracion-0001')"
        ).bindparams(u=SUPERUSER, name=SUPERUSER_NAME)
    )


def downgrade() -> None:
    """Borra todo lo que crea esta migración."""
    op.drop_table(PRICES)
    op.drop_table(REQUESTS)
    op.drop_table(BALANCES)
    op.drop_table("audit_log")
    op.drop_table("auth_settings")
    op.drop_table("access_keys")
    op.drop_table("users")
    op.execute("DROP FUNCTION app_user_id()")
    op.execute("DROP FUNCTION app_username()")
    op.execute("DROP FUNCTION app_privileged()")
