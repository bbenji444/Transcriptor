"""El diccionario contra el PostgreSQL de pruebas (``transcriptor_test``, migración 0003).

Con la seguridad por filas de verdad:

- los cuatro temas de inicio están sembrados y marcan los guiones
  sintéticos de su tema (y nada en la llamada sin tema);
- cada quien ve lo del equipo y lo suyo; el superusuario, todo;
- la base no deja escribir lo del equipo a una persona normal, ni meter
  palabras en el tema personal de otra, aunque se salte el caso de uso;
- no se repite un nombre ni una palabra en el mismo nivel;
- pasar una palabra al equipo y borrar un tema con sus palabras;
- cada cambio deja su registro en ``audit_log``.
"""

import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.dictionary_repository import PostgresDictionary
from app.application.audit import Actor, AuditEntry
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.analysis import InterestLabel, find_keywords, interest
from app.domain.dictionary import KeywordDraft, KeywordTakenError, TopicDraft, TopicNameTakenError
from app.domain.transcription import Segment

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

BACKEND_DIR = Path(__file__).resolve().parents[2]
SCRIPTS = BACKEND_DIR / "tests" / "fixtures" / "guiones"
ANA = "prueba-dicc-ana"
PEPE = "prueba-dicc-pepe"
JEFA = "prueba-dicc-jefa"
NAMES = {"a": ANA, "p": PEPE, "j": JEFA}
_THEIRS = "(SELECT id FROM users WHERE username IN (:a, :p, :j))"
# Los temas del equipo que crean estas pruebas empiezan así.
_TEST_TOPIC = "Prueba dicc%"
SEEDED = {
    "Narcotráfico": "violet",
    "Extorsión y secuestro": "amber",
    "Homicidio y armas": "red",
    "Lavado y fraude": "green",
}
# El tema de cada guion (el 06 es la llamada sin tema). Otro tema puede
# salir más bajo: «calentar la plaza» en el 04 también es del narcotráfico.
SCRIPT_TOPICS = {
    "01-bodega": "Narcotráfico",
    "02-cuota": "Extorsión y secuestro",
    "03-paquete": "Extorsión y secuestro",
    "04-fierros": "Homicidio y armas",
    "05-facturas": "Lavado y fraude",
    "06-tienda": None,
    "07-ducto": "Lavado y fraude",
    # Los guiones de la evaluación del 14/12/2026: el diccionario de inicio
    # no tiene claves de cruce, detención ni halconeo; en el cruce solo
    # marca «casa de seguridad», que es de extorsión y secuestro.
    "08-cruce": "Extorsión y secuestro",
    "09-detenidos": None,
    "10-halcon": None,
    "11-saludo": None,
    "12-vuelos": None,
    "13-subieron": None,
    "14-tia": None,
    "15-maribel": None,
}


def _empty(engine: Engine) -> None:
    # Sin app.role la base trata la conexión como el sistema (puede borrar).
    with engine.begin() as conn:
        params = {**NAMES, "test": _TEST_TOPIC}
        conn.execute(text(f"DELETE FROM keywords WHERE owner_id IN {_THEIRS}"), params)  # noqa: S608 — texto fijo
        conn.execute(
            text(f"DELETE FROM keywords WHERE created_by IN {_THEIRS}"),  # noqa: S608 — texto fijo
            params,
        )
        conn.execute(
            text(f"DELETE FROM topics WHERE owner_id IN {_THEIRS} OR name LIKE :test"),  # noqa: S608 — texto fijo
            params,
        )
        conn.execute(text("DELETE FROM audit_log WHERE user_id IN (:a, :p, :j)"), NAMES)
        conn.execute(text("DELETE FROM users WHERE username IN (:a, :p, :j)"), NAMES)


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


def _person(engine: Engine, username: str, name: str, role: Role) -> AuthUser:
    with engine.begin() as conn:
        user_id = conn.execute(
            text(
                "INSERT INTO users (username, display_name, role, created_by) "
                "VALUES (:u, :n, :r, 'prueba') RETURNING id"
            ),
            {"u": username, "n": name, "r": role.value},
        ).scalar_one()
    return AuthUser(int(user_id), username, name, role)


@pytest.fixture
def people(sync_engine: Engine) -> tuple[AuthUser, AuthUser, AuthUser]:
    return (
        _person(sync_engine, ANA, "Ana Dicc", Role.USER),
        _person(sync_engine, PEPE, "Pepe Dicc", Role.USER),
        _person(sync_engine, JEFA, "Jefa Dicc", Role.SUPERUSER),
    )


