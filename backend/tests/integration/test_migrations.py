"""Migraciones de Alembic aplicadas sobre la base de pruebas."""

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


def test_un_usuario_normal_registra_consultas_pero_no_lee_las_de_otro_ni_las_cambia(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    user_id = _benji_id(conn)
    _as_user(conn)

    conn.execute(
        text(
            "INSERT INTO lookups (user_id, source, query, status, duration_ms, via_gateway) "
            "VALUES (:u, 'fuente_a', 'REF-1001', 'not_found', 12, false)"
        ),
        {"u": user_id},
    )
    # La fila es de benji: desde la 0004 ana solo leería las suyas.
    visibles = conn.execute(text("SELECT count(*) FROM lookups")).scalar_one()
    cambiadas = conn.execute(text("UPDATE lookups SET status = 'invalid'")).rowcount
    borradas = conn.execute(text("DELETE FROM lookups")).rowcount

    assert visibles == 0
    assert cambiadas == 0
    assert borradas == 0


def test_ni_el_superusuario_puede_cambiar_o_borrar_una_consulta(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    user_id = _benji_id(conn)
    conn.execute(
        text(
            "INSERT INTO lookups (user_id, source, query, status, duration_ms, via_gateway) "
            "VALUES (:u, 'fuente_b', 'REF-1002', 'found', 30, true)"
        ),
        {"u": user_id},
    )

    visibles = conn.execute(text("SELECT count(*) FROM lookups")).scalar_one()
    cambiadas = conn.execute(text("UPDATE lookups SET status = 'invalid'")).rowcount
    borradas = conn.execute(text("DELETE FROM lookups")).rowcount

    assert visibles >= 1
    assert cambiadas == 0
    assert borradas == 0


def test_un_usuario_normal_no_ve_personas_ni_llaves(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    _as_user(conn)

    personas = conn.execute(text("SELECT count(*) FROM users")).scalar_one()
    llaves = conn.execute(text("SELECT count(*) FROM access_keys")).scalar_one()

    assert personas == 0
    assert llaves == 0


def test_las_fuentes_se_llaman_fuente_a_y_fuente_b(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    insert = text(
        "INSERT INTO lookups (user_id, source, query, status, duration_ms, via_gateway) "
        "VALUES (:u, :source, 'REF-1003', 'not_found', 5, false)"
    )
    user_id = _benji_id(conn)

    conn.execute(insert, {"u": user_id, "source": "fuente_a"})
    with pytest.raises(IntegrityError, match="lookups_source"):
        conn.execute(insert, {"u": user_id, "source": "a"})


def test_bajar_la_0002_traduce_las_fuentes_de_regreso(
    alembic_config: Config, settings: Settings
) -> None:
    command.upgrade(alembic_config, "head")
    engine = create_engine(settings.database_url(test=True))
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO lookups (user_id, source, query, status, duration_ms, "
                    "via_gateway) SELECT id, 'fuente_b', 'REF-1004', 'not_found', 5, false "
                    "FROM users WHERE username = 'benji'"
                )
            )
        command.downgrade(alembic_config, "0001")
        with engine.connect() as connection:
            fuentes = connection.execute(
                text("SELECT DISTINCT source FROM lookups WHERE query = 'REF-1004'")
            ).scalars()
            assert list(fuentes) == ["b"]
    finally:
        engine.dispose()
        command.upgrade(alembic_config, "head")


def _automatic_lookup(conn: Connection, user_id: int) -> int:
    return int(
        conn.execute(
            text(
                "INSERT INTO automatic_lookups (user_id, source, query, times, ends_on) "
                "VALUES (:u, 'fuente_a', '5550000001', '{420,900}', current_date + 7) "
                "RETURNING id"
            ),
            {"u": user_id},
        ).scalar_one()
    )


def _ana_id(conn: Connection) -> int:
    return int(
        conn.execute(
            text(
                "INSERT INTO users (username, display_name, role, created_by) "
                "VALUES ('ana', 'Ana', 'user', 'prueba') RETURNING id"
            )
        ).scalar_one()
    )


def test_cada_quien_ve_y_cambia_solo_sus_busquedas_automaticas_y_nadie_las_borra(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    benjis = _automatic_lookup(conn, _benji_id(conn))
    ana = _ana_id(conn)
    anas = _automatic_lookup(conn, ana)
    _as_user(conn)

    visibles = conn.execute(text("SELECT id FROM automatic_lookups")).scalars().all()
    ajenas = conn.execute(
        text("UPDATE automatic_lookups SET note = 'x' WHERE id = :id"), {"id": benjis}
    ).rowcount
    propias = conn.execute(
        text("UPDATE automatic_lookups SET note = 'x' WHERE id = :id"), {"id": anas}
    ).rowcount
    borradas = conn.execute(text("DELETE FROM automatic_lookups")).rowcount

    assert visibles == [anas]
    assert ajenas == 0
    assert propias == 1
    assert borradas == 0
    with pytest.raises(ProgrammingError, match="row-level security"):
        _automatic_lookup(conn, _benji_id_as_system(conn))


def _benji_id_as_system(conn: Connection) -> int:
    # users solo la lee el sistema: se pide el id y se regresa a «ana».
    conn.execute(text("SELECT set_config('app.role', 'system', true)"))
    user_id = _benji_id(conn)
    _as_user(conn)
    return user_id


def test_las_corridas_las_escribe_solo_el_sistema_y_la_llave_no_se_repite(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    ana = _ana_id(conn)
    lookup = _automatic_lookup(conn, ana)
    claim = text(
        "INSERT INTO automatic_lookup_runs (automatic_lookup_id, user_id, run_key, slot) "
        "VALUES (:a, :u, :k, now())"
    )
    conn.execute(claim, {"a": lookup, "u": ana, "k": f"{lookup}|2026-12-01T15:00"})

    with pytest.raises(IntegrityError, match="automatic_lookup_runs_key"), conn.begin_nested():
        conn.execute(claim, {"a": lookup, "u": ana, "k": f"{lookup}|2026-12-01T15:00"})

    _as_user(conn)
    visibles = conn.execute(text("SELECT count(*) FROM automatic_lookup_runs")).scalar_one()
    avisos = conn.execute(text("SELECT count(*) FROM automatic_notices")).scalar_one()
    assert visibles == 1
    assert avisos == 0
    with pytest.raises(ProgrammingError, match="row-level security"):
        conn.execute(claim, {"a": lookup, "u": ana, "k": f"{lookup}|2026-12-01T23:00"})


def test_la_base_vuelve_a_revisar_el_numero_y_las_horas(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    insert = text(
        "INSERT INTO automatic_lookups (user_id, source, query, times, ends_on) "
        "VALUES (:u, 'fuente_a', :q, :t, current_date)"
    )
    user_id = _benji_id(conn)

    with pytest.raises(IntegrityError, match="query_digits"), conn.begin_nested():
        conn.execute(insert, {"u": user_id, "q": "55 5000 0001", "t": [420]})
    with pytest.raises(IntegrityError, match="times_count"), conn.begin_nested():
        conn.execute(insert, {"u": user_id, "q": "5550000001", "t": []})


def test_las_de_antes_quedan_en_horas_fijas_y_cada_x_minutos_admite_hasta_48(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    user_id = _benji_id(conn)
    fixed = text(
        "INSERT INTO automatic_lookups (user_id, source, query, times, ends_on) "
        "VALUES (:u, 'fuente_a', '5550000001', :t, current_date) "
        "RETURNING schedule_mode, starts_on, interval_start"
    )
    interval = text(
        "INSERT INTO automatic_lookups (user_id, source, query, times, ends_on, schedule_mode, "
        "interval_start, interval_minutes, interval_count) "
        "VALUES (:u, 'fuente_a', '5550000001', :t, current_date, 'interval', 0, 20, :n)"
    )
    every_twenty = list(range(0, 13 * 20, 20))

    before = conn.execute(fixed, {"u": user_id, "t": [420]}).one()
    conn.execute(interval, {"u": user_id, "t": every_twenty, "n": 13})

    assert tuple(before) == ("times", None, None)
    # Con horas fijas siguen siendo hasta 8.
    with pytest.raises(IntegrityError, match="times_count"), conn.begin_nested():
        conn.execute(fixed, {"u": user_id, "t": every_twenty})
    with pytest.raises(IntegrityError, match="interval_rule"), conn.begin_nested():
        conn.execute(interval, {"u": user_id, "t": every_twenty, "n": 73})


def test_una_consulta_dice_de_que_busqueda_automatica_salio(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    user_id = _benji_id(conn)

    conn.execute(
        text(
            "INSERT INTO lookups (user_id, source, query, status, duration_ms, via_gateway, "
            "automatic_lookup_id) VALUES (:u, 'fuente_a', '5550000001', 'found', 5, false, 99)"
        ),
        {"u": user_id},
    )
    origen = conn.execute(
        text("SELECT automatic_lookup_id FROM lookups WHERE automatic_lookup_id = 99")
    ).scalar_one()

    assert origen == 99
