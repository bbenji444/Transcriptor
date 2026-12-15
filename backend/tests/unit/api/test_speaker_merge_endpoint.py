"""«Unir letras» y «Separar» por la API (F7, parte 2; ADR-0008), con los audios en memoria.

``POST /api/v1/audios/{id}/speakers/merge`` y ``…/split``: lo que responden
(``lines``, ``positions`` y el ``detail`` del audio, como ``GET``) y sus
errores. Que la base no deje unir a quien no debe lo revisa
``tests/integration/test_audios_repository.py``. Datos sintéticos.
"""

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import timedelta

import httpx2
import pytest

from app.api.auth import get_current_user
from app.api.v1.audios import get_audios, get_corrections
from app.application.audit import Actor, AuditEntry
from app.application.use_cases.audios import AudioSettings, ManageAudios
from app.application.use_cases.corrections import CorrectTranscript
from app.application.use_cases.credits import ManageCredits
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioLimits, AudioStatus, NewAudio
from app.domain.transcription import Segment
from app.main import create_app
from tests.unit.fake_audios import WHEN, FakeAudios, FakeProbe, FakeVault
from tests.unit.fake_changes import FakeChanges
from tests.unit.fake_credits import FakeCredits

pytestmark = pytest.mark.anyio

BASE = "/api/v1/audios"
ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
LUIS = AuthUser(4, "luis", "Luis", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
SEGMENTS = (
    Segment("A", 0, 2, "Bueno, ¿quién habla?"),
    Segment("B", 2, 4, "Soy yo."),
    Segment("C", 4, 6, "Ah, ¿y qué pasó?"),
    Segment("D", 6, 8, "Nada."),
    Segment("C", 8, 9, "Va."),
)


class World:
    def __init__(self) -> None:
        # La carpeta 7 es de Ana y la ve Pepe.
        self.store = FakeAudios(
            superusers=[JEFA.user_id], shared={7: {PEPE.user_id}}, cases={7: ANA.user_id}
        )
        changes = FakeChanges()
        self.manage = ManageAudios(
            store=self.store,
            vault=FakeVault(),
            probe=FakeProbe(9),
            credit_gate=ManageCredits(FakeCredits([ANA, PEPE, JEFA], {ANA.user_id: 10})),
            changes=changes,
            settings=AudioSettings(
                AudioLimits.of(max_mb=1, max_minutes=5), retention_days=90, engine="fixture"
            ),
            clock=lambda: WHEN,
        )
        self.correct = CorrectTranscript(self.store, changes)

    async def audio(self, status: AudioStatus = AudioStatus.DONE) -> int:
        self.store.viewer = ANA.user_id
        audio = await self.store.add(
            NewAudio(
                user_id=ANA.user_id,
                case_id=7,
                name="sintetico.wav",
                mime_type="audio/wav",
                size_bytes=10,
                duration_seconds=9,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            AuditEntry(Actor("ana"), "audio.uploaded", {}),
        )
        self.store.audios[audio.id] = replace(audio, status=status, speakers=4)
        self.store.segments[audio.id] = SEGMENTS
        return audio.id


@pytest.fixture
def world() -> World:
    return World()


async def _client(world: World, user: AuthUser) -> AsyncIterator[httpx2.AsyncClient]:
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_audios] = lambda: world.manage
    application.dependency_overrides[get_corrections] = lambda: world.correct

    def current() -> AuthUser:
        world.store.viewer = user.user_id
        return user

    application.dependency_overrides[get_current_user] = current
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as http:
        yield http


@pytest.fixture
async def as_ana(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, ANA):
        yield http


@pytest.fixture
async def as_pepe(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, PEPE):
        yield http


@pytest.fixture
async def as_luis(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, LUIS):
        yield http


async def test_unir_responde_el_detalle_como_quedo(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()

    response = await as_ana.post(
        f"{BASE}/{audio_id}/speakers/merge", json={"from": "c", "into": "A"}
    )
    detail = (await as_ana.get(f"{BASE}/{audio_id}")).json()

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert (body["lines"], body["positions"]) == (2, [2, 4])
    # El detalle es el mismo que da GET: la pantalla lo pone tal cual.
    assert body["detail"] == detail
    segments = body["detail"]["segments"]
    assert [s["speaker"] for s in segments] == ["A", "B", "A", "D", "A"]
    assert [s["originalSpeaker"] for s in segments] == [None, None, "C", None, "C"]
    assert segments[2]["edited"] is True
    assert segments[2]["text"] == "Ah, ¿y qué pasó?"
    audio = body["detail"]["audio"]
    assert (audio["editedSegments"], audio["analysisRequested"], audio["speakers"]) == (2, True, 3)


async def test_separar_deshace(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()
    await as_ana.post(f"{BASE}/{audio_id}/speakers/merge", json={"from": "C", "into": "A"})

    response = await as_ana.post(f"{BASE}/{audio_id}/speakers/split", json={"letter": "C"})
    again = await as_ana.post(f"{BASE}/{audio_id}/speakers/split", json={"letter": "C"})

    assert response.status_code == 200
    body = response.json()
    assert (body["lines"], body["positions"]) == (2, [2, 4])
    assert [s["speaker"] for s in body["detail"]["segments"]] == ["A", "B", "C", "D", "C"]
    assert body["detail"]["audio"]["editedSegments"] == 0
    # Otra vez: nada que regresar, no cambia nada.
    assert (again.status_code, again.json()["lines"]) == (200, 0)


async def test_404_y_403(
    world: World,
    as_ana: httpx2.AsyncClient,
    as_pepe: httpx2.AsyncClient,
    as_luis: httpx2.AsyncClient,
) -> None:
    audio_id = await world.audio()
    merge = {"from": "C", "into": "A"}

    hidden = await as_luis.post(f"{BASE}/{audio_id}/speakers/merge", json=merge)
    missing = await as_ana.post(f"{BASE}/999/speakers/merge", json=merge)
    shared = await as_pepe.post(f"{BASE}/{audio_id}/speakers/merge", json=merge)
    shared_split = await as_pepe.post(f"{BASE}/{audio_id}/speakers/split", json={"letter": "C"})

    assert [r.status_code for r in (hidden, missing)] == [404, 404]
    assert hidden.json()["error"]["code"] == "audio_not_found"
    assert (shared.status_code, shared_split.status_code) == (403, 403)
    assert shared.json()["error"]["code"] == "audio_forbidden"


async def test_409_audio_ocupado(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio(AudioStatus.ANALYZING)

    response = await as_ana.post(
        f"{BASE}/{audio_id}/speakers/merge", json={"from": "C", "into": "A"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "audio_busy"


async def test_409_alguien_movio_renglones_a_la_vez(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()

    def someone_else() -> None:
        segments = list(world.store.segments[audio_id])
        segments[4] = replace(segments[4], speaker="B")
        world.store.segments[audio_id] = tuple(segments)

    world.store.before_write = someone_else

    response = await as_ana.post(
        f"{BASE}/{audio_id}/speakers/merge", json={"from": "C", "into": "A"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "speakers_changed"


@pytest.mark.parametrize(
    ("path", "body", "code"),
    [
        ("merge", {"from": "A", "into": "a"}, "same_speaker"),
        ("merge", {"from": "E", "into": "A"}, "invalid_speaker"),
        ("merge", {"from": "C", "into": "Z"}, "invalid_speaker"),
        ("merge", {"from": "C"}, "invalid_request"),
        ("merge", {"from": "C" * 9, "into": "A"}, "invalid_request"),
        ("split", {"letter": "E"}, "invalid_speaker"),
        ("split", {}, "invalid_request"),
    ],
)
async def test_422(
    world: World, as_ana: httpx2.AsyncClient, path: str, body: dict[str, str], code: str
) -> None:
    audio_id = await world.audio()

    response = await as_ana.post(f"{BASE}/{audio_id}/speakers/{path}", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert world.store.segments[audio_id] == SEGMENTS