@pytest.fixture
async def engine(settings: Settings, sync_engine: Engine) -> AsyncIterator[AsyncEngine]:
    async_engine = create_api_engine(settings.database_url(test=True))
    yield async_engine
    await async_engine.dispose()


def _audit(user: AuthUser, action: str) -> AuditEntry:
    return AuditEntry(Actor(user.username, "198.51.100.7"), action, {"prueba": True})


def _kw(term: str, meaning: str = "") -> KeywordDraft:
    return KeywordDraft.validated(term, meaning, "code")


async def _narco(store: PostgresDictionary, user: AuthUser) -> int:
    with as_user(user):
        topics = await store.topics()
    return next(t.id for t in topics if t.name == "Narcotráfico")


def _script(path: Path) -> list[Segment]:
    data = json.loads(path.read_text("utf-8"))
    return [
        Segment(turn["speaker"], i * 5.0, i * 5.0 + 4, turn["text"])
        for i, turn in enumerate(data["turns"])
    ]


async def test_los_temas_de_inicio_marcan_los_guiones(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana = people[0]
    store = PostgresDictionary(engine)
    with as_user(ana):
        topics = await store.topics()
    keywords = await store.keywords_for(ana.user_id)
    styles = await store.topic_styles([t.id for t in topics])

    assert {t.name: t.color for t in topics if t.shared} == SEEDED
    assert all(len(t.keywords) >= 8 for t in topics if t.shared)
    assert {k.created_by_name for t in topics for k in t.keywords} == {"Sistema"}
    for path in sorted(SCRIPTS.glob("*.json")):
        level = interest(find_keywords(_script(path), keywords))
        top = styles[level.topics[0].topic_id][0] if level.topics else None
        assert top == SCRIPT_TOPICS[path.stem], path.stem
        assert (level.label is InterestLabel.NONE) == (top is None), path.stem


async def test_cada_quien_ve_lo_del_equipo_y_lo_suyo(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store = PostgresDictionary(engine)
    narco = await _narco(store, ana)
    with as_user(ana):
        mine = await store.add_keyword(
            narco, ana.user_id, ana.user_id, _kw("la nieve", "Cocaína"), _audit(ana, "k")
        )
        topic = await store.add_topic(
            ana.user_id, ana.user_id, TopicDraft("Mis claves", "cyan"), _audit(ana, "t")
        )
        own = await store.add_keyword(
            topic.id, ana.user_id, ana.user_id, _kw("x1"), _audit(ana, "k")
        )
    with as_user(pepe):
        pepe_topics = await store.topics()
        pepe_sees_mine = await store.keyword(mine.id)
        pepe_sees_topic = await store.topic(topic.id)
    with as_user(jefa):
        jefa_topic = await store.topic(topic.id)
        jefa_narco = await store.topic(narco)

    assert (mine.owner_id, mine.created_by_name, mine.shared) == (ana.user_id, "Ana Dicc", False)
    assert (topic.owner_name, topic.shared) == ("Ana Dicc", False)
    assert [k.term for t in pepe_topics for k in t.keywords if not k.shared] == []
    assert all(t.shared for t in pepe_topics)
    assert (pepe_sees_mine, pepe_sees_topic) == (None, None)
    assert jefa_topic is not None
    assert [k.id for k in jefa_topic.keywords] == [own.id]
    assert jefa_narco is not None
    assert mine.id in {k.id for k in jefa_narco.keywords}
    # El análisis de Ana usa la suya; el de Pepe, no.
    assert mine.id in {k.id for k in await store.keywords_for(ana.user_id)}
    assert own.id in {k.id for k in await store.keywords_for(ana.user_id)}
    assert {mine.id, own.id}.isdisjoint({k.id for k in await store.keywords_for(pepe.user_id)})
    with sync_engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT entity_type, count(*) FROM audit_log WHERE user_id = :a "
                "GROUP BY entity_type ORDER BY entity_type"
            ),
            {"a": ANA},
        ).all()
    assert [tuple(r) for r in rows] == [("keywords", 2), ("topics", 1)]


