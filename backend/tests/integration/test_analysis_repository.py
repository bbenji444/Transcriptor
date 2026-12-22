"""El análisis guardado de cada audio, contra el PostgreSQL de pruebas (migración 0003).

- guardar el análisis lo deja en la lista y en el detalle (nivel, temas,
  hallazgos y resumen) y lo reemplaza al volver a analizar;
- quien no ve el audio tampoco ve su análisis;
- «Volver a analizar»: solo los transcritos, su dueña o el superusuario, y
  el trabajador los toma una vez;
- lo que quedó «analizando» no se vuelve a transcribir: queda pedido;
- un análisis que se volvió a pedir mientras se hacía no se guarda (F7: el
  texto pudo cambiar con una corrección); el pendiente lo rehace;
- si se borra el tema, el hallazgo se queda con su nombre y color copiados;
- lo que dijo la IA (F7, migración 0004) se guarda y se lee, la lista trae su
  tema y su categoría, quien no ve el audio no lo ve y nadie más que el
  sistema lo escribe;
- F9: la lista filtra por valoración y la carpeta cuenta sus audios por
  valoración, suma lo que duran y dice el tema que más sale.
"""

from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.audios_repository import PostgresAudioJobs, PostgresAudioStore
from app.adapters.persistence.cases_repository import PostgresCases
from app.adapters.persistence.dictionary_repository import PostgresDictionaryInsights
from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioFilter
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel, TopicResult
from app.domain.audios import AudioStatus, NewAudio
from app.domain.cases import CaseDraft, CaseStatus, CaseTopic, CaseValuation
from app.domain.dictionary_insights import KeywordUsage, RawSuggestion
from app.domain.insight import (
    AiInsight,
    AiTopic,
    Confidence,
    ConversationSubject,
    CrimeCategory,
    Evidence,
    Mention,
    SpeakerProfile,
    SpeakerRole,
)
from app.domain.transcription import Segment, Transcript

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

BACKEND_DIR = Path(__file__).resolve().parents[2]
ANA = "prueba-anal-ana"
PEPE = "prueba-anal-pepe"
JEFA = "prueba-anal-jefa"
NAMES = {"a": ANA, "p": PEPE, "j": JEFA}
_THEIRS = "(SELECT id FROM users WHERE username IN (:a, :p, :j))"
_TEST_TOPIC = "Prueba anal%"
NOW = datetime.now(UTC)
TRANSCRIPT = Transcript(
    segments=(Segment("A", 0, 1.5, "¿Ya llegó el pollo?"), Segment("B", 1.6, 3, "Ya.")),
    language="es",
    duration_seconds=3,
    engine="fixture",
)


def _empty(engine: Engine) -> None:
    # Sin app.role la base trata la conexión como el sistema (puede borrar).
    with engine.begin() as conn:
        params = {**NAMES, "test": _TEST_TOPIC}
        conn.execute(
            text(f"DELETE FROM dismissed_suggestions WHERE user_id IN {_THEIRS}"),  # noqa: S608 — texto fijo
            params,
        )
        conn.execute(text(f"DELETE FROM audios WHERE user_id IN {_THEIRS}"), params)  # noqa: S608 — texto fijo
        conn.execute(text(f"DELETE FROM cases WHERE user_id IN {_THEIRS}"), params)  # noqa: S608 — texto fijo
        conn.execute(text("DELETE FROM topics WHERE name LIKE :test"), params)
        conn.execute(text("DELETE FROM audit_log WHERE user_id IN (:a, :p, :j)"), params)
        conn.execute(text("DELETE FROM users WHERE username IN (:a, :p, :j)"), params)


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
        _person(sync_engine, ANA, "Ana Análisis", Role.USER),
        _person(sync_engine, PEPE, "Pepe Análisis", Role.USER),
        _person(sync_engine, JEFA, "Jefa Análisis", Role.SUPERUSER),
    )


@pytest.fixture
async def engine(settings: Settings, sync_engine: Engine) -> AsyncIterator[AsyncEngine]:
    async_engine = create_api_engine(settings.database_url(test=True))
    yield async_engine
    await async_engine.dispose()


def _audit(user: AuthUser, action: str) -> AuditEntry:
    return AuditEntry(Actor(user.username, "198.51.100.7"), action, {})


