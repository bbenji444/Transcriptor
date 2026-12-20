"""Audios y carpetas contra el PostgreSQL de pruebas (``transcriptor_test``, migración 0002).

Con la seguridad por filas de verdad:

- cada quien ve sus audios y los de carpetas compartidas con él; el
  superusuario, todos; nadie más ve ni el audio ni su transcripción;
- solo quien lo subió lo mueve, lo reintenta o lo borra, aunque llegue al
  repositorio sin pasar por el caso de uso;
- una persona no mete un audio en la carpeta de otra;
- la cola entrega cada audio una sola vez (``FOR UPDATE SKIP LOCKED``),
  respeta la hora del reintento y recupera lo que quedó a medias;
- el borrado por antigüedad deja la transcripción;
- las carpetas: compartir, dejar de compartir y borrar (los audios quedan sueltos);
- cada cambio deja su registro en ``audit_log``;
- las palabras dudosas de cada renglón se guardan y se leen (F7, migración 0004);
- «separando hablantes» y «volver a transcribir» (F7): solo desde listo y con
  archivo, la dueña o el superusuario; sin cobro no aparta créditos; si falla,
  regresa a listo con su texto; al terminar se borra el análisis viejo.
- la corrección a mano (F7, migración 0005): la dueña y el superusuario,
  no quien ve la carpeta compartida; el original se conserva, el choque no
  escribe, se pide volver a analizar y restaurar regresa lo de la máquina.
- «Unir letras» y «Separar» (ADR-0008): con la misma política y el mismo
  disparador; todo o nada, sin pisar el original ni el texto.
"""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.audios_repository import PostgresAudioJobs, PostgresAudioStore
from app.adapters.persistence.cases_repository import PostgresCases
from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioFilter, SegmentChange, SpeakerMerge, SpeakerSplit
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel, TopicResult
from app.domain.audios import AudioDetail, AudioJob, AudioStatus, NewAudio
from app.domain.cases import CaseDraft, CaseStatus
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
from app.domain.transcription import Doubt, Segment, Transcript

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

BACKEND_DIR = Path(__file__).resolve().parents[2]
ANA = "prueba-audios-ana"
PEPE = "prueba-audios-pepe"
JEFA = "prueba-audios-jefa"
NAMES = {"a": ANA, "p": PEPE, "j": JEFA}
_THEIRS = "(SELECT id FROM users WHERE username IN (:a, :p, :j))"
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
        conn.execute(text(f"DELETE FROM audios WHERE user_id IN {_THEIRS}"), NAMES)  # noqa: S608 — texto fijo
        conn.execute(text(f"DELETE FROM case_shares WHERE owner_id IN {_THEIRS}"), NAMES)  # noqa: S608 — texto fijo
        conn.execute(text(f"DELETE FROM cases WHERE user_id IN {_THEIRS}"), NAMES)  # noqa: S608 — texto fijo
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
        _person(sync_engine, ANA, "Ana Audios", Role.USER),
        _person(sync_engine, PEPE, "Pepe Audios", Role.USER),
        _person(sync_engine, JEFA, "Jefa Audios", Role.SUPERUSER),
    )


@pytest.fixture
async def engine(settings: Settings, sync_engine: Engine) -> AsyncIterator[AsyncEngine]:
    async_engine = create_api_engine(settings.database_url(test=True))
    yield async_engine
    await async_engine.dispose()


def _audit(user: AuthUser | None, action: str) -> AuditEntry:
    return AuditEntry(Actor(user.username if user else "sistema", "198.51.100.7"), action, {})


def _new(user: AuthUser, case_id: int | None = None, name: str = "llamada.mp3") -> NewAudio:
    return NewAudio(
        user_id=user.user_id,
        case_id=case_id,
        name=name,
        mime_type="audio/mpeg",
        size_bytes=1024,
        duration_seconds=61,
        sha256="0" * 64,
        cost=2,
        purge_at=NOW + timedelta(days=90),
    )


def _draft(name: str, notes: str = "", status: CaseStatus = CaseStatus.OPEN) -> CaseDraft:
    return CaseDraft.validated(name, notes, status)


def _key(n: int) -> str:
    return f"{n:032x}"


async def _upload(
    store: PostgresAudioStore, user: AuthUser, n: int, case_id: int | None = None
) -> int:
    with as_user(user):
        audio = await store.add(
            _new(user, case_id, f"audio-{n}.mp3"), _key(n), _audit(user, "audio.uploaded")
        )
    return audio.id