async def test_la_base_frena_a_quien_se_salta_el_caso_de_uso(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    store = PostgresDictionary(engine)
    narco = await _narco(store, ana)
    with as_user(ana):
        topic = await store.add_topic(
            ana.user_id, ana.user_id, TopicDraft("De Ana", "cyan"), _audit(ana, "t")
        )
        narco_topic = await store.topic(narco)
        assert narco_topic is not None
        seeded = narco_topic.keywords[0]
        # Lo del equipo no lo cambia ni lo borra (la fila no se deja tomar).
        changed = await store.update_keyword(seeded.id, _kw("otra"), _audit(ana, "k"))
        deleted = await store.delete_keyword(seeded.id, _audit(ana, "k"))
        renamed = await store.update_topic(narco, TopicDraft("Otro", "red"), _audit(ana, "t"))
        with pytest.raises(DBAPIError, match="row-level security"):
            await store.add_keyword(narco, None, ana.user_id, _kw("del equipo"), _audit(ana, "k"))
        with pytest.raises(DBAPIError, match="row-level security"):
            await store.add_topic(
                None, ana.user_id, TopicDraft("Prueba dicc", "red"), _audit(ana, "t")
            )
    with as_user(pepe), pytest.raises(DBAPIError, match="row-level security"):
        await store.add_keyword(topic.id, pepe.user_id, pepe.user_id, _kw("x"), _audit(pepe, "k"))

    assert (changed, deleted, renamed) == (None, False, None)


async def test_no_se_repiten_nombres_ni_palabras(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    store = PostgresDictionary(engine)
    narco = await _narco(store, ana)
    with as_user(ana):
        await store.add_keyword(narco, ana.user_id, ana.user_id, _kw("La Nieve"), _audit(ana, "k"))
        await store.add_topic(ana.user_id, ana.user_id, TopicDraft("Mío", "cyan"), _audit(ana, "t"))
        with pytest.raises(KeywordTakenError):
            await store.add_keyword(
                narco, ana.user_id, ana.user_id, _kw("la nieve"), _audit(ana, "k")
            )
        with pytest.raises(TopicNameTakenError):
            await store.add_topic(
                ana.user_id, ana.user_id, TopicDraft("MÍO", "red"), _audit(ana, "t")
            )
    # Otra persona sí puede tener la misma palabra y el mismo nombre (otro nivel).
    with as_user(pepe):
        same = await store.add_keyword(
            narco, pepe.user_id, pepe.user_id, _kw("la nieve"), _audit(pepe, "k")
        )
        other = await store.add_topic(
            pepe.user_id, pepe.user_id, TopicDraft("Mío", "cyan"), _audit(pepe, "t")
        )

    assert (same.owner_id, other.owner_id) == (pepe.user_id, pepe.user_id)


async def test_pasar_al_equipo_y_borrar_un_tema(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    store = PostgresDictionary(engine)
    narco = await _narco(store, ana)
    with as_user(ana):
        mine = await store.add_keyword(
            narco, ana.user_id, ana.user_id, _kw("la nieve"), _audit(ana, "k")
        )
    with as_user(pepe):
        twin = await store.add_keyword(
            narco, pepe.user_id, pepe.user_id, _kw("la nieve"), _audit(pepe, "k")
        )
    with as_user(jefa):
        shared = await store.share_keyword(mine.id, _audit(jefa, "k"))
        again = await store.share_keyword(mine.id, _audit(jefa, "k"))
        with pytest.raises(KeywordTakenError):
            await store.share_keyword(twin.id, _audit(jefa, "k"))
        topic = await store.add_topic(
            None, jefa.user_id, TopicDraft("Prueba dicc", "red"), _audit(jefa, "t")
        )
        await store.add_keyword(topic.id, None, jefa.user_id, _kw("algo"), _audit(jefa, "k"))
    with as_user(pepe):
        pepe_sees = await store.keyword(mine.id)
        pepe_word = await store.add_keyword(
            topic.id, pepe.user_id, pepe.user_id, _kw("mía"), _audit(pepe, "k")
        )
    with as_user(jefa):
        renamed = await store.update_topic(
            topic.id, TopicDraft("Prueba dicc 2", "amber"), _audit(jefa, "t")
        )
        removed = await store.delete_topic(topic.id, _audit(jefa, "t"))
        gone = await store.keyword(pepe_word.id)

    assert shared is not None
    assert (shared.shared, again) == (True, None)
    assert pepe_sees is not None
    assert pepe_sees.shared
    assert renamed is not None
    assert (renamed.name, renamed.color, renamed.shared) == ("Prueba dicc 2", "amber", True)
    assert (removed, gone) == (True, None)
