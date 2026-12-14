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
- las palabras dudosas de cada renglón se guardan y se leen (F7, migración 0004).
"""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.adapters.persistence.access_scope import as_user, create_api_engine
from app.adapters.persistence.audios_repository import PostgresAudioJobs, PostgresAudioStore
from app.adapters.persistence.cases_repository import PostgresCases
from app.application.audit import Actor, AuditEntry
from app.application.ports.audios import AudioFilter
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioJob, AudioStatus, NewAudio
from app.domain.cases import CaseDraft, CaseStatus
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
