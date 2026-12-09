"""Carpetas de casos contra el PostgreSQL de pruebas (migración 0006).

Revisa la seguridad por filas (cada quien las suyas; el superusuario ve las de
todos pero no las cambia), los números y sus geos, el trayecto (todas las
consultas de la dueña con ese número, en el periodo de días de la Ciudad de
México y con el tope de las 500 más recientes) y el seguimiento. Desde el
04/12/2026 ``case_lookups`` ya no se lee ni se escribe. Solo números de
prueba y coordenadas ficticias alrededor del Zócalo.
"""

import asyncio
import itertools
import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.cases_repository import PostgresCases
from app.application.audit import Actor, AuditEntry
from app.application.clock import MEXICO_CITY
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.cases import MAX_TRACK_POINTS, CaseDraft, CaseStatus, CaseView, TrackPeriod

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

BACKEND_DIR = Path(__file__).resolve().parents[2]
ANA = "prueba-casos-ana"
PEPE = "prueba-casos-pepe"
JEFE = "prueba-casos-jefe"
NAMES = (ANA, PEPE, JEFE)
NUMBER = "5550000001"
OTHER = "5550000004"
# Un número de prueba que solo consulta Pepe.
PEPES_NUMBER = "5550009999"
DRAFT = CaseDraft("Robo en Centro", "Notas del caso")
# Sin periodo: todo el historial (``TrackPeriod().window``).
WHOLE = (None, None)

# Las tablas que llenan las pruebas, en el orden en que se pueden vaciar.
_CLEANUP_TABLES = (
    "case_shown_numbers",
    "case_lookups",
    "case_numbers",
    "cases",
    "automatic_lookups",
    "lookups",
)
_CLEANUP = {
    table: text(
        f"DELETE FROM {table} WHERE user_id IN "  # noqa: S608 — nombres fijos de esta prueba.
        "(SELECT id FROM users WHERE username IN (:a, :p, :j))"
    )
    for table in _CLEANUP_TABLES
}