async def test_quien_ve_que_audio(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store, cases = PostgresAudioStore(engine), PostgresCases(engine)
    with as_user(ana):
        case = await cases.add(ana.user_id, _draft("Caso", ""), _audit(ana, "case.created"))
    shared = await _upload(store, ana, 1, case.id)
    alone = await _upload(store, ana, 2)
    await PostgresAudioJobs(engine).claim(NOW)
    await PostgresAudioJobs(engine).finish(shared, TRANSCRIPT)

    with as_user(pepe):
        before = await store.find(pepe.user_id, AudioFilter())
    with as_user(ana):
        await cases.set_shares(case.id, ana.user_id, [pepe.user_id], _audit(ana, "case.shared"))
    with as_user(pepe):
        seen = await store.find(pepe.user_id, AudioFilter())
        detail = await store.get(shared)
        hidden = await store.get(alone)
        hidden_file = await store.file_of(alone)
    with as_user(jefa):
        everything = await store.find(jefa.user_id, AudioFilter())
    with as_user(ana):
        mine = await store.find(ana.user_id, AudioFilter(mine=True))
        found = await store.find(ana.user_id, AudioFilter(text="AUDIO-2"))
        in_case = await store.find(ana.user_id, AudioFilter(case_id=case.id))
        done = await store.find(ana.user_id, AudioFilter(statuses=frozenset({AudioStatus.DONE})))
        page = await store.find(ana.user_id, AudioFilter(limit=1))
        rest = await store.find(ana.user_id, AudioFilter(limit=1, before_id=page[0].id))

    assert before == []
    assert [a.id for a in seen] == [shared]
    assert detail is not None
    assert detail.audio.owner_name == "Ana Audios"
    assert [s.text for s in detail.segments] == ["¿Ya llegó el pollo?", "Ya."]
    assert (hidden, hidden_file) == (None, None)
    assert {a.id for a in everything} >= {shared, alone}
    assert [a.id for a in mine] == [alone, shared]
    assert [a.id for a in found] == [alone]
    assert [a.id for a in in_case] == [shared]
    assert [a.id for a in done] == [shared]
    assert ([a.id for a in page], [a.id for a in rest]) == ([alone], [shared])
    with sync_engine.begin() as conn:
        actions = conn.execute(
            text("SELECT action FROM audit_log WHERE user_id = :a ORDER BY id"), {"a": ANA}
        ).scalars()
        assert list(actions) == ["case.created", "audio.uploaded", "audio.uploaded", "case.shared"]


async def test_solo_quien_lo_subio_lo_cambia(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    store, cases = PostgresAudioStore(engine), PostgresCases(engine)
    with as_user(pepe):
        pepe_case = await cases.add(
            pepe.user_id, _draft("De Pepe", ""), _audit(pepe, "case.created")
        )
    audio_id = await _upload(store, ana, 1)

    with as_user(pepe):
        # Aunque se salte el caso de uso, la base no lo deja.
        assert await store.update(audio_id, ana.user_id, "x.mp3", None, _audit(pepe, "x")) is None
        assert await store.delete(audio_id, ana.user_id, _audit(pepe, "x")) is None
    with as_user(jefa):
        assert await store.update(audio_id, jefa.user_id, "x.mp3", None, _audit(jefa, "x")) is None
    with as_user(ana):
        assert await store.owns_case(ana.user_id, pepe_case.id) is False
        # Ni a mano mete su audio en la carpeta de otra persona.
        with pytest.raises(DBAPIError):
            await store.update(audio_id, ana.user_id, "x.mp3", pepe_case.id, _audit(ana, "x"))
        with pytest.raises(DBAPIError):
            await store.add(_new(ana, pepe_case.id), _key(9), _audit(ana, "audio.uploaded"))
        with pytest.raises(DBAPIError):
            await store.add(_new(pepe), _key(8), _audit(ana, "audio.uploaded"))
        renamed = await store.update(
            audio_id, ana.user_id, "nuevo.mp3", None, _audit(ana, "audio.updated")
        )
        assert await store.reserved_costs(ana.user_id) == [2]
        key = await store.delete(audio_id, ana.user_id, _audit(ana, "audio.deleted"))
        assert await store.get(audio_id) is None

    assert renamed is not None
    assert renamed.name == "nuevo.mp3"
    assert key == _key(1)


async def test_la_cola_entrega_cada_audio_una_vez(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    first = await _upload(store, ana, 1)
    second = await _upload(store, jefa, 2)
    claimed: list[AudioJob | None] = []

    async def take() -> None:
        claimed.append(await jobs.claim(NOW))

    async with anyio.create_task_group() as group:
        for _ in range(3):
            group.start_soon(take)

    taken = sorted(job.id for job in claimed if job)
    assert taken == [first, second]
    assert claimed.count(None) == 1
    by_id = {job.id: job for job in claimed if job}
    assert (by_id[first].is_superuser, by_id[second].is_superuser) == (False, True)
    assert (by_id[first].storage_key, by_id[first].attempts, by_id[first].cost) == (_key(1), 1, 2)


async def test_reintento_falla_y_recupera(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _upload(store, ana, 1)

    await jobs.claim(NOW)
    await jobs.postpone(audio_id, NOW + timedelta(minutes=5), "No respondió el motor.")
    assert await jobs.claim(NOW) is None
    again = await jobs.claim(NOW + timedelta(minutes=6))
    assert again is not None
    assert again.attempts == 2
    assert await jobs.release_stale(NOW + timedelta(hours=1)) == [audio_id]
    await jobs.claim(NOW + timedelta(minutes=6))
    await jobs.fail(audio_id, "El motor no pudo.")

    with as_user(ana):
        detail = await store.get(audio_id)
        assert detail is not None
        assert (detail.audio.status, detail.audio.error) == (
            AudioStatus.FAILED,
            "El motor no pudo.",
        )
        assert await store.reserved_costs(ana.user_id) == []
        retried = await store.retry(audio_id, ana.user_id, _audit(ana, "audio.retried"))
        assert await store.retry(audio_id, ana.user_id, _audit(ana, "audio.retried")) is None

    assert retried is not None
    assert (retried.status, retried.error, retried.attempts) == (AudioStatus.QUEUED, "", 0)


async def test_al_terminar_se_guarda_el_texto_y_a_los_90_dias_se_borra_el_archivo(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _upload(store, ana, 1)
    await jobs.claim(NOW)
    await jobs.finish(audio_id, TRANSCRIPT)
    # Volver a terminarlo reemplaza el texto, no lo duplica.
    await jobs.finish(audio_id, TRANSCRIPT)

    assert [e for e in await jobs.expired(NOW, 10) if e.audio_id == audio_id] == []
    expired = [
        e for e in await jobs.expired(NOW + timedelta(days=91), 10) if e.audio_id == audio_id
    ]
    assert [e.storage_key for e in expired] == [_key(1)]
    await jobs.mark_purged(audio_id, _audit(None, "audio.purged"))
    assert [
        e for e in await jobs.expired(NOW + timedelta(days=91), 10) if e.audio_id == audio_id
    ] == []

    with as_user(ana):
        detail = await store.get(audio_id)
        file = await store.file_of(audio_id)
    assert detail is not None
    assert (detail.audio.status, detail.audio.engine, detail.audio.speakers) == (
        AudioStatus.DONE,
        "fixture",
        2,
    )
    assert len(detail.segments) == 2
    assert detail.audio.playable is False
    assert file is not None
    assert file.deleted is True
    with sync_engine.begin() as conn:
        purged = conn.execute(
            text(
                "SELECT count(*) FROM audit_log WHERE action = 'audio.purged' AND entity_id = :id"
            ),
            {"id": str(audio_id)},
        ).scalar_one()
        assert purged == 1
        conn.execute(
            text("DELETE FROM audit_log WHERE action = 'audio.purged' AND entity_id = :id"),
            {"id": str(audio_id)},
        )


async def test_carpetas_compartir_y_borrar(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    store, cases = PostgresAudioStore(engine), PostgresCases(engine)
    with as_user(ana):
        case = await cases.add(ana.user_id, _draft(" Robo ", "Notas"), _audit(ana, "case.created"))
    audio_id = await _upload(store, ana, 1, case.id)

    with as_user(ana):
        shared = await cases.set_shares(
            case.id, ana.user_id, [pepe.user_id], _audit(ana, "case.shared")
        )
        people_list = await cases.people()
        active = await cases.active_ids([pepe.user_id, 999_999])
    with as_user(pepe):
        seen = await cases.get(case.id)
        pepe_list = await cases.find(pepe.user_id, mine=False)
        pepe_mine = await cases.find(pepe.user_id, mine=True)
        # Pepe la ve, pero no la cambia ni la borra.
        assert await cases.update(case.id, ana.user_id, _draft("X", ""), _audit(pepe, "x")) is None
        assert await cases.delete(case.id, ana.user_id, _audit(pepe, "x")) is False
        assert await cases.set_shares(case.id, ana.user_id, [], _audit(pepe, "x")) is None
    with as_user(jefa):
        boss = await cases.get(case.id)
    with as_user(ana):
        closed = await cases.update(
            case.id, ana.user_id, _draft("Robo", "", CaseStatus.CLOSED), _audit(ana, "case.updated")
        )
        unshared = await cases.set_shares(case.id, ana.user_id, [], _audit(ana, "case.shared"))
    with as_user(pepe):
        gone = await cases.get(case.id)
    with as_user(ana):
        assert await cases.delete(case.id, ana.user_id, _audit(ana, "case.deleted")) is True
        after = await cases.get(case.id)
        loose = await store.get(audio_id)

    assert (case.name, case.status, case.audio_count) == ("Robo", CaseStatus.OPEN, 0)
    assert shared is not None
    assert [p.display_name for p in shared.shared_with] == ["Pepe Audios"]
    assert {ana.user_id, pepe.user_id, jefa.user_id} <= {p.id for p in people_list}
    assert active == {pepe.user_id}
    assert seen is not None
    assert (seen.audio_count, seen.owner_name) == (1, "Ana Audios")
    assert case.id in [c.id for c in pepe_list]
    assert case.id not in [c.id for c in pepe_mine]
    assert boss is not None
    assert closed is not None
    assert closed.status is CaseStatus.CLOSED
    assert unshared is not None
    assert unshared.shared_with == ()
    assert gone is None
    assert after is None
    assert loose is not None
    assert loose.audio.case_id is None


async def test_segmentos_guardan_y_leen_dudas(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _upload(store, ana, 1)
    await jobs.claim(NOW)
    doubtful = Transcript(
        segments=(
            Segment("A", 0, 1.5, "¿Qué onda, Chuy?", (Doubt(11, 15, 0.42),)),
            Segment("B", 1.6, 3, "Ya."),
        ),
        language="es",
        duration_seconds=3,
        engine="openai/gpt-transcribe+gpt-4o-transcribe-diarize",
    )

    await jobs.finish(audio_id, doubtful)
    with as_user(ana):
        detail = await store.get(audio_id)

    assert detail is not None
    assert [s.doubts for s in detail.segments] == [(Doubt(11, 15, 0.42),), ()]
    assert [(s.text, s.doubts) for s in await jobs.segments_of(audio_id)] == [
        (s.text, s.doubts) for s in doubtful.segments
    ]
    with sync_engine.connect() as conn:
        stored = conn.execute(
            text("SELECT doubts FROM transcript_segments WHERE audio_id = :id ORDER BY position"),
            {"id": audio_id},
        ).scalars()
        assert list(stored) == [[{"start": 11, "end": 15, "probability": 0.42}], []]


# --- «separando hablantes» y «volver a transcribir» (F7, migración 0004) -------------

NEW_TEXT = Transcript(
    segments=(Segment("A", 0, 2, "Ya llegó el pollo."),),
    language="es",
    duration_seconds=2,
    engine="openai/gpt-transcribe+gpt-4o-transcribe-diarize",
)
OLD_ANALYSIS = AudioAnalysis(
    level=39,
    label=InterestLabel.LOW,
    summary="Hablan de una entrega.",
    summary_engine="extractivo",
    topics=(TopicResult(None, "Narcotráfico", "violet", 1, 1, 39),),
    findings=(FindingView(0, 12, 20, 0.0, "el pollo", "Cocaína", None, "Narcotráfico", "violet"),),
)


async def _done(store: PostgresAudioStore, jobs: PostgresAudioJobs, user: AuthUser, n: int) -> int:
    """Un audio de ``user`` ya transcrito (listo), como lo deja el trabajador."""
    audio_id = await _upload(store, user, n)
    job = await jobs.claim(NOW)
    assert job is not None
    assert job.id == audio_id
    await jobs.finish(audio_id, TRANSCRIPT)
    return audio_id


def _redo_row(sync_engine: Engine, audio_id: int) -> tuple[bool, bool]:
    with sync_engine.connect() as conn:
        row = conn.execute(
            text("SELECT redo_requested_at IS NOT NULL, redo_charge FROM audios WHERE id = :id"),
            {"id": audio_id},
        ).one()
    return bool(row[0]), bool(row[1])


async def test_advance_solo_desde_transcribing(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _upload(store, ana, 1)

    await jobs.advance(audio_id, AudioStatus.DIARIZING)
    with as_user(ana):
        queued = await store.get(audio_id)
    await jobs.claim(NOW)
    await jobs.advance(audio_id, AudioStatus.DIARIZING)
    with as_user(ana):
        diarizing = await store.get(audio_id)
        # «Separando hablantes» también aparta los créditos.
        reserved = await store.reserved_costs(ana.user_id)
    await jobs.finish(audio_id, TRANSCRIPT, AudioStatus.ANALYZING)
    await jobs.advance(audio_id, AudioStatus.DIARIZING)
    with as_user(ana):
        analyzing = await store.get(audio_id)

    assert queued is not None
    assert diarizing is not None
    assert analyzing is not None
    assert [d.audio.status for d in (queued, diarizing, analyzing)] == [
        AudioStatus.QUEUED,
        AudioStatus.DIARIZING,
        AudioStatus.ANALYZING,
    ]
    assert reserved == [2]
    with pytest.raises(ValueError, match="Etapa"):
        await jobs.advance(audio_id, AudioStatus.DONE)


async def test_request_redo_solo_desde_done_con_archivo(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    done = await _done(store, jobs, ana, 1)
    purged = await _done(store, jobs, ana, 2)
    await jobs.mark_purged(purged, _audit(None, "audio.purged"))
    others = await _done(store, jobs, ana, 3)
    queued = await _upload(store, ana, 4)

    with as_user(pepe):
        # Ni lo ve ni lo puede cambiar, aunque se salte el caso de uso.
        by_pepe = await store.request_redo(done, True, _audit(pepe, "x"))
    with as_user(ana):
        not_done = await store.request_redo(queued, True, _audit(ana, "x"))
        no_file = await store.request_redo(purged, True, _audit(ana, "x"))
        mine = await store.request_redo(done, True, _audit(ana, "audio.retranscribe_requested"))
        twice = await store.request_redo(done, True, _audit(ana, "x"))
    with as_user(jefa):
        boss = await store.request_redo(others, False, _audit(jefa, "audio.retranscribe_requested"))

    assert (by_pepe, not_done, no_file, twice) == (None, None, None, None)
    assert mine is not None
    assert (mine.status, mine.redo_pending, mine.error, mine.attempts) == (
        AudioStatus.QUEUED,
        True,
        "",
        0,
    )
    assert boss is not None
    assert boss.redo_pending is True
    assert _redo_row(sync_engine, done) == (True, True)
    assert _redo_row(sync_engine, others) == (True, False)
    with sync_engine.begin() as conn:
        logged = conn.execute(
            text(
                "SELECT entity_id FROM audit_log WHERE action = 'audio.retranscribe_requested' "
                "AND entity_id IN (:a, :b) ORDER BY id"
            ),
            {"a": str(done), "b": str(others)},
        ).scalars()
        assert list(logged) == [str(done), str(others)]
        # El purgado lo firma el sistema: no lo borra la limpieza por persona.
        conn.execute(
            text("DELETE FROM audit_log WHERE action = 'audio.purged' AND entity_id = :id"),
            {"id": str(purged)},
        )


async def test_claim_de_redo_trae_redo_y_chargeable(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    free = await _done(store, jobs, ana, 1)
    paid = await _done(store, jobs, ana, 2)
    with as_user(jefa):
        await store.request_redo(free, False, _audit(jefa, "audio.retranscribe_requested"))
    with as_user(ana):
        await store.request_redo(paid, True, _audit(ana, "audio.retranscribe_requested"))

    first = await jobs.claim(NOW)
    second = await jobs.claim(NOW)
    fresh = await _upload(store, ana, 3)
    plain = await jobs.claim(NOW)

    assert first is not None
    assert second is not None
    assert plain is not None
    assert (first.id, first.redo, first.chargeable, first.attempts) == (free, True, False, 1)
    assert (second.id, second.redo, second.chargeable) == (paid, True, True)
    assert (plain.id, plain.redo, plain.chargeable) == (fresh, False, True)


async def test_finish_borra_analisis_viejo_y_limpia_redo(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, _, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _done(store, jobs, ana, 1)
    await jobs.save_analysis(audio_id, OLD_ANALYSIS)
    with as_user(jefa):
        await store.request_redo(audio_id, False, _audit(jefa, "audio.retranscribe_requested"))
    with as_user(ana):
        waiting = await store.get(audio_id)

    await jobs.claim(NOW)
    await jobs.finish(audio_id, NEW_TEXT, AudioStatus.ANALYZING)
    with as_user(ana):
        redone = await store.get(audio_id)

    # Mientras espera, se ve el texto y el análisis de antes.
    assert waiting is not None
    assert waiting.analysis is not None
    assert [s.text for s in waiting.segments] == ["¿Ya llegó el pollo?", "Ya."]
    assert redone is not None
    assert (redone.audio.status, redone.audio.engine, redone.audio.redo_pending) == (
        AudioStatus.ANALYZING,
        NEW_TEXT.engine,
        False,
    )
    assert [s.text for s in redone.segments] == ["Ya llegó el pollo."]
    assert redone.analysis is None
    assert redone.audio.interest_level is None
    assert _redo_row(sync_engine, audio_id) == (False, True)
    with sync_engine.connect() as conn:
        findings = conn.execute(
            text("SELECT count(*) FROM findings WHERE audio_id = :id"), {"id": audio_id}
        ).scalar_one()
    assert findings == 0


async def test_fail_de_redo_regresa_a_done_con_error(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _done(store, jobs, ana, 1)
    await jobs.save_analysis(audio_id, OLD_ANALYSIS)
    with as_user(ana):
        before = await store.get(audio_id)
        await store.request_redo(audio_id, True, _audit(ana, "audio.retranscribe_requested"))
    await jobs.claim(NOW)

    status = await jobs.fail(audio_id, "El motor no pudo.")
    plain = await _upload(store, ana, 2)
    await jobs.claim(NOW)
    plain_status = await jobs.fail(plain, "El motor no pudo.")
    with as_user(ana):
        after = await store.get(audio_id)

    assert (status, plain_status) == (AudioStatus.DONE, AudioStatus.FAILED)
    assert before is not None
    assert after is not None
    assert (after.audio.status, after.audio.error, after.audio.redo_pending) == (
        AudioStatus.DONE,
        "El motor no pudo.",
        False,
    )
    assert after.audio.finished_at == before.audio.finished_at
    assert after.segments == before.segments
    assert after.analysis is not None
    assert _redo_row(sync_engine, audio_id) == (False, True)


async def test_release_regresa_diarizing_a_la_cola(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    plain = await _upload(store, ana, 1)
    await jobs.claim(NOW)
    await jobs.advance(plain, AudioStatus.DIARIZING)
    redo = await _done(store, jobs, ana, 2)
    with as_user(ana):
        await store.request_redo(redo, True, _audit(ana, "audio.retranscribe_requested"))
    await jobs.claim(NOW)
    await jobs.advance(redo, AudioStatus.DIARIZING)

    released = await jobs.release_stale(NOW + timedelta(hours=1))
    with as_user(ana):
        found = {a.id: a for a in await store.find(ana.user_id, AudioFilter())}

    assert {plain, redo} <= set(released)
    assert (found[plain].status, found[plain].redo_pending) == (AudioStatus.QUEUED, False)
    # Volver a transcribir sigue pendiente.
    assert (found[redo].status, found[redo].redo_pending) == (AudioStatus.QUEUED, True)


async def test_reserved_no_cuenta_redo_sin_cobro(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    free = await _done(store, jobs, ana, 1)
    paid = await _done(store, jobs, ana, 2)
    with as_user(jefa):
        await store.request_redo(free, False, _audit(jefa, "audio.retranscribe_requested"))
    with as_user(ana):
        await store.request_redo(paid, True, _audit(ana, "audio.retranscribe_requested"))
        reserved = await store.reserved_costs(ana.user_id)

    assert reserved == [2]


# --- corrección a mano (F7, parte 2; migración 0005) ---

_DOUBTFUL = Transcript(
    segments=(
        Segment("A", 0, 1.5, "¿Ya llegó el pollo?", (Doubt(13, 18, 0.4),)),
        Segment("B", 1.6, 3, "Ya.", (Doubt(0, 2, 0.3),)),
    ),
    language="es",
    duration_seconds=3,
    engine="fixture",
)


def _change(
    text_: str | None, speaker: str | None, base: str, editor: AuthUser, base_speaker: str = "A"
) -> SegmentChange:
    return SegmentChange(
        text=text_,
        speaker=speaker,
        base_text=base,
        base_speaker=base_speaker,
        editor_id=editor.user_id,
    )


def _segment_row(sync_engine: Engine, audio_id: int, position: int) -> tuple[object, ...]:
    with sync_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT text, speaker, original_text, original_speaker, edited_by, "
                "edited_at IS NOT NULL, jsonb_array_length(doubts) "
                "FROM transcript_segments WHERE audio_id = :a AND position = :p"
            ),
            {"a": audio_id, "p": position},
        ).one()
    return tuple(row)


async def _shared_with_doubts(engine: AsyncEngine, ana: AuthUser, pepe: AuthUser) -> int:
    """Un audio listo de Ana, en una carpeta compartida con Pepe, con palabras dudosas."""
    store, jobs, cases = (
        PostgresAudioStore(engine),
        PostgresAudioJobs(engine),
        PostgresCases(engine),
    )
    with as_user(ana):
        case = await cases.add(ana.user_id, _draft("Caso", ""), _audit(ana, "case.created"))
        await cases.set_shares(case.id, ana.user_id, [pepe.user_id], _audit(ana, "case.shared"))
    audio_id = await _upload(store, ana, 1, case.id)
    # Sin tomarlo de la cola: la base de pruebas la comparten otras pruebas.
    await jobs.finish(audio_id, _DOUBTFUL)
    return audio_id


async def test_corregir_un_renglon(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _shared_with_doubts(engine, ana, pepe)
    edited = "¿Ya llegó el pollito?"

    with as_user(pepe):
        # La ve por la carpeta compartida, pero aunque se salte el caso de uso no la cambia.
        by_pepe = await store.edit_segment(
            audio_id, 0, _change("Pepe", "A", _DOUBTFUL.segments[0].text, pepe), _audit(pepe, "x")
        )
    with as_user(ana):
        mine = await store.edit_segment(
            audio_id,
            0,
            _change(edited, "C", _DOUBTFUL.segments[0].text, ana),
            _audit(ana, "audio.segment_edited"),
        )
        stale = await store.edit_segment(
            audio_id, 0, _change("Viejo", "A", "¿Ya llegó el pollo?", ana), _audit(ana, "x")
        )
        missing = await store.edit_segment(
            audio_id, 9, _change("Nada", "A", "Nada", ana), _audit(ana, "x")
        )
        detail = await store.get(audio_id)
    with as_user(jefa):
        boss = await store.edit_segment(
            audio_id, 0, _change("Lo de la jefa", "A", edited, jefa, "C"), _audit(jefa, "x")
        )
    with as_user(jefa):
        # Solo el hablante: las dudas del renglón se quedan.
        speaker_only = await store.edit_segment(
            audio_id, 1, _change(None, "A", "Ya.", jefa, "B"), _audit(jefa, "x")
        )
    worker_sees = await jobs.segments_of(audio_id)
    after_edits = _segment_row(sync_engine, audio_id, 0)

    assert (by_pepe, stale, missing) == (None, None, None)
    assert mine is not None
    assert (mine.text, mine.speaker, mine.doubts) == (edited, "C", ())
    assert mine.edit is not None
    assert (mine.edit.editor_name, mine.edit.original_text, mine.edit.original_speaker) == (
        "Ana Audios",
        "¿Ya llegó el pollo?",
        "A",
    )
    assert detail is not None
    assert detail.edited_segments == 1
    assert detail.segments[0].edit is not None
    assert detail.segments[0].edit.editor_name == "Ana Audios"
    # «A» pasó a «C»: siguen siendo dos voces (C y B).
    assert (detail.audio.analysis_requested, detail.audio.speakers) == (True, 2)
    assert boss is not None
    assert boss.edit is not None
    # La segunda corrección cambia quién, pero no pisa el original de la máquina.
    assert after_edits == ("Lo de la jefa", "A", "¿Ya llegó el pollo?", "A", jefa.user_id, True, 0)
    assert speaker_only is not None
    assert (speaker_only.speaker, len(speaker_only.doubts)) == ("A", 1)
    assert [s.text for s in worker_sees] == ["Lo de la jefa", "Ya."]
    with sync_engine.connect() as conn:
        voices = conn.execute(
            text("SELECT speakers FROM audios WHERE id = :id"), {"id": audio_id}
        ).scalar_one()
    # Los dos renglones quedaron en «A».
    assert voices == 1


async def test_el_choque_tambien_revisa_el_hablante(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, jefa = people
    store = PostgresAudioStore(engine)
    audio_id = await _shared_with_doubts(engine, ana, pepe)
    base = _DOUBTFUL.segments[0].text

    with as_user(jefa):
        # La jefa pasa el renglón de «A» a «C» sin tocar el texto.
        moved = await store.edit_segment(
            audio_id, 0, _change(None, "C", base, jefa), _audit(jefa, "x")
        )
    with as_user(ana):
        # Ana tenía en pantalla «A»: su cambio a «B» choca aunque el texto sea igual.
        clash = await store.edit_segment(
            audio_id, 0, _change(None, "B", base, ana), _audit(ana, "x")
        )
        # Solo el texto, con lo que hay ahora: el hablante de la jefa se queda.
        text_only = await store.edit_segment(
            audio_id, 0, _change("Otro texto", None, base, ana, "C"), _audit(ana, "x")
        )

    assert moved is not None
    assert clash is None
    assert text_only is not None
    assert (text_only.text, text_only.speaker, text_only.doubts) == ("Otro texto", "C", ())


async def test_restaurar_un_renglon(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store = PostgresAudioStore(engine)
    audio_id = await _shared_with_doubts(engine, ana, pepe)
    with as_user(jefa):
        await store.edit_segment(
            audio_id,
            0,
            _change("Otro", "C", "¿Ya llegó el pollo?", jefa),
            _audit(jefa, "audio.segment_edited"),
        )
        # Solo el hablante: las dudas del renglón se quedan.
        await store.edit_segment(
            audio_id, 1, _change(None, "A", "Ya.", jefa, "B"), _audit(jefa, "x")
        )

    with as_user(pepe):
        assert await store.restore_segment(audio_id, 0, _audit(pepe, "x")) is None
    with as_user(ana):
        restored = await store.restore_segment(audio_id, 0, _audit(ana, "audio.segment_restored"))
        twice = await store.restore_segment(audio_id, 0, _audit(ana, "x"))
        kept_doubts = await store.restore_segment(audio_id, 1, _audit(ana, "x"))

    assert restored is not None
    assert (restored.text, restored.speaker, restored.edit, restored.doubts) == (
        "¿Ya llegó el pollo?",
        "A",
        None,
        (),
    )
    assert twice is None
    assert kept_doubts is not None
    assert (kept_doubts.speaker, len(kept_doubts.doubts)) == ("B", 1)
    assert _segment_row(sync_engine, audio_id, 0) == (
        "¿Ya llegó el pollo?",
        "A",
        None,
        None,
        None,
        False,
        0,
    )
    with sync_engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT action, payload FROM audit_log "
                "WHERE entity_id = :id AND action LIKE 'audio.segment_%' AND user_id = :u "
                "ORDER BY id"
            ),
            {"id": str(audio_id), "u": ana.username},
        ).all()
        speakers = conn.execute(
            text("SELECT speakers FROM audios WHERE id = :id"), {"id": audio_id}
        ).scalar_one()
    assert [row[0] for row in rows] == ["audio.segment_restored"]
    assert speakers == 2
    # La base apunta cuándo cambió el texto o el hablante, también al
    # restaurar: los hallazgos de antes ya no cuadran (ADR-0008).
    assert restored.changed_at is not None
    assert kept_doubts.changed_at is not None
    with as_user(ana):
        detail = await store.get(audio_id)
    assert detail is not None
    assert [s.changed_at is not None for s in detail.segments] == [True, True]


async def test_un_renglon_que_no_cambio_no_tiene_hora_de_cambio(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _shared_with_doubts(engine, ana, pepe)

    with as_user(ana):
        detail = await store.get(audio_id)

    assert detail is not None
    assert [s.changed_at for s in detail.segments] == [None, None]


async def test_no_se_corrige_un_audio_ocupado(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, _, _ = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _done(store, jobs, ana, 1)
    queued = await _upload(store, ana, 2)
    base = TRANSCRIPT.segments[0].text

    with as_user(ana):
        not_done = await store.edit_segment(
            queued, 0, _change("Otro", "A", base, ana), _audit(ana, "x")
        )
        await store.request_redo(audio_id, True, _audit(ana, "audio.retranscribe_requested"))
        redo = await store.edit_segment(
            audio_id, 0, _change("Otro", "A", base, ana), _audit(ana, "x")
        )
        detail = await store.get(audio_id)

    assert (not_done, redo) == (None, None)
    assert detail is not None
    assert detail.segments[0].text == base


# --- «Unir letras» y «Separar» (F7, parte 2; ADR-0008) ---

# Dos voces que la máquina partió en cuatro letras (patrón medido el
# 14/12/2026; texto sintético).
_FOUR = Transcript(
    segments=(
        Segment("A", 0, 2, "Bueno, ¿quién habla?"),
        Segment("B", 2, 4, "Soy yo, el de la tienda."),
        Segment("C", 4, 6, "Ah, ¿y qué pasó?", (Doubt(4, 7, 0.4),)),
        Segment("D", 6, 8, "Nada, ya quedó."),
        Segment("C", 8, 9, "Va."),
    ),
    language="es",
    duration_seconds=9,
    engine="fixture",
)


async def _four_letters(engine: AsyncEngine, ana: AuthUser, pepe: AuthUser) -> int:
    """Un audio listo de Ana con cuatro letras, en una carpeta compartida con Pepe."""
    store, jobs, cases = (
        PostgresAudioStore(engine),
        PostgresAudioJobs(engine),
        PostgresCases(engine),
    )
    with as_user(ana):
        case = await cases.add(ana.user_id, _draft("Caso", ""), _audit(ana, "case.created"))
        await cases.set_shares(case.id, ana.user_id, [pepe.user_id], _audit(ana, "case.shared"))
    audio_id = await _upload(store, ana, 1, case.id)
    await jobs.finish(audio_id, _FOUR)
    return audio_id


def _merge_audit(user: AuthUser, lines: int) -> AuditEntry:
    return AuditEntry(
        Actor(user.username, "198.51.100.7"),
        "audio.speakers_merged",
        {"name": "audio-1.mp3", "from": "C", "into": "A", "lines": lines},
    )


def _rows(sync_engine: Engine, audio_id: int) -> list[tuple[object, ...]]:
    with sync_engine.connect() as conn:
        return [
            tuple(row)
            for row in conn.execute(
                text(
                    "SELECT speaker, original_speaker, original_text IS NOT NULL, edited_by, "
                    "jsonb_array_length(doubts), changed_at IS NOT NULL "
                    "FROM transcript_segments WHERE audio_id = :a ORDER BY position"
                ),
                {"a": audio_id},
            )
        ]


async def test_unir_letras_con_la_seguridad_de_la_base(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store = PostgresAudioStore(engine)
    audio_id = await _four_letters(engine, ana, pepe)
    merge = SpeakerMerge((2, 4), "C", "A", ana.user_id)

    with as_user(pepe):
        # La ve por la carpeta compartida, pero ni saltándose el caso de uso une.
        by_pepe = await store.merge_speakers(
            audio_id, SpeakerMerge((2, 4), "C", "A", pepe.user_id), _merge_audit(pepe, 2)
        )
    untouched = _rows(sync_engine, audio_id)
    with as_user(ana):
        merged = await store.merge_speakers(audio_id, merge, _merge_audit(ana, 2))
        detail = await store.get(audio_id)

    assert by_pepe is False
    assert [row[0] for row in untouched] == ["A", "B", "C", "D", "C"]
    assert merged is True
    # Los de «C» pasan a «A» con su original; el texto y las dudas se quedan.
    assert _rows(sync_engine, audio_id) == [
        ("A", None, False, None, 0, False),
        ("B", None, False, None, 0, False),
        ("A", "C", True, ana.user_id, 1, True),
        ("D", None, False, None, 0, False),
        ("A", "C", True, ana.user_id, 0, True),
    ]
    assert detail is not None
    assert [s.text for s in detail.segments] == [s.text for s in _FOUR.segments]
    # Sin volver a nombrar: A, B y D; el análisis queda pedido.
    assert (detail.audio.speakers, detail.audio.analysis_requested) == (3, True)
    assert detail.edited_segments == 2
    with sync_engine.connect() as conn:
        payloads = conn.execute(
            text(
                "SELECT payload FROM audit_log WHERE entity_id = :id "
                "AND action = 'audio.speakers_merged'"
            ),
            {"id": str(audio_id)},
        ).scalars()
        assert list(payloads) == [{"name": "audio-1.mp3", "from": "C", "into": "A", "lines": 2}]
    with as_user(jefa):
        # Ya no hay «C»: unirla otra vez no escribe nada.
        again = await store.merge_speakers(audio_id, merge, _merge_audit(jefa, 2))
    assert again is False


async def test_unir_es_todo_o_nada(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _four_letters(engine, ana, pepe)

    with as_user(ana):
        # Solo uno de los dos renglones de «C»: otra persona movió el otro en medio.
        partial = await store.merge_speakers(
            audio_id, SpeakerMerge((2,), "C", "A", ana.user_id), _merge_audit(ana, 1)
        )
        # Un renglón que ya no es de «C».
        stale = await store.merge_speakers(
            audio_id, SpeakerMerge((2, 3), "C", "A", ana.user_id), _merge_audit(ana, 2)
        )
        # Hacia una letra sin renglones.
        nowhere = await store.merge_speakers(
            audio_id, SpeakerMerge((2, 4), "C", "Z", ana.user_id), _merge_audit(ana, 2)
        )

    assert (partial, stale, nowhere) == (False, False, False)
    assert [row[0] for row in _rows(sync_engine, audio_id)] == ["A", "B", "C", "D", "C"]
    with sync_engine.connect() as conn:
        requested, logged = conn.execute(
            text(
                "SELECT analysis_requested_at IS NOT NULL, "
                "(SELECT count(*) FROM audit_log WHERE entity_id = :sid "
                "AND action = 'audio.speakers_merged') FROM audios WHERE id = :id"
            ),
            {"id": audio_id, "sid": str(audio_id)},
        ).one()
    assert (requested, logged) == (False, 0)


async def test_separar_regresa_la_letra_y_conserva_el_texto_corregido(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store = PostgresAudioStore(engine)
    audio_id = await _four_letters(engine, ana, pepe)
    with as_user(ana):
        await store.edit_segment(
            audio_id, 4, _change("Va, pues.", None, "Va.", ana, "C"), _audit(ana, "x")
        )
        await store.merge_speakers(
            audio_id, SpeakerMerge((2, 4), "C", "A", ana.user_id), _merge_audit(ana, 2)
        )
    split_audit = AuditEntry(
        Actor(jefa.username, "198.51.100.7"),
        "audio.speakers_split",
        {"name": "audio-1.mp3", "letter": "C", "lines": 2},
    )

    with as_user(pepe):
        by_pepe = await store.split_speaker(
            audio_id, SpeakerSplit((2, 4), "C", pepe.user_id), split_audit
        )
    with as_user(jefa):
        wrong = await store.split_speaker(
            audio_id, SpeakerSplit((2,), "C", jefa.user_id), split_audit
        )
        split = await store.split_speaker(
            audio_id, SpeakerSplit((2, 4), "C", jefa.user_id), split_audit
        )
        detail = await store.get(audio_id)

    assert (by_pepe, wrong, split) == (False, False, True)
    rows = _rows(sync_engine, audio_id)
    # El renglón 2 vuelve a ser de la máquina (sin marca, con su duda); el 4
    # regresa a «C» y sigue corregido en el texto, ahora por la jefa.
    assert rows[2] == ("C", None, False, None, 1, True)
    assert rows[4] == ("C", "C", True, jefa.user_id, 0, True)
    assert detail is not None
    assert detail.segments[4].text == "Va, pues."
    assert (detail.audio.speakers, detail.edited_segments) == (4, 1)


async def test_la_base_no_deja_pisar_el_original_al_unir(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    audio_id = await _four_letters(engine, ana, pepe)

    # Una consulta con un error (guarda otro original) la rechaza el disparador.
    with as_user(ana), pytest.raises(DBAPIError, match="no se pisa"):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE transcript_segments SET speaker = 'A', edited_by = :u, "
                    "edited_at = now(), original_speaker = 'B', original_text = text "
                    "WHERE audio_id = :id AND speaker = 'C'"
                ),
                {"u": ana.user_id, "id": audio_id},
            )


async def test_no_se_une_un_audio_ocupado(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _four_letters(engine, ana, pepe)

    with as_user(ana):
        await store.request_redo(audio_id, True, _audit(ana, "audio.retranscribe_requested"))
        merged = await store.merge_speakers(
            audio_id, SpeakerMerge((2, 4), "C", "A", ana.user_id), _merge_audit(ana, 2)
        )

    assert merged is False


def _name_audit(user: AuthUser, letter: str) -> AuditEntry:
    return AuditEntry(
        Actor(user.username, "198.51.100.7"),
        "audio.speaker_named",
        {"name": "audio-1.mp3", "letter": letter, "cleared": False},
    )


async def test_nombrar_participantes_con_la_seguridad_de_la_base(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store, jobs = PostgresAudioStore(engine), PostgresAudioJobs(engine)
    audio_id = await _four_letters(engine, ana, pepe)

    with as_user(pepe):
        # La ve por la carpeta compartida, pero ni saltándose el caso de uso nombra.
        by_pepe = await store.name_speaker(audio_id, "A", "Pepe dice", _name_audit(pepe, "A"))
    with as_user(ana):
        by_ana = await store.name_speaker(audio_id, "A", "Juan Pérez", _name_audit(ana, "A"))
    with as_user(jefa):
        by_jefa = await store.name_speaker(audio_id, "B", "El Chuy", _name_audit(jefa, "B"))
    with as_user(ana):
        detail = await store.get(audio_id)

    assert (by_pepe, by_ana, by_jefa) == (False, True, True)
    assert detail is not None
    assert detail.audio.speaker_names == {"A": "Juan Pérez", "B": "El Chuy"}
    # El nombre no cambia renglones ni pide volver a analizar.
    assert detail.audio.analysis_requested is False
    assert detail.edited_segments == 0
    with sync_engine.connect() as conn:
        payloads = list(
            conn.execute(
                text(
                    "SELECT payload FROM audit_log WHERE entity_id = :id "
                    "AND action = 'audio.speaker_named' ORDER BY id"
                ),
                {"id": str(audio_id)},
            ).scalars()
        )
    assert [p["letter"] for p in payloads] == ["A", "B"]
    assert "Juan" not in str(payloads)

    with as_user(ana):
        cleared = await store.name_speaker(audio_id, "B", "", _name_audit(ana, "B"))
        after_clear = await store.get(audio_id)
    assert cleared is True
    assert after_clear is not None
    assert after_clear.audio.speaker_names == {"A": "Juan Pérez"}

    # Volver a transcribir deja letras que pueden ser otras personas: se vacía.
    await jobs.finish(audio_id, _FOUR)
    with as_user(ana):
        redone = await store.get(audio_id)
    assert redone is not None
    assert redone.audio.speaker_names == {}


async def test_la_base_solo_guarda_un_objeto_de_nombres(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    audio_id = await _four_letters(engine, ana, pepe)
    with pytest.raises(IntegrityError), sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE audios SET speaker_names = '[]'::jsonb WHERE id = :id"), {"id": audio_id}
        )


# --- «Unir con el siguiente» y «Separar» renglones (F8, migración 0007; ADR-0009) -----

# Lo que mide «Soy yo, el de la tienda.» más el espacio: lo que se recorren
# las letras del renglón absorbido.
_JOIN_OFFSET = len("Soy yo, el de la tienda.") + 1
_JOIN_ANALYSIS = AudioAnalysis(
    level=10,
    label=InterestLabel.LOW,
    summary="Preguntan qué pasó.",
    summary_engine="extractivo",
    topics=(TopicResult(None, "Tema", "violet", 3, 3, 10),),
    findings=(
        FindingView(1, 8, 10, 2.0, "el", "Clave", None, "Tema", "violet"),
        FindingView(2, 4, 7, 4.0, "y", "Clave", None, "Tema", "violet"),
        FindingView(3, 0, 4, 6.0, "nada", "Clave", None, "Tema", "violet"),
        FindingView(4, 0, 2, 8.0, "va", "Clave", None, "Tema", "violet"),
    ),
    insight=AiInsight(
        version=1,
        subject=ConversationSubject("Una llamada corta", "Preguntan qué pasó."),
        category=CrimeCategory.OTHER_CRIME,
        ai_level=InterestLabel.LOW,
        ai_level_reason="Sin señales.",
        speakers=(
            SpeakerProfile(
                "C", SpeakerRole.UNKNOWN, "Pregunta.", None, Confidence.LOW, Evidence(2, 4.0, "Ah")
            ),
        ),
        topics=(
            AiTopic(
                CrimeCategory.OTHER_CRIME, "nada", "Clave", Confidence.LOW, Evidence(3, 6.0, "Nada")
            ),
        ),
        code_suggestions=(),
        places=(Mention("la tienda", 1, 2.0),),
        times=(Mention("ya", 4, 8.0),),
        discarded=0,
    ),
)


def _join_audit(user: AuthUser, action: str = "audio.segments_joined") -> AuditEntry:
    return AuditEntry(
        Actor(user.username, "198.51.100.7"), action, {"name": "audio-1.mp3", "position": 1}
    )


def _lines(sync_engine: Engine, audio_id: int) -> list[tuple[object, ...]]:
    with sync_engine.connect() as conn:
        return [
            tuple(row)
            for row in conn.execute(
                text(
                    "SELECT position, speaker, start_seconds, end_seconds, text, doubts, "
                    "jsonb_array_length(joined_parts), changed_at IS NOT NULL "
                    "FROM transcript_segments WHERE audio_id = :a ORDER BY position"
                ),
                {"a": audio_id},
            )
        ]


def _cites(detail: AudioDetail) -> list[int]:
    assert detail.analysis is not None
    insight = detail.analysis.insight
    assert insight is not None
    return [
        *(s.evidence.segment for s in insight.speakers if s.evidence),
        *(t.evidence.segment for t in insight.topics),
        *(m.segment for m in insight.places),
        *(m.segment for m in insight.times),
    ]


async def _analyzed_four(engine: AsyncEngine, ana: AuthUser, pepe: AuthUser) -> int:
    audio_id = await _four_letters(engine, ana, pepe)
    assert await PostgresAudioJobs(engine).save_analysis(audio_id, _JOIN_ANALYSIS)
    return audio_id


async def test_unir_renglones_con_la_seguridad_de_la_base(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _analyzed_four(engine, ana, pepe)
    before = _lines(sync_engine, audio_id)
    with as_user(ana):
        seen = await store.get(audio_id)
    assert seen is not None
    pair = (seen.segments[1], seen.segments[2])

    with as_user(pepe):
        # La ve por la carpeta compartida, pero ni saltándose el caso de uso une.
        by_pepe = await store.join_segments(audio_id, 1, pair, _join_audit(pepe))
    untouched = _lines(sync_engine, audio_id)
    with as_user(ana):
        joined = await store.join_segments(audio_id, 1, pair, _join_audit(ana))
        detail = await store.get(audio_id)

    assert by_pepe is False
    assert untouched == before
    assert joined is True
    # Cuatro renglones seguidos, sin huecos; el unido va de 2 a 6 con las
    # dudas del absorbido recorridas, y es el único que cambió.
    assert _lines(sync_engine, audio_id) == [
        (0, "A", 0.0, 2.0, "Bueno, ¿quién habla?", [], 0, False),
        (
            1,
            "B",
            2.0,
            6.0,
            "Soy yo, el de la tienda. Ah, ¿y qué pasó?",
            [{"start": 4 + _JOIN_OFFSET, "end": 7 + _JOIN_OFFSET, "probability": 0.4}],
            1,
            True,
        ),
        (2, "D", 6.0, 8.0, "Nada, ya quedó.", [], 0, False),
        (3, "C", 8.0, 9.0, "Va.", [], 0, False),
    ]
    assert detail is not None
    assert detail.analysis is not None
    # Los hallazgos y las citas siguen apuntando a su renglón.
    assert [(f.segment, f.start, f.end) for f in detail.analysis.findings] == [
        (1, 8, 10),
        (1, 4 + _JOIN_OFFSET, 7 + _JOIN_OFFSET),
        (2, 0, 4),
        (3, 0, 2),
    ]
    assert _cites(detail) == [1, 2, 1, 3]
    assert (detail.audio.speakers, detail.audio.analysis_requested) == (4, True)
    assert (detail.joined_segments, detail.edited_segments) == (1, 0)
    # Lo de antes de unir se conserva completo.
    last = detail.segments[1].joins[-1]
    assert (last.head.text, last.absorbed.text, last.absorbed.speaker) == (
        "Soy yo, el de la tienda.",
        "Ah, ¿y qué pasó?",
        "C",
    )
    with sync_engine.connect() as conn:
        payloads = conn.execute(
            text(
                "SELECT payload FROM audit_log WHERE entity_id = :id "
                "AND action = 'audio.segments_joined'"
            ),
            {"id": str(audio_id)},
        ).scalars()
        assert list(payloads) == [{"name": "audio-1.mp3", "position": 1}]


async def test_separar_regresa_los_renglones_como_estaban(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, jefa = people
    store = PostgresAudioStore(engine)
    audio_id = await _analyzed_four(engine, ana, pepe)
    before = _lines(sync_engine, audio_id)
    with as_user(ana):
        seen = await store.get(audio_id)
        assert seen is not None
        await store.join_segments(
            audio_id, 1, (seen.segments[1], seen.segments[2]), _join_audit(ana)
        )
        joined = await store.get(audio_id)
    assert joined is not None

    with as_user(pepe):
        by_pepe = await store.unjoin_segment(
            audio_id, 1, joined.segments[1], _join_audit(pepe, "audio.segments_unjoined")
        )
    with as_user(jefa):
        # Un superusuario separa en un audio ajeno.
        undone = await store.unjoin_segment(
            audio_id, 1, joined.segments[1], _join_audit(jefa, "audio.segments_unjoined")
        )
        detail = await store.get(audio_id)
        again = await store.unjoin_segment(
            audio_id, 1, joined.segments[1], _join_audit(jefa, "audio.segments_unjoined")
        )

    assert (by_pepe, undone, again) == (False, True, False)
    # Todo igual que antes de unir; los dos renglones quedan marcados como
    # cambiados (sus hallazgos esperan al análisis rehecho).
    assert [row[:7] for row in _lines(sync_engine, audio_id)] == [row[:7] for row in before]
    assert [row[7] for row in _lines(sync_engine, audio_id)] == [False, True, True, False, False]
    assert detail is not None
    assert detail.analysis is not None
    assert [f.segment for f in detail.analysis.findings] == [1, 1, 3, 4]
    assert _cites(detail) == [1, 3, 1, 4]
    assert (detail.audio.speakers, detail.joined_segments) == (4, 0)


async def test_unir_es_todo_o_nada_si_el_renglon_cambio(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _analyzed_four(engine, ana, pepe)
    with as_user(ana):
        seen = await store.get(audio_id)
        assert seen is not None
        # Alguien corrige el segundo renglón antes de que llegue la unión.
        await store.edit_segment(
            audio_id,
            2,
            _change("Ah, ¿y qué pasó ayer?", None, "Ah, ¿y qué pasó?", ana, "C"),
            _audit(ana, "audio.segment_edited"),
        )
    before = _lines(sync_engine, audio_id)

    with as_user(ana):
        stale = await store.join_segments(
            audio_id, 1, (seen.segments[1], seen.segments[2]), _join_audit(ana)
        )
        last = await store.join_segments(
            audio_id, 4, (seen.segments[4], seen.segments[4]), _join_audit(ana)
        )

    assert (stale, last) == (False, False)
    assert _lines(sync_engine, audio_id) == before
    with sync_engine.connect() as conn:
        logged = conn.execute(
            text(
                "SELECT count(*) FROM audit_log WHERE entity_id = :id "
                "AND action = 'audio.segments_joined'"
            ),
            {"id": str(audio_id)},
        ).scalar_one()
    assert logged == 0


async def test_unir_conserva_la_correccion_y_el_original_de_cada_parte(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser], sync_engine: Engine
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _four_letters(engine, ana, pepe)
    with as_user(ana):
        await store.edit_segment(
            audio_id,
            2,
            _change("Ah, ¿y qué pasó ayer?", None, "Ah, ¿y qué pasó?", ana, "C"),
            _audit(ana, "audio.segment_edited"),
        )
        seen = await store.get(audio_id)
        assert seen is not None
        await store.join_segments(
            audio_id, 1, (seen.segments[1], seen.segments[2]), _join_audit(ana)
        )
        joined = await store.get(audio_id)
        assert joined is not None
        row = joined.segments[1]
        # El unido sale corregido, con el original de la máquina de los dos.
        assert row.text == "Soy yo, el de la tienda. Ah, ¿y qué pasó ayer?"
        assert row.edit is not None
        assert (row.edit.original_text, row.edit.original_speaker, row.edit.editor_id) == (
            "Soy yo, el de la tienda. Ah, ¿y qué pasó?",
            "B",
            ana.user_id,
        )
        await store.unjoin_segment(audio_id, 1, row, _join_audit(ana, "audio.segments_unjoined"))
        back = await store.get(audio_id)

    assert back is not None
    # Al separar, el segundo regresa con su corrección y su original.
    assert back.segments[1].edit is None
    assert back.segments[2].text == "Ah, ¿y qué pasó ayer?"
    assert back.segments[2].edit is not None
    assert back.segments[2].edit.original_text == "Ah, ¿y qué pasó?"
    assert [row[0] for row in _lines(sync_engine, audio_id)] == [0, 1, 2, 3, 4]


async def test_la_base_no_deja_tocar_las_uniones_fuera_del_sistema(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    audio_id = await _four_letters(engine, ana, pepe)

    # Una consulta con un error (borra lo de antes de unir) la rechaza el disparador.
    with as_user(ana), pytest.raises(DBAPIError, match="no se pisa"):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE transcript_segments SET joined_parts = '[{}]'::jsonb "
                    "WHERE audio_id = :id AND position = 1"
                ),
                {"id": audio_id},
            )


async def test_no_se_unen_renglones_de_un_audio_ocupado(
    engine: AsyncEngine, people: tuple[AuthUser, AuthUser, AuthUser]
) -> None:
    ana, pepe, _ = people
    store = PostgresAudioStore(engine)
    audio_id = await _four_letters(engine, ana, pepe)

    with as_user(ana):
        seen = await store.get(audio_id)
        assert seen is not None
        await store.request_redo(audio_id, True, _audit(ana, "audio.retranscribe_requested"))
        joined = await store.join_segments(
            audio_id, 1, (seen.segments[1], seen.segments[2]), _join_audit(ana)
        )

    assert joined is False