def _topic(engine: Engine, name: str) -> int:
    with engine.begin() as conn:
        return int(
            conn.execute(
                text("INSERT INTO topics (name, color) VALUES (:n, 'red') RETURNING id"),
                {"n": name},
            ).scalar_one()
        )


def _analysis(
    topic_id: int, level: int = 78, summary: str = "Hablan de una entrega."
) -> AudioAnalysis:
    return AudioAnalysis(
        level=level,
        label=InterestLabel.HIGH if level >= 70 else InterestLabel.LOW,
        summary=summary,
        summary_engine="extractivo",
        topics=(TopicResult(topic_id, "Prueba anal", "red", 1, 1, level),),
        findings=(
            FindingView(0, 8, 16, 0.0, "el pollo", "Cocaína", topic_id, "Prueba anal", "red"),
        ),
    )


async def _done(engine: AsyncEngine, user: AuthUser, n: int) -> int:
    """Un audio de ``user`` ya transcrito y «analizando», como lo deja el trabajador."""
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    with as_user(user):
        audio = await store.add(
            NewAudio(
                user_id=user.user_id,
                case_id=None,
                name=f"analisis-{n}.mp3",
                mime_type="audio/mpeg",
                size_bytes=1024,
                duration_seconds=61,
                sha256="0" * 64,
                cost=2,
                purge_at=NOW + timedelta(days=90),
            ),
            f"{n:032x}",
            _audit(user, "audio.uploaded"),
        )
    job = await jobs.claim(NOW)
    assert job is not None
    await jobs.finish(job.id, TRANSCRIPT, AudioStatus.ANALYZING)
    return audio.id