def _empty(engine: Engine) -> None:
    names = {"a": ANA, "p": PEPE, "j": JEFE}
    with engine.begin() as conn:
        for table, cleanup in _CLEANUP.items():
            # Sin política de DELETE (o solo las propias): se quita un momento
            # para limpiar lo que dejaron las pruebas.
            conn.execute(text(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY"))
            conn.execute(cleanup, names)
            conn.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        conn.execute(text("DELETE FROM audit_log WHERE user_id IN (:a, :p, :j)"), names)
        conn.execute(text("DELETE FROM users WHERE username IN (:a, :p, :j)"), names)


@pytest.fixture
def sync_engine(settings: Settings) -> Iterator[Engine]:
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ALEMBIC_TARGET", "test")
        command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    engine = create_engine(settings.database_url(test=True))
    _empty(engine)
    yield engine
    _empty(engine)
    engine.dispose()


def _user(engine: Engine, username: str, role: Role) -> AuthUser:
    with engine.begin() as conn:
        user_id = conn.execute(
            text(
                "INSERT INTO users (username, display_name, role, created_by) "
                "VALUES (:u, :u, :r, 'prueba') RETURNING id"
            ),
            {"u": username, "r": role.value},
        ).scalar_one()
    return AuthUser(int(user_id), username, username, role)


@pytest.fixture
def ana(sync_engine: Engine) -> AuthUser:
    return _user(sync_engine, ANA, Role.USER)


@pytest.fixture
def pepe(sync_engine: Engine) -> AuthUser:
    return _user(sync_engine, PEPE, Role.USER)


@pytest.fixture
def jefe(sync_engine: Engine) -> AuthUser:
    return _user(sync_engine, JEFE, Role.SUPERUSER)


@pytest.fixture
async def api_engine(settings: Settings, sync_engine: Engine) -> AsyncIterator[AsyncEngine]:
    engine = create_api_engine(settings.database_url(test=True))
    yield engine
    await engine.dispose()


def _audit(user: AuthUser, action: str = "case.created") -> AuditEntry:
    return AuditEntry(Actor(user.username, "198.51.100.7"), action, {"nombre": "Robo"})


def _lookup(
    engine: Engine,
    user: AuthUser,
    query: str,
    at: datetime,
    *,
    lat: float | None,
    status: str = "found",
) -> int:
    result = (
        {"lat": lat, "lng": -99.1332, "radius_m": 900, "cell_id": "2001"}
        if status in {"found", "found_without_coordinates"}
        else None
    )
    if result is not None and lat is None:
        result = {"cell_id": "2001"}
    with engine.begin() as conn:
        return int(
            conn.execute(
                text(
                    "INSERT INTO lookups (user_id, source, query, status, result, duration_ms, "
                    "via_gateway, created_at) VALUES (:u, 'fuente_a', :q, :s, "
                    "CAST(:r AS jsonb), 5, false, :at) RETURNING id"
                ),
                {
                    "u": user.user_id,
                    "q": query,
                    "s": status,
                    "r": json.dumps(result) if result else None,
                    "at": at,
                },
            ).scalar_one()
        )


async def test_cada_quien_ve_y_cambia_solo_las_suyas_y_el_jefe_solo_lee(
    api_engine: AsyncEngine, ana: AuthUser, pepe: AuthUser, jefe: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    with as_user(ana):
        anas = await store.create_case(DRAFT, _audit(ana))
    with as_user(pepe):
        pepes = await store.create_case(CaseDraft("Fraude", ""), _audit(pepe))
        pepe_sees = [item.case_id for item in await store.list_cases()]
        pepe_gets_anas = await store.get_case(anas)
        pepe_changes = await store.update_case(anas, CaseDraft("Mía", ""), _audit(pepe))
        pepe_adds = await store.add_number(anas, NUMBER, "", _audit(pepe))
        pepe_deletes = await store.delete_case(anas, _audit(pepe))
    with as_user(jefe):
        jefe_sees = {item.case_id: item for item in await store.list_cases()}
        jefe_changes = await store.update_case(anas, CaseDraft("Del jefe", ""), _audit(jefe))
        jefe_adds = await store.add_number(anas, NUMBER, "", _audit(jefe))

    assert pepe_sees == [pepes]
    assert pepe_gets_anas is None
    assert (pepe_changes, pepe_adds, pepe_deletes) == (False, False, False)
    assert {anas, pepes} <= jefe_sees.keys()
    assert jefe_sees[anas].own is False
    # El superusuario ve quién la creó; los demás no leen ``users``.
    assert jefe_sees[anas].owner_username == ANA
    assert (jefe_changes, jefe_adds) == (False, False)


async def test_cerrar_reabrir_y_borrar(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        closed_ok = await store.update_case(
            case_id, CaseDraft("Robo", "", CaseStatus.CLOSED), _audit(ana, "case.closed")
        )
        closed = await store.get_case(case_id)
        await store.update_case(case_id, CaseDraft("Robo", ""), _audit(ana, "case.reopened"))
        reopened = await store.get_case(case_id)
        own = (await store.list_cases())[0]
        deleted = await store.delete_case(case_id, _audit(ana, "case.deleted"))
        after = await store.list_cases()

    assert closed_ok is True
    assert closed is not None
    assert closed.summary.status is CaseStatus.CLOSED
    assert closed.summary.closed_at is not None
    assert reopened is not None
    assert reopened.summary.closed_at is None
    assert own.own is True
    # Sin acceso a ``users``: el dueño queda en blanco, pero ``own`` lo dice.
    assert own.owner_username is None
    assert deleted is True
    assert after == []
    with sync_engine.connect() as conn:
        actions = conn.execute(
            text("SELECT action FROM audit_log WHERE user_id = :u ORDER BY id"), {"u": ANA}
        ).scalars()
        assert list(actions) == ["case.created", "case.closed", "case.reopened", "case.deleted"]


async def test_el_caso_trae_todas_las_consultas_del_numero_y_sus_geos(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser, pepe: AuthUser, jefe: AuthUser
) -> None:
    # Benji, 04/12/2026: todas las geolocalizaciones del número, también las
    # de antes de agregarlo; ya no se ligan consultas a mano.
    store = PostgresCases(api_engine)
    now = datetime.now(UTC)
    first_at = now - timedelta(days=3)
    old = _lookup(sync_engine, ana, "55 5000 0001", first_at, lat=19.430)
    second = _lookup(sync_engine, ana, "+52 5550000001", now - timedelta(days=2), lat=19.431)
    _lookup(sync_engine, ana, OTHER, now - timedelta(days=1), lat=19.432)
    _lookup(sync_engine, pepe, NUMBER, now - timedelta(days=1), lat=19.433)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "Sospechoso", _audit(ana))
        # Agregarlo otra vez sin etiqueta no borra la que tenía.
        await store.add_number(case_id, NUMBER, "", _audit(ana))
    later = datetime.now(UTC) + timedelta(seconds=1)
    _lookup(sync_engine, ana, NUMBER, later, lat=None, status="found_without_coordinates")
    last_at = later + timedelta(minutes=10)
    newest = _lookup(sync_engine, ana, NUMBER, last_at, lat=19.435)
    _lookup(sync_engine, ana, NUMBER, later + timedelta(minutes=20), lat=None, status="cancelled")
    _lookup(sync_engine, ana, NUMBER, later + timedelta(minutes=30), lat=None, status="not_found")

    with as_user(ana):
        detail = await store.get_case(case_id)
        track = await store.track(case_id, NUMBER, WHOLE)
        missing = await store.track(case_id, OTHER, WHOLE)
    with as_user(jefe):
        jefe_detail = await store.get_case(case_id)
        jefe_track = await store.track(case_id, NUMBER, WHOLE)
    with as_user(pepe):
        pepe_track = await store.track(case_id, NUMBER, WHOLE)

    assert detail is not None
    entry = detail.numbers[0]
    assert (entry.query, entry.label) == (NUMBER, "Sospechoso")
    # Las geos: las 3 consultas de Ana con coordenadas (también las de antes
    # de agregarlo y las escritas con espacios o +52); ni la de Pepe ni las
    # que no trajeron ubicación.
    assert (entry.geos, entry.first_at, entry.last_at) == (3, first_at, last_at)
    assert track is not None
    assert track.truncated is False
    # Todas menos la cancelada, de la más vieja a la más nueva.
    assert [point.status.value for point in track.points] == [
        "found",
        "found",
        "found_without_coordinates",
        "found",
        "not_found",
    ]
    assert [point.lookup_id for point in track.points][:2] == [old, second]
    assert track.points[3].lookup_id == newest
    assert track.points[0].radius_m == 900
    assert track.points[2].lat is None
    assert missing is None
    # El superusuario ve lo mismo que la dueña (sus consultas, no las suyas).
    assert jefe_detail is not None
    assert jefe_detail.numbers[0].geos == 3
    assert jefe_track == track
    assert pepe_track is None


async def test_un_numero_sin_geos_dice_cero_y_sin_fechas(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    _lookup(
        sync_engine, ana, NUMBER, datetime.now(UTC), lat=None, status="found_without_coordinates"
    )
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        await store.add_number(case_id, OTHER, "", _audit(ana))
        detail = await store.get_case(case_id)

    assert detail is not None
    numbers = {number.query: number for number in detail.numbers}
    assert {query: number.geos for query, number in numbers.items()} == {NUMBER: 0, OTHER: 0}
    assert (numbers[NUMBER].first_at, numbers[NUMBER].last_at) == (None, None)


async def test_el_periodo_va_por_dias_de_la_ciudad_de_mexico(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    # «Hasta el 03/12/2026» entra hasta las 23:59:59 de ese día en la Ciudad de
    # México (05:59:59 UTC del 04/12); la medianoche siguiente ya no.
    store = PostgresCases(api_engine)
    day = date(2026, 12, 3)
    before = _lookup(
        sync_engine, ana, NUMBER, datetime(2026, 12, 3, 5, 59, 59, tzinfo=UTC), lat=19.430
    )
    opening = _lookup(sync_engine, ana, NUMBER, datetime(2026, 12, 3, 6, 0, tzinfo=UTC), lat=19.431)
    closing = _lookup(
        sync_engine, ana, NUMBER, datetime(2026, 12, 4, 5, 59, 59, tzinfo=UTC), lat=19.432
    )
    after = _lookup(sync_engine, ana, NUMBER, datetime(2026, 12, 4, 6, 0, tzinfo=UTC), lat=19.433)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        periods = {
            name: await store.track(case_id, NUMBER, period.window(MEXICO_CITY))
            for name, period in (
                ("día", TrackPeriod(day, day)),
                ("desde", TrackPeriod(day, None)),
                ("hasta", TrackPeriod(None, day)),
                ("todo", TrackPeriod()),
                ("después", TrackPeriod(date(2026, 12, 5), None)),
            )
        }

    found = {
        name: [point.lookup_id for point in track.points] if track else None
        for name, track in periods.items()
    }
    assert found == {
        "día": [opening, closing],
        "desde": [opening, closing, after],
        "hasta": [before, opening, closing],
        "todo": [before, opening, closing, after],
        # Un periodo sin consultas es un trayecto vacío, no «sin número».
        "después": [],
    }


async def test_el_trayecto_trae_las_mas_recientes_y_avisa_si_habia_mas(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    start = datetime(2026, 11, 1, 15, 0, tzinfo=UTC)
    # Una consulta por minuto: una más que el tope.
    with sync_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO lookups (user_id, source, query, status, result, duration_ms, "
                "via_gateway, created_at) SELECT :u, 'fuente_a', :q, 'found', "
                "CAST(:r AS jsonb), 5, false, "
                "CAST(:start AS timestamptz) + make_interval(mins => g) "
                "FROM generate_series(0, :last) AS g"
            ),
            {
                "u": ana.user_id,
                "q": NUMBER,
                "r": json.dumps(
                    {"lat": 19.43, "lng": -99.1332, "radius_m": 900, "cell_id": "2001"}
                ),
                "start": start,
                "last": MAX_TRACK_POINTS,
            },
        )
    newest = start + timedelta(minutes=MAX_TRACK_POINTS)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        everything = await store.track(case_id, NUMBER, WHOLE)
        # Sin la más nueva quedan justo las del tope: no falta ninguna.
        exact = await store.track(case_id, NUMBER, (None, newest))
        detail = await store.get_case(case_id)

    assert everything is not None
    assert everything.truncated is True
    assert len(everything.points) == MAX_TRACK_POINTS
    # Se queda fuera la más vieja; las demás en orden de hora.
    assert everything.points[0].at == start + timedelta(minutes=1)
    assert everything.points[-1].at == newest
    assert all(a.at < b.at for a, b in itertools.pairwise(everything.points))
    assert exact is not None
    assert exact.truncated is False
    assert (len(exact.points), exact.points[0].at) == (MAX_TRACK_POINTS, start)
    # Las geos cuentan todo el historial, sin el tope del trayecto.
    assert detail is not None
    assert detail.numbers[0].geos == MAX_TRACK_POINTS + 1


async def test_el_caso_ya_no_lee_ni_escribe_case_lookups(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    # Lo que se ligó a mano antes del 04/12/2026 se queda en la base, sin
    # borrarlo, y ya no cambia nada: una consulta de otro número ligada a la
    # carpeta no sale en el trayecto ni cuenta como geo.
    store = PostgresCases(api_engine)
    now = datetime.now(UTC)
    mine = _lookup(sync_engine, ana, NUMBER, now - timedelta(days=2), lat=19.430)
    foreign = _lookup(sync_engine, ana, OTHER, now - timedelta(days=1), lat=19.431)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
    count_links = text("SELECT count(*) FROM case_lookups WHERE case_id = :c")
    with sync_engine.begin() as conn:
        # Sin la política (que pide la persona de la petición) para dejar el
        # vínculo viejo y contarlo tal cual.
        conn.execute(text("ALTER TABLE case_lookups NO FORCE ROW LEVEL SECURITY"))
        conn.execute(
            text("INSERT INTO case_lookups (case_id, lookup_id, user_id) VALUES (:c, :l, :u)"),
            {"c": case_id, "l": foreign, "u": ana.user_id},
        )
        conn.execute(text("ALTER TABLE case_lookups FORCE ROW LEVEL SECURITY"))
    with as_user(ana):
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        detail = await store.get_case(case_id)
        track = await store.track(case_id, NUMBER, WHOLE)
        await store.remove_number(case_id, NUMBER, _audit(ana))
    with sync_engine.begin() as conn:
        conn.execute(text("ALTER TABLE case_lookups NO FORCE ROW LEVEL SECURITY"))
        links = conn.execute(count_links, {"c": case_id}).scalar_one()
        conn.execute(text("ALTER TABLE case_lookups FORCE ROW LEVEL SECURITY"))

    assert detail is not None
    assert detail.numbers[0].geos == 1
    assert track is not None
    assert [point.lookup_id for point in track.points] == [mine]
    # El vínculo viejo sigue ahí (ni se borró al quitar el número) y no hay nuevos.
    assert links == 1


async def test_el_historial_propio_para_agregar_numero(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser, pepe: AuthUser, jefe: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    now = datetime.now(UTC)
    _lookup(sync_engine, ana, "+52 55 5000 0001", now - timedelta(days=3), lat=19.430)
    _lookup(sync_engine, ana, NUMBER, now - timedelta(days=2), lat=None, status="not_found")
    _lookup(sync_engine, ana, NUMBER, now - timedelta(days=1), lat=19.432)
    _lookup(sync_engine, ana, NUMBER, now - timedelta(hours=1), lat=None, status="cancelled")
    _lookup(sync_engine, ana, OTHER, now - timedelta(hours=2), lat=19.433)
    # De Pepe: nunca sale en el historial de Ana.
    _lookup(sync_engine, pepe, PEPES_NUMBER, now - timedelta(hours=3), lat=19.434)
    _lookup(sync_engine, pepe, NUMBER, now - timedelta(hours=4), lat=19.435)

    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        suggested = await store.history_numbers(case_id, "5550", 8)
        narrowed = await store.history_numbers(case_id, "555000000", 8)
        await store.add_number(case_id, NUMBER, "Víctima", _audit(ana))
        in_case = await store.history_numbers(case_id, "55500000", 8)
    with as_user(jefe):
        jefe_sees = await store.history_numbers(case_id, "55", 8)

    # Por el último uso, con cuántas tiene y cuántas con coordenadas (sin la cancelada).
    assert [(item.query, item.lookups, item.located) for item in suggested] == [
        (OTHER, 1, 1),
        (NUMBER, 3, 2),
    ]
    assert [item.query for item in narrowed] == [OTHER, NUMBER]
    assert all(item.in_case is False for item in suggested)
    assert [item.in_case for item in in_case if item.query == NUMBER] == [True]
    # El superusuario no ve aquí los números de otras personas.
    assert jefe_sees == []


async def test_el_historial_de_numeros_se_filtra_por_ubicacion(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    now = datetime.now(UTC)
    _lookup(sync_engine, ana, NUMBER, now - timedelta(days=3), lat=19.430)
    _lookup(
        sync_engine,
        ana,
        NUMBER,
        now - timedelta(days=2),
        lat=None,
        status="found_without_coordinates",
    )
    _lookup(sync_engine, ana, NUMBER, now - timedelta(days=1), lat=None, status="not_found")
    _lookup(sync_engine, ana, NUMBER, now - timedelta(hours=5), lat=19.432)
    # Otro número sin ninguna ubicación: no sale con «Con ubicación».
    _lookup(sync_engine, ana, OTHER, now - timedelta(hours=2), lat=None, status="not_found")

    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        numbers_located = await store.history_numbers(case_id, "5550", 8, located=True)
        numbers_without = await store.history_numbers(case_id, "5550", 8, located=False)

    assert [item.query for item in numbers_located] == [NUMBER]
    # Las cuentas son de todas sus consultas, aunque se filtre.
    assert [(item.lookups, item.located) for item in numbers_located] == [(4, 2)]
    assert [item.query for item in numbers_without] == [OTHER, NUMBER]


async def test_el_trayecto_va_en_orden_de_hora_aunque_los_ids_no(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
    later = datetime.now(UTC) + timedelta(seconds=1)
    # Se guarda primero la más nueva (por ejemplo, una carga de consultas viejas).
    newest = _lookup(sync_engine, ana, NUMBER, later + timedelta(hours=2), lat=19.436)
    oldest = _lookup(sync_engine, ana, NUMBER, later, lat=19.434)

    with as_user(ana):
        track = await store.track(case_id, NUMBER, WHOLE)

    assert track is not None
    assert [point.lookup_id for point in track.points] == [oldest, newest]


async def test_quitar_un_numero_y_su_seguimiento(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    with sync_engine.begin() as conn:
        automatic_id = conn.execute(
            text(
                "INSERT INTO automatic_lookups (user_id, source, query, times, ends_on) "
                "VALUES (:u, 'fuente_a', :q, '{540,600}', current_date + 7) RETURNING id"
            ),
            {"u": ana.user_id, "q": NUMBER},
        ).scalar_one()
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        followed = await store.set_follow(case_id, NUMBER, automatic_id, _audit(ana))
        not_there = await store.set_follow(case_id, OTHER, automatic_id, _audit(ana))
        detail = await store.get_case(case_id)
        removed = await store.remove_number(case_id, NUMBER, _audit(ana))
        again = await store.remove_number(case_id, NUMBER, _audit(ana))
        after = await store.get_case(case_id)

    assert (followed, not_there) == (True, False)
    assert detail is not None
    follow = detail.numbers[0].follow
    assert follow is not None
    assert (follow.automatic_lookup_id, follow.times, follow.is_active) == (
        automatic_id,
        (540, 600),
        True,
    )
    assert (removed, again) == (True, False)
    assert after is not None
    assert after.numbers == ()
    assert after.summary.numbers == ()


async def test_una_automatica_pausada_se_ve_y_una_borrada_no_deja_rastro(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser
) -> None:
    # Benji, 04/12/2026: borró la automática y el número seguía diciendo
    # «Seguimiento en pausa».
    store = PostgresCases(api_engine)
    with sync_engine.begin() as conn:
        automatic_id = conn.execute(
            text(
                "INSERT INTO automatic_lookups (user_id, source, query, times, ends_on) "
                "VALUES (:u, 'fuente_a', :q, '{540}', current_date + 7) RETURNING id"
            ),
            {"u": ana.user_id, "q": NUMBER},
        ).scalar_one()
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        await store.set_follow(case_id, NUMBER, automatic_id, _audit(ana))
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE automatic_lookups SET is_active = false WHERE id = :id"),
            {"id": automatic_id},
        )
    with as_user(ana):
        paused = await store.get_case(case_id)
    # Como la borra «Automáticas» (``PostgresAutomaticLookups.delete``).
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE automatic_lookups SET deleted_at = now() WHERE id = :id"),
            {"id": automatic_id},
        )
    with as_user(ana):
        deleted = await store.get_case(case_id)

    assert paused is not None
    assert paused.numbers[0].follow is not None
    assert paused.numbers[0].follow.is_active is False
    assert deleted is not None
    assert deleted.numbers[0].follow is None


async def test_cambiar_la_etiqueta_de_un_numero_solo_la_duena(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser, pepe: AuthUser, jefe: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "Sospechoso 1", _audit(ana))
        renamed = await store.set_label(
            case_id, NUMBER, "Demo — Galaxy S23", _audit(ana, "case.number_renamed")
        )
        not_there = await store.set_label(case_id, OTHER, "Otro", _audit(ana))
    with as_user(pepe):
        pepe_renames = await store.set_label(case_id, NUMBER, "De Pepe", _audit(pepe))
    with as_user(jefe):
        jefe_renames = await store.set_label(case_id, NUMBER, "Del jefe", _audit(jefe))
    with as_user(ana):
        detail = await store.get_case(case_id)

    assert (renamed, not_there, pepe_renames, jefe_renames) == (True, False, False, False)
    assert detail is not None
    assert detail.numbers[0].label == "Demo — Galaxy S23"
    with sync_engine.begin() as conn:
        actions = conn.execute(
            text(
                "SELECT count(*) FROM audit_log WHERE action = 'case.number_renamed' "
                "AND entity_id = :id"
            ),
            {"id": str(case_id)},
        ).scalar_one()
    assert actions == 1


def test_la_base_vuelve_a_revisar_numero_estado_y_nombre(
    sync_engine: Engine, ana: AuthUser
) -> None:
    with sync_engine.connect() as conn:
        # Como la API a nombre de Ana: solo así la deja escribir la política.
        conn.execute(text("SELECT set_config('app.role', 'user', true)"))
        conn.execute(text("SELECT set_config('app.username', :u, true)"), {"u": ANA})
        case_id = conn.execute(
            text("INSERT INTO cases (user_id, name) VALUES (:u, 'Caso') RETURNING id"),
            {"u": ana.user_id},
        ).scalar_one()
        bad = [
            ("INSERT INTO cases (user_id, name, status) VALUES (:u, 'x', 'archived')", "status"),
            ("INSERT INTO cases (user_id, name) VALUES (:u, '  ')", "name_length"),
            (
                "INSERT INTO case_numbers (case_id, user_id, query) "
                "VALUES (:c, :u, '55 5000 0001')",
                "query_digits",
            ),
        ]
        for statement, constraint in bad:
            with pytest.raises(IntegrityError, match=constraint), conn.begin_nested():
                conn.execute(text(statement), {"u": ana.user_id, "c": case_id})
        conn.rollback()


async def test_cada_quien_guarda_sus_numeros_prendidos_sin_tocar_los_de_otro(
    api_engine: AsyncEngine, sync_engine: Engine, ana: AuthUser, pepe: AuthUser, jefe: AuthUser
) -> None:
    # Benji, 05/12/2026: al volver a la carpeta, los mismos prendidos. Es de
    # cada persona: el jefe que abre la carpeta de Ana guarda la suya.
    store = PostgresCases(api_engine)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        for query in (NUMBER, OTHER, "5550006666"):
            await store.add_number(case_id, query, "", _audit(ana))
        never = await store.get_view(case_id)
        anas = await store.save_view(case_id, CaseView((NUMBER, OTHER, "5550009999"), OTHER))
    with as_user(jefe):
        jefe_before = await store.get_view(case_id)
        jefes = await store.save_view(case_id, CaseView(("5550006666",), "5550006666"))
    with as_user(pepe):
        pepe_reads = await store.get_view(case_id)
        pepe_saves = await store.save_view(case_id, CaseView((NUMBER,), NUMBER))
    with as_user(ana):
        anas_again = await store.get_view(case_id)

    assert never == CaseView()
    # En el orden de la carpeta (del más reciente) y sin el que no está en ella.
    assert anas == CaseView((OTHER, NUMBER), OTHER)
    assert anas_again == anas
    assert jefe_before == CaseView()
    assert jefes == CaseView(("5550006666",), "5550006666")
    assert (pepe_reads, pepe_saves) == (None, None)
    with sync_engine.connect() as conn:
        audits = conn.execute(
            # Con entity_type: el mismo id puede ser de una llave o de una
            # automática de otra prueba (pasó con la prueba multiusuario).
            text("SELECT count(*) FROM audit_log WHERE entity_type = 'case' AND entity_id = :id"),
            {"id": str(case_id)},
        ).scalar_one()
    # Crear la carpeta y agregar tres números; guardar vistas no se anota.
    assert audits == 4


async def test_quitar_un_numero_lo_apaga_en_la_vista_de_todos(
    api_engine: AsyncEngine, ana: AuthUser, jefe: AuthUser
) -> None:
    store = PostgresCases(api_engine)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        await store.add_number(case_id, OTHER, "", _audit(ana))
        await store.save_view(case_id, CaseView((NUMBER, OTHER), OTHER))
    with as_user(jefe):
        await store.save_view(case_id, CaseView((OTHER,), OTHER))
    with as_user(ana):
        await store.remove_number(case_id, OTHER, _audit(ana, "case.number_removed"))
        anas = await store.get_view(case_id)
        # Volverlo a agregar no lo prende solo: es otro renglón de la carpeta.
        await store.add_number(case_id, OTHER, "", _audit(ana))
        readded = await store.get_view(case_id)
    with as_user(jefe):
        jefes = await store.get_view(case_id)

    assert anas == CaseView((NUMBER,), None)
    assert readded == anas
    assert jefes == CaseView()


async def test_dos_guardados_a_la_vez_no_chocan(api_engine: AsyncEngine, ana: AuthUser) -> None:
    # Dos pestañas guardando al mismo tiempo se turnan; queda una de las dos.
    store = PostgresCases(api_engine)
    with as_user(ana):
        case_id = await store.create_case(DRAFT, _audit(ana))
        await store.add_number(case_id, NUMBER, "", _audit(ana))
        await store.add_number(case_id, OTHER, "", _audit(ana))
        first = CaseView((NUMBER, OTHER), NUMBER)
        second = CaseView((OTHER,), OTHER)
        await asyncio.gather(
            *(store.save_view(case_id, view) for view in (first, second, first, second))
        )
        final = await store.get_view(case_id)

    assert final in {CaseView((OTHER, NUMBER), NUMBER), second}


def test_la_base_no_deja_leer_ni_escribir_la_vista_de_otro(
    sync_engine: Engine, ana: AuthUser, pepe: AuthUser
) -> None:
    def scope(conn: Connection, username: str) -> None:
        conn.execute(text("SELECT set_config('app.role', 'user', true)"))
        conn.execute(text("SELECT set_config('app.username', :u, true)"), {"u": username})

    insert = text(
        "INSERT INTO case_shown_numbers (user_id, case_id, case_number_id, watching) "
        "VALUES (:u, :c, :n, :w)"
    )
    with sync_engine.connect() as conn:
        scope(conn, ANA)
        case_id = conn.execute(
            text("INSERT INTO cases (user_id, name) VALUES (:u, 'Caso') RETURNING id"),
            {"u": ana.user_id},
        ).scalar_one()
        numbers = [
            conn.execute(
                text(
                    "INSERT INTO case_numbers (case_id, user_id, query) "
                    "VALUES (:c, :u, :q) RETURNING id"
                ),
                {"c": case_id, "u": ana.user_id, "q": query},
            ).scalar_one()
            for query in (NUMBER, OTHER)
        ]
        conn.execute(insert, {"u": ana.user_id, "c": case_id, "n": numbers[0], "w": True})
        # Un solo principal por persona y carpeta.
        with pytest.raises(IntegrityError, match="one_watching"), conn.begin_nested():
            conn.execute(insert, {"u": ana.user_id, "c": case_id, "n": numbers[1], "w": True})
        # La carpeta de la fila tiene que ser la del número.
        with pytest.raises(IntegrityError, match="case_shown_numbers_number"), conn.begin_nested():
            conn.execute(insert, {"u": ana.user_id, "c": case_id + 1, "n": numbers[1], "w": False})

        scope(conn, PEPE)
        seen = conn.execute(text("SELECT count(*) FROM case_shown_numbers")).scalar_one()
        changed = conn.execute(text("UPDATE case_shown_numbers SET watching = false")).rowcount
        deleted = conn.execute(text("DELETE FROM case_shown_numbers")).rowcount
        with pytest.raises(DBAPIError, match="row-level security"), conn.begin_nested():
            conn.execute(insert, {"u": ana.user_id, "c": case_id, "n": numbers[1], "w": False})
        scope(conn, ANA)
        still = conn.execute(text("SELECT count(*) FROM case_shown_numbers")).scalar_one()
        conn.rollback()

    assert (seen, changed, deleted, still) == (0, 0, 0, 1)
