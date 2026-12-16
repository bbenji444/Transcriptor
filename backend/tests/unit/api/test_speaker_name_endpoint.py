"""El nombre de los participantes por la API (16/12/2026), con los audios en memoria.

``PUT /api/v1/audios/{id}/speakers/{letter}/name``: lo que responde
(``speakerNames``), que ``GET`` los trae y sus errores. Que la base no deje
nombrar a quien no debe lo revisa ``tests/integration/test_audios_repository.py``.
Datos sintéticos.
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


async def test_nombrar_responde_los_nombres_y_el_detalle_los_trae(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()
    response = await as_ana.put(
        f"{BASE}/{audio_id}/speakers/b/name", json={"name": "  Juan  Pérez "}
    )
    assert response.status_code == 200
    assert response.json() == {"speakerNames": {"B": "Juan Pérez"}}
    detail = (await as_ana.get(f"{BASE}/{audio_id}")).json()
    assert detail["audio"]["speakerNames"] == {"B": "Juan Pérez"}


async def test_con_el_nombre_vacio_se_quita(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()
    await as_ana.put(f"{BASE}/{audio_id}/speakers/A/name", json={"name": "Juan"})
    response = await as_ana.put(f"{BASE}/{audio_id}/speakers/A/name", json={"name": ""})
    assert response.json() == {"speakerNames": {}}


async def test_errores_de_nombrar(
    world: World,
    as_ana: httpx2.AsyncClient,
    as_pepe: httpx2.AsyncClient,
    as_luis: httpx2.AsyncClient,
) -> None:
    audio_id = await world.audio()
    name = {"name": "Juan"}
    assert (await as_luis.put(f"{BASE}/{audio_id}/speakers/A/name", json=name)).status_code == 404
    assert (await as_pepe.put(f"{BASE}/{audio_id}/speakers/A/name", json=name)).status_code == 403
    letter = await as_ana.put(f"{BASE}/{audio_id}/speakers/Z/name", json=name)
    assert letter.status_code == 422
    assert letter.json()["error"]["code"] == "invalid_speaker"
    long = await as_ana.put(f"{BASE}/{audio_id}/speakers/A/name", json={"name": "x" * 61})
    assert long.status_code == 422
    assert long.json()["error"]["code"] == "invalid_speaker_name"
    busy_id = await world.audio(AudioStatus.ANALYZING)
    busy = await as_ana.put(f"{BASE}/{busy_id}/speakers/A/name", json=name)
    assert busy.status_code == 409
    assert busy.json()["error"]["code"] == "audio_busy"
