"""Migraciones de Alembic aplicadas sobre la base de pruebas.

Revisa lo que la base hace sola, aunque alguien se salte la API: la
seguridad por filas (cada quien ve lo suyo) y los CHECK de cada tabla.
"""

import json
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


# --- 0004: la IA de OpenAI (F7) ---

# Un análisis de la IA con la forma mínima que acepta el CHECK (B.5 de la F7).
_INSIGHT: dict[str, object] = {
    "version": 1,
    "subject": {"title": "Entrega", "description": "Hablan de una entrega."},
    "category": "drug_trafficking",
    "ai_level": "high",
    "ai_level_reason": "Mencionan droga.",
    "speakers": [],
    "topics": [],
    "code_suggestions": [],
    "places": [],
    "times": [],
    "discarded": 0,
}


def _new_audio(conn: Connection, status: str = "done") -> int:
    """Un audio sintético de Benji, subido por él (solo la dueña inserta un audio).

    Deja la transacción como Benji superusuario, que también escribe análisis
    y renglones (lo del sistema).
    """
    benji = _benji_id(conn)
    conn.execute(text("SELECT set_config('app.role', 'superuser', true)"))
    conn.execute(text("SELECT set_config('app.username', 'benji', true)"))
    return int(
        conn.execute(
            text(
                "INSERT INTO audios (user_id, name, mime_type, size_bytes, duration_seconds, "
                "sha256, storage_key, status, purge_at) "
                "VALUES (:u, 'prueba-0004.wav', 'audio/wav', 1, 1, :sha, :key, :status, "
                "now() + interval '90 days') RETURNING id"
            ),
            {"u": benji, "sha": "a" * 64, "key": "b" * 32, "status": status},
        ).scalar_one()
    )


def _columns(conn: Connection, table: str) -> set[str]:
    rows = conn.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
        {"t": table},
    )
    return {str(name) for (name,) in rows}


