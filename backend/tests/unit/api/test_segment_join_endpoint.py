"""«Unir con el siguiente» y «Separar» por la API (F8; ADR-0009), con los audios en memoria.

``POST /api/v1/audios/{id}/segments/{position}/join`` y ``…/unjoin``: lo que
responden (``position`` y el ``detail`` del audio, como ``GET``) y sus
errores. Que la base lo haga todo o nada lo revisa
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
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
SEGMENTS = (
    Segment("A", 0, 2, "Bueno."),
    Segment("B", 2, 4, "Te veo en"),
    Segment("C", 4, 6, "la bodega."),
)
JOIN_BODY = {"baseText": "Te veo en", "nextBaseText": "la bodega."}
JOINED = "Te veo en la bodega."
OK, FORBIDDEN, CONFLICT, UNPROCESSABLE = 200, 403, 409, 422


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
            probe=FakeProbe(6),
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
                duration_seconds=6,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            AuditEntry(Actor("ana"), "audio.uploaded", {}),
        )
        self.store.audios[audio.id] = replace(audio, status=status, speakers=3)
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


async def test_unir_responde_el_detalle_como_quedo(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()

    response = await as_ana.post(f"{BASE}/{audio_id}/segments/1/join", json=JOIN_BODY)

    assert response.status_code == OK
    body = response.json()
    assert body["position"] == 1
    segments = body["detail"]["segments"]
    assert [(s["speaker"], s["text"], s["joined"]) for s in segments] == [
        ("A", "Bueno.", 0),
        ("B", JOINED, 1),
    ]
    assert (segments[1]["start"], segments[1]["end"]) == (2, 6)
    audio = body["detail"]["audio"]
    assert (audio["speakers"], audio["joinedSegments"], audio["analysisRequested"]) == (2, 1, True)
    # Lo de antes de unir no sale en la respuesta: solo cuántas uniones lleva.
    assert "joins" not in segments[1]


async def test_separar_regresa_los_renglones(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()
    await as_ana.post(f"{BASE}/{audio_id}/segments/1/join", json=JOIN_BODY)

    response = await as_ana.post(f"{BASE}/{audio_id}/segments/1/unjoin", json={"baseText": JOINED})

    assert response.status_code == OK
    segments = response.json()["detail"]["segments"]
    assert [(s["speaker"], s["text"], s["joined"]) for s in segments] == [
        ("A", "Bueno.", 0),
        ("B", "Te veo en", 0),
        ("C", "la bodega.", 0),
    ]
    assert response.json()["detail"]["audio"]["joinedSegments"] == 0


async def test_el_detalle_del_audio_trae_las_uniones(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()
    await as_ana.post(f"{BASE}/{audio_id}/segments/1/join", json=JOIN_BODY)

    detail = (await as_ana.get(f"{BASE}/{audio_id}")).json()

    assert detail["audio"]["joinedSegments"] == 1
    assert [s["joined"] for s in detail["segments"]] == [0, 1]


async def test_los_errores_de_unir_y_separar(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()

    last = await as_ana.post(
        f"{BASE}/{audio_id}/segments/2/join",
        json={"baseText": "la bodega.", "nextBaseText": ""},
    )
    stale = await as_ana.post(
        f"{BASE}/{audio_id}/segments/1/join",
        json={"baseText": "Te veo en", "nextBaseText": "otra cosa"},
    )
    not_joined = await as_ana.post(
        f"{BASE}/{audio_id}/segments/1/unjoin", json={"baseText": "Te veo en"}
    )
    no_body = await as_ana.post(f"{BASE}/{audio_id}/segments/1/join", json={})

    assert (last.status_code, last.json()["error"]["code"]) == (UNPROCESSABLE, "no_next_segment")
    assert (stale.status_code, stale.json()["error"]["code"]) == (CONFLICT, "segments_changed")
    assert (not_joined.status_code, not_joined.json()["error"]["code"]) == (
        UNPROCESSABLE,
        "segment_not_joined",
    )
    assert no_body.status_code == UNPROCESSABLE


async def test_quien_solo_lo_ve_no_une(world: World, as_pepe: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()

    response = await as_pepe.post(f"{BASE}/{audio_id}/segments/1/join", json=JOIN_BODY)

    assert response.status_code == FORBIDDEN
    assert world.store.segments[audio_id] == SEGMENTS


async def test_un_audio_ocupado_no_se_une(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio(AudioStatus.ANALYZING)

    response = await as_ana.post(f"{BASE}/{audio_id}/segments/1/join", json=JOIN_BODY)

    assert (response.status_code, response.json()["error"]["code"]) == (CONFLICT, "audio_busy")
