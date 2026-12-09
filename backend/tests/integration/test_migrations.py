"""Migraciones de Alembic aplicadas sobre la base de pruebas.

Revisa lo que la base hace sola, aunque alguien se salte la API: la
seguridad por filas (cada quien ve lo suyo) y los CHECK de cada tabla.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.core.config import Settings

pytestmark = pytest.mark.integration

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def alembic_config(monkeypatch: pytest.MonkeyPatch) -> Config:
    monkeypatch.setenv("ALEMBIC_TARGET", "test")
    return Config(str(BACKEND_DIR / "alembic.ini"))


@pytest.fixture
def conn(settings: Settings) -> Iterator[Connection]:
    engine = create_engine(settings.database_url(test=True))
    with engine.connect() as connection:
        yield connection
        connection.rollback()
    engine.dispose()


def _as_user(conn: Connection) -> None:
    # Lo mismo que hace access_scope.py en cada transacción de la API.
    conn.execute(text("SELECT set_config('app.role', 'user', true)"))
    conn.execute(text("SELECT set_config('app.username', 'ana', true)"))


def _benji_id(conn: Connection) -> int:
    return int(conn.execute(text("SELECT id FROM users WHERE username = 'benji'")).scalar_one())


def test_migraciones_suben_bajan_y_vuelven_a_subir_en_la_base_de_pruebas(
    alembic_config: Config, settings: Settings
) -> None:
    head = ScriptDirectory.from_config(alembic_config).get_current_head()

    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")

    engine = create_engine(settings.database_url(test=True))
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    engine.dispose()
    assert version == head


def test_la_migracion_siembra_al_superusuario_y_los_ajustes(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")

    role = conn.execute(text("SELECT role FROM users WHERE username = 'benji'")).scalar_one()
    totp = conn.execute(text("SELECT totp_required FROM auth_settings")).scalar_one()

    assert role == "superuser"
    assert totp is False


def test_un_usuario_normal_no_ve_personas_ni_llaves(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    _as_user(conn)

    personas = conn.execute(text("SELECT count(*) FROM users")).scalar_one()
    llaves = conn.execute(text("SELECT count(*) FROM access_keys")).scalar_one()

    assert personas == 0
    assert llaves == 0


def test_la_migracion_siembra_el_precio_del_minuto(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")

    prices = conn.execute(text("SELECT code, name, cost FROM credit_prices")).all()

    assert [tuple(row) for row in prices] == [("audio_minute", "Minuto de audio", 1)]


def test_un_usuario_normal_lee_el_precio_pero_no_lo_cambia(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    _as_user(conn)

    visibles = conn.execute(text("SELECT count(*) FROM credit_prices")).scalar_one()
    cambiadas = conn.execute(text("UPDATE credit_prices SET cost = 0")).rowcount

    assert visibles == 1
    assert cambiadas == 0


def test_un_usuario_normal_no_se_da_saldo_ni_pide_a_nombre_de_otro(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    benji = _benji_id(conn)
    _as_user(conn)

    with pytest.raises(ProgrammingError), conn.begin_nested():
        conn.execute(
            text("INSERT INTO user_credits (user_id, balance) VALUES (:u, 1000)"), {"u": benji}
        )
    with pytest.raises(ProgrammingError), conn.begin_nested():
        conn.execute(
            text("INSERT INTO credit_requests (user_id, amount, note) VALUES (:u, 10, '')"),
            {"u": benji},
        )


def test_la_base_revisa_las_cantidades_de_las_solicitudes(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    benji = _benji_id(conn)

    for amount in (0, 100_001):
        with pytest.raises(IntegrityError, match="credit_requests_amount"), conn.begin_nested():
            conn.execute(
                text("INSERT INTO credit_requests (user_id, amount, note) VALUES (:u, :a, '')"),
                {"u": benji, "a": amount},
            )
    with pytest.raises(IntegrityError, match="credit_requests_decided"), conn.begin_nested():
        conn.execute(
            text(
                "INSERT INTO credit_requests (user_id, amount, note, status) "
                "VALUES (:u, 5, '', 'approved')"
            ),
            {"u": benji},
        )