def test_0004_sube_y_baja(alembic_config: Config, settings: Settings) -> None:
    command.upgrade(alembic_config, "head")
    engine = create_engine(settings.database_url(test=True))
    # La bajada y la subida usan su propia conexión: el audio tiene que estar guardado.
    with engine.begin() as connection:
        audio_id = _new_audio(connection, "diarizing")
    try:
        command.downgrade(alembic_config, "0003")
        with engine.connect() as connection:
            status = connection.execute(
                text("SELECT status FROM audios WHERE id = :id"), {"id": audio_id}
            ).scalar_one()
            audio_columns = _columns(connection, "audios")
            segment_columns = _columns(connection, "transcript_segments")
            analysis_columns = _columns(connection, "analyses")
            with pytest.raises(IntegrityError, match="audios_status"):
                connection.execute(
                    text("UPDATE audios SET status = 'diarizing' WHERE id = :id"), {"id": audio_id}
                )

        assert status == "transcribing"
        assert not {"redo_requested_at", "redo_charge"} & audio_columns
        assert "doubts" not in segment_columns
        assert "insight" not in analysis_columns

        command.upgrade(alembic_config, "head")
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE audios SET status = 'diarizing' WHERE id = :id"), {"id": audio_id}
            )
            assert {"redo_requested_at", "redo_charge"} <= _columns(connection, "audios")
            assert "doubts" in _columns(connection, "transcript_segments")
            assert "insight" in _columns(connection, "analyses")
    finally:
        command.upgrade(alembic_config, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM audios WHERE id = :id"), {"id": audio_id})
        engine.dispose()


def test_0004_check_de_insight_rechaza_forma_mala(alembic_config: Config, conn: Connection) -> None:
    command.upgrade(alembic_config, "head")
    audio_id = _new_audio(conn)
    insert = text(
        "INSERT INTO analyses (audio_id, level, label, insight) "
        "VALUES (:a, 80, 'high', CAST(:insight AS jsonb))"
    )

    for bad in (
        {**_INSIGHT, "version": 2},
        {**_INSIGHT, "category": "robo"},
        {**_INSIGHT, "ai_level": "altísimo"},
        {**_INSIGHT, "subject": "Entrega"},
        {**_INSIGHT, "topics": {}},
        {key: value for key, value in _INSIGHT.items() if key != "times"},
        {key: value for key, value in _INSIGHT.items() if key != "version"},
        {key: value for key, value in _INSIGHT.items() if key != "category"},
        ["no", "es", "objeto"],
    ):
        with pytest.raises(IntegrityError, match="analyses_insight"), conn.begin_nested():
            conn.execute(insert, {"a": audio_id, "insight": json.dumps(bad)})
    conn.execute(insert, {"a": audio_id, "insight": json.dumps(_INSIGHT)})
    conn.execute(text("UPDATE analyses SET insight = NULL WHERE audio_id = :a"), {"a": audio_id})


def test_0004_check_de_redo_charge(alembic_config: Config, conn: Connection) -> None:
    command.upgrade(alembic_config, "head")
    audio_id = _new_audio(conn)

    charge = conn.execute(
        text("SELECT redo_charge FROM audios WHERE id = :id"), {"id": audio_id}
    ).scalar_one()
    with pytest.raises(IntegrityError, match="audios_redo_charge"), conn.begin_nested():
        conn.execute(text("UPDATE audios SET redo_charge = false WHERE id = :id"), {"id": audio_id})
    # Con la petición de por medio sí se puede no cobrar (superusuario sobre un audio ajeno).
    conn.execute(
        text("UPDATE audios SET redo_requested_at = now(), redo_charge = false WHERE id = :id"),
        {"id": audio_id},
    )

    assert charge is True


def test_0004_las_dudas_son_una_lista(alembic_config: Config, conn: Connection) -> None:
    command.upgrade(alembic_config, "head")
    audio_id = _new_audio(conn)
    insert = text(
        "INSERT INTO transcript_segments "
        "(audio_id, position, speaker, start_seconds, end_seconds, text, doubts) "
        "VALUES (:a, :p, 'A', 0, 1, 'Ya.', CAST(:doubts AS jsonb))"
    )

    with pytest.raises(IntegrityError, match="transcript_segments_doubts"), conn.begin_nested():
        conn.execute(insert, {"a": audio_id, "p": 0, "doubts": '{"start": 0}'})
    conn.execute(
        insert,
        {"a": audio_id, "p": 0, "doubts": '[{"start": 0, "end": 3, "probability": 0.42}]'},
    )
    sin_dudas = conn.execute(
        text(
            "INSERT INTO transcript_segments "
            "(audio_id, position, speaker, start_seconds, end_seconds, text) "
            "VALUES (:a, 1, 'B', 1, 2, 'Sí.') RETURNING doubts"
        ),
        {"a": audio_id},
    ).scalar_one()

    assert sin_dudas == []


# --- 0005: corrección manual de la transcripción (F7, parte 2) ---

_DUENA = "prueba-0005-duena"
_OTRA = "prueba-0005-otra"


def _as(conn: Connection, role: str, username: str) -> None:
    conn.execute(text("SELECT set_config('app.role', :r, true)"), {"r": role})
    conn.execute(text("SELECT set_config('app.username', :u, true)"), {"u": username})


def _person_0005(conn: Connection, username: str) -> int:
    # Sin app.role la base trata la conexión como el sistema (crea personas).
    _as(conn, "", "")
    return int(
        conn.execute(
            text(
                "INSERT INTO users (username, display_name, role, created_by) "
                "VALUES (:u, :u, 'user', 'prueba') RETURNING id"
            ),
            {"u": username},
        ).scalar_one()
    )


def _audio_with_segment(conn: Connection, owner: str, owner_id: int) -> int:
    """Un audio sintético de ``owner`` con un renglón (el renglón lo escribe el sistema)."""
    _as(conn, "user", owner)
    audio_id = int(
        conn.execute(
            text(
                "INSERT INTO audios (user_id, name, mime_type, size_bytes, duration_seconds, "
                "sha256, storage_key, status, purge_at) "
                "VALUES (:u, 'prueba-0005.wav', 'audio/wav', 1, 1, :sha, :key, 'done', "
                "now() + interval '90 days') RETURNING id"
            ),
            {"u": owner_id, "sha": "a" * 64, "key": "c" * 32},
        ).scalar_one()
    )
    _as(conn, "", "")
    conn.execute(
        text(
            "INSERT INTO transcript_segments "
            "(audio_id, position, speaker, start_seconds, end_seconds, text) "
            "VALUES (:a, 0, 'A', 0, 1, '¿Ya llegó?')"
        ),
        {"a": audio_id},
    )
    return audio_id


_EDIT = text(
    "UPDATE transcript_segments "
    "SET original_text = coalesce(original_text, text), "
    "original_speaker = coalesce(original_speaker, speaker), "
    "text = :t, edited_by = :by, edited_at = now() "
    "WHERE audio_id = :a"
)


def test_0005_quien_corrige_un_renglon(alembic_config: Config, conn: Connection) -> None:
    command.upgrade(alembic_config, "head")
    owner_id = _person_0005(conn, _DUENA)
    _person_0005(conn, _OTRA)
    audio_id = _audio_with_segment(conn, _DUENA, owner_id)
    benji = _benji_id(conn)

    _as(conn, "user", _OTRA)
    otra = conn.execute(_EDIT, {"t": "Otra", "by": owner_id, "a": audio_id}).rowcount
    _as(conn, "user", _DUENA)
    duena = conn.execute(_EDIT, {"t": "¿Ya llegaste?", "by": owner_id, "a": audio_id}).rowcount
    _as(conn, "superuser", "benji")
    jefa = conn.execute(_EDIT, {"t": "¿Ya llegaste tú?", "by": benji, "a": audio_id}).rowcount
    row = conn.execute(
        text(
            "SELECT text, original_text, original_speaker, edited_by "
            "FROM transcript_segments WHERE audio_id = :a"
        ),
        {"a": audio_id},
    ).one()
    # Insertar y borrar renglones sigue siendo solo del sistema.
    _as(conn, "user", _DUENA)
    borrados = conn.execute(
        text("DELETE FROM transcript_segments WHERE audio_id = :a"), {"a": audio_id}
    ).rowcount

    assert (otra, duena, jefa) == (0, 1, 1)
    # La segunda corrección no pisa el original de la máquina.
    assert tuple(row) == ("¿Ya llegaste tú?", "¿Ya llegó?", "A", benji)
    assert borrados == 0


_INVITADA = "prueba-0005-invitada"


def test_0005_la_invitada_de_carpeta_ve_el_renglon_pero_no_lo_corrige(
    alembic_config: Config, conn: Connection
) -> None:
    command.upgrade(alembic_config, "head")
    owner_id = _person_0005(conn, _DUENA)
    guest_id = _person_0005(conn, _INVITADA)
    audio_id = _audio_with_segment(conn, _DUENA, owner_id)
    # La carpeta de la dueña, compartida con la invitada, con el audio adentro.
    _as(conn, "user", _DUENA)
    case_id = conn.execute(
        text("INSERT INTO cases (user_id, name) VALUES (:u, 'Caso 0005') RETURNING id"),
        {"u": owner_id},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO case_shares (case_id, user_id, owner_id) VALUES (:c, :g, :o)"),
        {"c": case_id, "g": guest_id, "o": owner_id},
    )
    conn.execute(
        text("UPDATE audios SET case_id = :c WHERE id = :a"), {"c": case_id, "a": audio_id}
    )

    _as(conn, "user", _INVITADA)
    seen = conn.execute(
        text("SELECT count(*) FROM transcript_segments WHERE audio_id = :a"), {"a": audio_id}
    ).scalar_one()
    # Directo a la tabla, sin pasar por la API ni por la política de audios.
    edited = conn.execute(_EDIT, {"t": "Lo de la invitada", "by": guest_id, "a": audio_id}).rowcount

    # Lo ve (la lectura sí llega por la carpeta), pero la política de corregir la frena.
    assert (seen, edited) == (1, 0)


def test_0005_check_de_correccion(alembic_config: Config, conn: Connection) -> None:
    command.upgrade(alembic_config, "head")
    owner_id = _person_0005(conn, _DUENA)
    audio_id = _audio_with_segment(conn, _DUENA, owner_id)
    _as(conn, "", "")

    for bad in (
        # Quién sin cuándo.
        "edited_by = :by",
        # Cuándo sin quién.
        "edited_at = now(), original_text = 'x'",
        # Corregido sin original.
        "edited_by = :by, edited_at = now()",
        # Original sin corrección.
        "original_speaker = 'A'",
    ):
        with pytest.raises(IntegrityError, match="transcript_segments_edited"), conn.begin_nested():
            conn.execute(
                text(f"UPDATE transcript_segments SET {bad} WHERE audio_id = :a"),  # noqa: S608 — texto fijo de la prueba
                {"a": audio_id, "by": owner_id},
            )
    # Basta con uno de los originales (solo se cambió el hablante).
    conn.execute(
        text(
            "UPDATE transcript_segments SET original_speaker = 'A', speaker = 'B', "
            "edited_by = :by, edited_at = now() WHERE audio_id = :a"
        ),
        {"a": audio_id, "by": owner_id},
    )


def test_0005_la_base_no_deja_pisar_el_original(alembic_config: Config, conn: Connection) -> None:
    command.upgrade(alembic_config, "head")
    owner_id = _person_0005(conn, _DUENA)
    audio_id = _audio_with_segment(conn, _DUENA, owner_id)
    _as(conn, "user", _DUENA)
    first_edit = (
        "original_text = text, original_speaker = speaker, text = 'Corregido', "
        "edited_by = :by, edited_at = now()"
    )

    def refused(change: str) -> bool:
        try:
            with conn.begin_nested():
                conn.execute(
                    text(f"UPDATE transcript_segments SET {change} WHERE audio_id = :a"),  # noqa: S608 — texto fijo de la prueba
                    {"a": audio_id, "by": owner_id},
                )
        except IntegrityError as error:
            assert "transcript_segments_evidence" in str(error)
            return True
        return False

    # Sin corregir: ni el texto ni las columnas fijas cambian sin quién y cuándo.
    untouched = [
        refused("text = 'Otro'"),
        refused("speaker = 'B'"),
        refused("position = 7"),
        refused("start_seconds = 9"),
        # La primera corrección no puede inventar el original.
        refused(first_edit.replace("original_text = text", "original_text = 'Inventado'")),
    ]
    assert not refused(first_edit)
    edited = [
        # Ya corregido: el original no se pisa ni se borra a medias.
        refused("original_text = 'Inventado'"),
        refused("original_speaker = 'C'"),
        # Restaurar es volver exactamente al original.
        refused(
            "text = 'Otra cosa', original_text = NULL, original_speaker = NULL, "
            "edited_by = NULL, edited_at = NULL"
        ),
    ]
    # Una segunda corrección y la restauración de verdad sí pasan.
    second = refused("text = 'Corregido otra vez', edited_at = now()")
    restored = refused(
        "text = original_text, speaker = original_speaker, original_text = NULL, "
        "original_speaker = NULL, edited_by = NULL, edited_at = NULL"
    )
    _as(conn, "", "")
    final = conn.execute(
        text("SELECT text, edited_at IS NULL FROM transcript_segments WHERE audio_id = :a"),
        {"a": audio_id},
    ).one()

    assert untouched == [True] * 5
    assert edited == [True] * 3
    assert (second, restored) == (False, False)
    assert tuple(final) == ("¿Ya llegó?", True)


def test_0005_sube_y_baja(alembic_config: Config, settings: Settings) -> None:
    command.upgrade(alembic_config, "head")
    engine = create_engine(settings.database_url(test=True))
    # La bajada y la subida usan su propia conexión: el audio tiene que estar guardado.
    with engine.begin() as connection:
        owner_id = _person_0005(connection, _DUENA)
        audio_id = _audio_with_segment(connection, _DUENA, owner_id)
        _as(connection, "", "")
        connection.execute(
            text(
                "UPDATE transcript_segments SET original_text = text, original_speaker = speaker, "
                "text = 'Corregido', speaker = 'B', edited_by = :by, edited_at = now() "
                "WHERE audio_id = :a"
            ),
            {"a": audio_id, "by": owner_id},
        )
    try:
        command.downgrade(alembic_config, "0004")
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT text, speaker FROM transcript_segments WHERE audio_id = :a"),
                {"a": audio_id},
            ).one()
            pending = connection.execute(
                text("SELECT analysis_requested_at IS NOT NULL FROM audios WHERE id = :a"),
                {"a": audio_id},
            ).scalar_one()
            columns = _columns(connection, "transcript_segments")
            policies = connection.execute(
                text("SELECT policyname FROM pg_policies WHERE tablename = 'transcript_segments'")
            ).scalars()
            policy_names = set(policies)
            triggers = connection.execute(
                text(
                    "SELECT tgname FROM pg_trigger "
                    "WHERE tgrelid = 'transcript_segments'::regclass AND NOT tgisinternal"
                )
            ).scalars()
            trigger_names = set(triggers)

        # Lo que se conserva al bajar es lo de la máquina, y el análisis se rehace.
        assert tuple(row) == ("¿Ya llegó?", "A")
        assert pending is True
        assert not {"original_text", "original_speaker", "edited_by", "edited_at"} & columns
        assert "transcript_segments_edit" not in policy_names
        assert "transcript_segments_evidence" not in trigger_names

        command.upgrade(alembic_config, "head")
        with engine.connect() as connection:
            assert {"original_text", "original_speaker", "edited_by", "edited_at"} <= _columns(
                connection, "transcript_segments"
            )
    finally:
        command.upgrade(alembic_config, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM audios WHERE id = :id"), {"id": audio_id})
            connection.execute(text("DELETE FROM users WHERE username = :u"), {"u": _DUENA})
        engine.dispose()