async def test_guardar_y_reemplazar_el_analisis(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    topic_id = _topic(sync_engine, "Prueba anal")
    audio_id = await _done(engine, ana, 1)

    await jobs.save_analysis(audio_id, _analysis(topic_id))
    with as_user(ana):
        listed = await store.find(ana.user_id, AudioFilter(mine=True))
        high = await store.find(ana.user_id, AudioFilter(interest=frozenset({InterestLabel.HIGH})))
        low = await store.find(ana.user_id, AudioFilter(interest=frozenset({InterestLabel.LOW})))
        detail = await store.get(audio_id)
    with as_user(pepe):
        hidden = await store.get(audio_id)
    await jobs.save_analysis(audio_id, _analysis(topic_id, 39, "Otra vez."))
    with as_user(jefa):
        again = await store.get(audio_id)

    assert [(a.status, a.interest_level, a.interest_label, a.finding_count) for a in listed] == [
        (AudioStatus.DONE, 78, InterestLabel.HIGH, 1)
    ]
    assert listed[0].topics == (TopicResult(topic_id, "Prueba anal", "red", 1, 1, 78),)
    assert ([a.id for a in high], low) == ([audio_id], [])
    assert detail is not None
    assert detail.analysis is not None
    assert detail.analysis.summary == "Hablan de una entrega."
    assert detail.analysis.analyzed_at is not None
    assert detail.analysis.findings == _analysis(topic_id).findings
    assert hidden is None
    assert again is not None
    assert again.analysis is not None
    assert (again.analysis.level, again.analysis.summary) == (39, "Otra vez.")
    assert len(again.analysis.findings) == 1
    with sync_engine.connect() as conn:
        # Un usuario normal no ve el análisis de un audio ajeno ni leyendo la tabla.
        conn.execute(text("SELECT set_config('app.role', 'user', true)"))
        conn.execute(text("SELECT set_config('app.username', :u, true)"), {"u": PEPE})
        seen = conn.execute(
            text("SELECT count(*) FROM analyses WHERE audio_id = :id"), {"id": audio_id}
        )
        assert seen.scalar_one() == 0


async def test_volver_a_analizar(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    first = await _done(engine, ana, 1)
    second = await _done(engine, ana, 2)
    await jobs.skip_analysis(first)

    with as_user(pepe):
        by_pepe = await store.request_analysis(first, _audit(pepe, "audio.reanalysis_requested"))
    with as_user(ana):
        # El segundo sigue «analizando»: todavía no se puede pedir.
        too_soon = await store.request_analysis(second, _audit(ana, "audio.reanalysis_requested"))
        mine = await store.request_analysis(first, _audit(ana, "audio.reanalysis_requested"))
    await jobs.skip_analysis(second)
    with as_user(jefa):
        everything = await store.request_analysis_all(
            None, _audit(jefa, "audio.reanalysis_requested")
        )
    taken = [await jobs.claim_analysis(), await jobs.claim_analysis(), await jobs.claim_analysis()]

    assert (by_pepe, too_soon, mine) == (False, False, True)
    assert everything >= 2
    claimed = [job for job in taken if job is not None and job.user_id == ana.user_id]
    assert sorted(job.id for job in claimed) == [first, second]
    assert {job.language for job in claimed} == {"es"}
    assert [s.text for s in await jobs.segments_of(first)] == ["¿Ya llegó el pollo?", "Ya."]


async def test_lo_que_quedo_analizando_queda_pedido(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana = people[0]
    jobs = PostgresAudioJobs(engine)
    audio_id = await _done(engine, ana, 1)

    released = await jobs.release_stale(datetime.now(UTC) + timedelta(seconds=1))
    pending = await jobs.claim_analysis()

    assert audio_id in released
    assert pending is not None
    assert pending.id == audio_id
    with as_user(ana):
        audio = await PostgresAudioStore(engine).get(audio_id)
    assert audio is not None
    assert (audio.audio.status, audio.audio.attempts, audio.audio.analysis_requested) == (
        AudioStatus.DONE,
        1,
        False,
    )


async def test_un_analisis_pedido_otra_vez_a_medias_no_se_guarda(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana = people[0]
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    topic_id = _topic(sync_engine, "Prueba anal vieja")
    audio_id = await _done(engine, ana, 1)
    await jobs.save_analysis(audio_id, _analysis(topic_id))
    with as_user(ana):
        await store.request_analysis(audio_id, _audit(ana, "audio.reanalysis_requested"))
    taken = await jobs.claim_analysis()
    # Mientras el trabajador analiza, alguien lo vuelve a pedir (F7: corrigió un renglón).
    with as_user(ana):
        await store.request_analysis(audio_id, _audit(ana, "audio.reanalysis_requested"))

    stale = await jobs.save_analysis(audio_id, _analysis(topic_id, 39, "Viejo."))
    again = await jobs.claim_analysis()
    fresh = await jobs.save_analysis(audio_id, _analysis(topic_id, 12, "Nuevo."))
    with as_user(ana):
        detail = await store.get(audio_id)

    assert taken is not None
    assert again is not None
    assert (taken.id, again.id) == (audio_id, audio_id)
    assert (stale, fresh) == (False, True)
    assert detail is not None
    assert detail.analysis is not None
    assert (detail.analysis.level, detail.analysis.summary) == (12, "Nuevo.")
    assert detail.audio.analysis_requested is False


async def test_un_tema_borrado_deja_su_nombre_en_el_hallazgo(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana = people[0]
    jobs = PostgresAudioJobs(engine)
    topic_id = _topic(sync_engine, "Prueba anal borrado")
    audio_id = await _done(engine, ana, 1)
    await jobs.save_analysis(audio_id, _analysis(topic_id))

    with sync_engine.begin() as conn:
        conn.execute(text("DELETE FROM topics WHERE id = :id"), {"id": topic_id})
    # Y uno que se borró antes de guardar: el hallazgo entra sin tema.
    other = await _done(engine, ana, 2)
    await jobs.save_analysis(other, _analysis(topic_id))
    with as_user(ana):
        detail = await PostgresAudioStore(engine).get(audio_id)
        late = await PostgresAudioStore(engine).get(other)

    for found in (detail, late):
        assert found is not None
        assert found.analysis is not None
        assert [(f.topic_id, f.topic_name, f.color) for f in found.analysis.findings] == [
            (None, "Prueba anal", "red")
        ]


# --- el análisis de la IA (F7, migración 0004) ---------------------------------------

INSIGHT = AiInsight(
    version=1,
    subject=ConversationSubject("Entrega en la bodega", "B avisa que llegó el pollo."),
    category=CrimeCategory.DRUG_TRAFFICKING,
    ai_level=InterestLabel.HIGH,
    ai_level_reason="Hablan de una entrega.",
    speakers=(
        SpeakerProfile(
            "A",
            SpeakerRole.CALLER,
            "Pregunta.",
            None,
            Confidence.LOW,
            Evidence(0, 0.0, "Ya llegó el pollo"),
        ),
        # same_as va dentro del hablante: el CHECK de la migración 0004 no
        # mira adentro de las listas y lo deja pasar sin migración nueva.
        SpeakerProfile("B", SpeakerRole.UNKNOWN, "Una palabra.", None, Confidence.LOW, None, "A"),
    ),
    topics=(
        AiTopic(
            CrimeCategory.DRUG_TRAFFICKING,
            "el pollo",
            "Cocaína",
            Confidence.MEDIUM,
            Evidence(0, 0.0, "Ya llegó el pollo"),
        ),
    ),
    code_suggestions=(),
    places=(),
    times=(Mention("Ya", 1, 1.6),),
    discarded=1,
)


def _with_insight(topic_id: int) -> AudioAnalysis:
    return replace(_analysis(topic_id), summary_engine="openai/gpt-6-luna", insight=INSIGHT)


async def test_guarda_y_lee_insight(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, _, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    topic_id = _topic(sync_engine, "Prueba anal ia")
    audio_id = await _done(engine, ana, 1)

    await jobs.save_analysis(audio_id, _with_insight(topic_id))
    with as_user(ana):
        detail = await store.get(audio_id)
    # Volver a analizar sin IA (o con la IA caída) lo quita.
    await jobs.save_analysis(audio_id, _analysis(topic_id))
    with as_user(jefa):
        again = await store.get(audio_id)

    assert detail is not None
    assert detail.analysis is not None
    assert detail.analysis.insight == INSIGHT
    assert again is not None
    assert again.analysis is not None
    assert again.analysis.insight is None


async def test_lista_trae_subject_category_y_valoracion(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana = people[0]
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    topic_id = _topic(sync_engine, "Prueba anal lista")
    with_ai = await _done(engine, ana, 1)
    without_ai = await _done(engine, ana, 2)
    await jobs.save_analysis(with_ai, _with_insight(topic_id))
    await jobs.save_analysis(without_ai, _analysis(topic_id))

    with as_user(ana):
        listed = {a.id: a for a in await store.find(ana.user_id, AudioFilter(mine=True))}

    assert (listed[with_ai].subject, listed[with_ai].category) == (
        "Entrega en la bodega",
        "drug_trafficking",
    )
    assert (listed[without_ai].subject, listed[without_ai].category) == ("", None)
    # La valoración del análisis, para la lista y la carpeta.
    assert (listed[with_ai].ai_level, listed[without_ai].ai_level) == ("high", None)


async def test_la_carpeta_cuenta_por_valoracion_y_la_lista_filtra(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana = people[0]
    store, jobs, cases = (
        PostgresAudioStore(engine),
        PostgresAudioJobs(engine),
        PostgresCases(engine),
    )
    topic_id = _topic(sync_engine, "Prueba anal carpeta")
    high = await _done(engine, ana, 1)
    low = await _done(engine, ana, 2)
    unrated = await _done(engine, ana, 3)
    await jobs.save_analysis(high, _with_insight(topic_id))
    await jobs.save_analysis(
        low, replace(_with_insight(topic_id), insight=replace(INSIGHT, ai_level=InterestLabel.LOW))
    )
    await jobs.save_analysis(unrated, replace(_analysis(topic_id), topics=()))
    with as_user(ana):
        empty = await cases.add(
            ana.user_id,
            CaseDraft.validated("Vacía", "", CaseStatus.OPEN),
            _audit(ana, "case.created"),
        )
        case = await cases.add(
            ana.user_id,
            CaseDraft.validated("Con audios", "", CaseStatus.OPEN),
            _audit(ana, "case.created"),
        )
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE audios SET case_id = :c WHERE id IN (:h, :l, :u)"),
            {"c": case.id, "h": high, "l": low, "u": unrated},
        )

    with as_user(ana):
        found = {c.id: c for c in await cases.find(ana.user_id, mine=True)}
        one = await cases.get(case.id)
        only_low = await store.find(
            ana.user_id,
            AudioFilter(case_id=case.id, valuation=frozenset({InterestLabel.LOW})),
        )
        both = await store.find(
            ana.user_id,
            AudioFilter(valuation=frozenset({InterestLabel.LOW, InterestLabel.HIGH})),
        )

    assert one == found[case.id]
    assert found[case.id].audio_count == 3
    assert found[case.id].valuation == CaseValuation(high=1, medium=0, low=1, none=0, pending=1)
    # Cada audio de prueba dura 61 s.
    assert found[case.id].duration_seconds == 183
    assert found[case.id].top_topic == CaseTopic("Prueba anal", "red")
    assert (found[empty.id].audio_count, found[empty.id].valuation) == (0, CaseValuation())
    assert (found[empty.id].duration_seconds, found[empty.id].top_topic) == (0, None)
    assert [a.id for a in only_low] == [low]
    assert {a.id for a in both} == {high, low}


async def test_otra_persona_no_ve_el_insight(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    jobs = PostgresAudioJobs(engine)
    audio_id = await _done(engine, ana, 1)
    await jobs.save_analysis(audio_id, _with_insight(_topic(sync_engine, "Prueba anal ajena")))

    with as_user(pepe):
        hidden = await PostgresAudioStore(engine).get(audio_id)
        listed = await PostgresAudioStore(engine).find(pepe.user_id, AudioFilter())

    assert hidden is None
    assert audio_id not in [a.id for a in listed]
    with sync_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.role', 'user', true)"))
        conn.execute(text("SELECT set_config('app.username', :u, true)"), {"u": PEPE})
        seen = conn.execute(
            text("SELECT count(*) FROM analyses WHERE audio_id = :id AND insight IS NOT NULL"),
            {"id": audio_id},
        )
        assert seen.scalar_one() == 0


async def test_persona_no_escribe_analyses(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana = people[0]
    jobs = PostgresAudioJobs(engine)
    audio_id = await _done(engine, ana, 1)
    await jobs.save_analysis(audio_id, _with_insight(_topic(sync_engine, "Prueba anal escribe")))

    with sync_engine.connect() as conn:
        # Ni la dueña del audio cambia lo que dijo la IA: solo lo escribe el sistema.
        conn.execute(text("SELECT set_config('app.role', 'user', true)"))
        conn.execute(text("SELECT set_config('app.username', :u, true)"), {"u": ANA})
        changed = conn.execute(
            text("UPDATE analyses SET insight = NULL WHERE audio_id = :id"), {"id": audio_id}
        )
        assert changed.rowcount == 0
        conn.rollback()
    with as_user(ana):
        detail = await PostgresAudioStore(engine).get(audio_id)
    assert detail is not None
    assert detail.analysis is not None
    assert detail.analysis.insight == INSIGHT


async def test_el_diccionario_lee_uso_y_sugerencias_de_mis_audios(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    jobs, insights = PostgresAudioJobs(engine), PostgresDictionaryInsights(engine)
    topic_id = _topic(sync_engine, "Prueba anal sugeridas")
    suggestion = AiTopic(
        CrimeCategory.OTHER_CRIME,
        "la tía",
        "Podría ser un alias.",
        Confidence.LOW,
        Evidence(1, 1.6, "Ya"),
    )
    first = await _done(engine, ana, 1)
    second = await _done(engine, ana, 2)
    plain = await _done(engine, ana, 3)
    for audio_id in (first, second):
        await jobs.save_analysis(
            audio_id,
            replace(
                _with_insight(topic_id), insight=replace(INSIGHT, code_suggestions=(suggestion,))
            ),
        )
    await jobs.save_analysis(plain, _analysis(topic_id))

    with as_user(ana):
        usage = await insights.usage()
        raw = await insights.raw_suggestions()
        await insights.dismiss(ana.user_id, "la tia", "la tía", _audit(ana, "x.dismissed"))
        await insights.dismiss(ana.user_id, "la tia", "la tía", _audit(ana, "x.dismissed"))
        mine = await insights.dismissed(ana.user_id)
    with as_user(pepe):
        others = (
            await insights.usage(),
            await insights.raw_suggestions(),
            await insights.dismissed(pepe.user_id),
            # La base no deja ver lo descartado por otra persona.
            await insights.dismissed(ana.user_id),
        )

    assert [u for u in usage if u.topic_id == topic_id] == [KeywordUsage(topic_id, "el pollo", 3)]
    assert sorted(raw, key=lambda s: s.audio_id) == [
        RawSuggestion(first, "la tía", "Podría ser un alias."),
        RawSuggestion(second, "la tía", "Podría ser un alias."),
    ]
    assert mine == frozenset({"la tia"})
    assert others == ([], [], frozenset(), frozenset())
    with sync_engine.begin() as conn:
        logged = conn.execute(
            text("SELECT count(*) FROM audit_log WHERE user_id = :u AND action = 'x.dismissed'"),
            {"u": ana.username},
        ).scalar_one()
    # Descartar dos veces lo mismo deja un solo registro.
    assert logged == 1
