"""Corregir y restaurar un renglón por la API (F7, parte 2), con los audios en memoria.

``PATCH /api/v1/audios/{id}/segments/{position}`` y ``POST …/restore``, y lo
que trae el detalle (``edited``, ``editedBy``… por renglón; ``editedSegments``
y ``canEdit`` en el audio). Que la base no deje corregir a quien no debe lo
revisa ``tests/integration/test_audios_repository.py``.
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
from app.domain.transcription import Doubt, Segment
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
    Segment("A", 0, 1.5, "¿Ya llegó el pollo?", (Doubt(13, 18, 0.4),)),
    Segment("B", 1.6, 3, "Ya."),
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
            probe=FakeProbe(3),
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
                duration_seconds=3,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            AuditEntry(Actor("ana"), "audio.uploaded", {}),
        )
        self.store.audios[audio.id] = replace(audio, status=status, speakers=2)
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


@pytest.fixture
async def as_jefa(world: World) -> AsyncIterator[httpx2.AsyncClient]:
    async for http in _client(world, JEFA):
        yield http


async def test_corregir_y_ver_el_detalle(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()

    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/0",
        json={
            "text": "¿Ya llegó el pollito?",
            "speaker": "c",
            "baseText": "¿Ya llegó el pollo?",
            "baseSpeaker": "A",
        },
    )
    detail = (await as_ana.get(f"{BASE}/{audio_id}")).json()

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body == {
        "speaker": "C",
        "start": 0.0,
        "end": 1.5,
        "text": "¿Ya llegó el pollito?",
        "doubts": [],
        "edited": True,
        "editedBy": "Persona 2",
        "editedAt": body["editedAt"],
        "originalText": "¿Ya llegó el pollo?",
        "originalSpeaker": "A",
        "changedAt": body["changedAt"],
        "joined": 0,
        "position": 0,
        "analysisPending": True,
    }
    assert body["editedAt"].startswith("2026-12-09")
    assert body["changedAt"].startswith("2026-12-09")
    assert (detail["audio"]["editedSegments"], detail["audio"]["canEdit"]) == (1, True)
    assert detail["audio"]["analysisRequested"] is True
    first, second = detail["segments"]
    assert (first["edited"], first["originalText"], first["text"]) == (
        True,
        "¿Ya llegó el pollo?",
        "¿Ya llegó el pollito?",
    )
    assert (second["edited"], second["editedBy"], second["editedAt"]) == (False, None, None)
    assert (second["originalText"], second["originalSpeaker"]) == (None, None)
    assert second["changedAt"] is None


async def test_restaurar(world: World, as_jefa: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()
    await as_jefa.patch(
        f"{BASE}/{audio_id}/segments/1",
        json={"text": "Ya, ya.", "baseText": "Ya.", "baseSpeaker": "B"},
    )

    response = await as_jefa.post(f"{BASE}/{audio_id}/segments/1/restore")
    again = await as_jefa.post(f"{BASE}/{audio_id}/segments/1/restore")

    assert response.status_code == 200
    assert (response.json()["text"], response.json()["edited"]) == ("Ya.", False)
    assert response.json()["analysisPending"] is True
    # Restaurado: ya no está corregido, pero cambió después del análisis.
    assert response.json()["changedAt"] is not None
    assert again.status_code == 200
    assert again.json()["originalText"] is None


async def test_sin_cambios_responde_200(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()

    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/1",
        json={"text": " Ya. ", "baseText": "Ya.", "baseSpeaker": "B"},
    )

    assert response.status_code == 200
    assert (response.json()["edited"], response.json()["analysisPending"]) == (False, False)
    assert len(world.store.audits) == 1  # solo el de la subida


async def test_404(world: World, as_ana: httpx2.AsyncClient, as_luis: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()

    hidden = await as_luis.patch(
        f"{BASE}/{audio_id}/segments/0", json={"text": "x", "baseText": "Ya.", "baseSpeaker": "B"}
    )
    no_audio = await as_ana.patch(
        f"{BASE}/999/segments/0", json={"text": "x", "baseText": "x", "baseSpeaker": "A"}
    )
    no_segment = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/5", json={"text": "x", "baseText": "x", "baseSpeaker": "A"}
    )
    no_restore = await as_luis.post(f"{BASE}/{audio_id}/segments/0/restore")

    assert [r.status_code for r in (hidden, no_audio, no_segment, no_restore)] == [404] * 4
    assert hidden.json()["error"]["code"] == "audio_not_found"
    assert no_segment.json()["error"]["code"] == "segment_not_found"


async def test_403_a_quien_lo_ve_por_carpeta_compartida(
    world: World, as_pepe: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()

    detail = (await as_pepe.get(f"{BASE}/{audio_id}")).json()
    response = await as_pepe.patch(
        f"{BASE}/{audio_id}/segments/1", json={"text": "x", "baseText": "Ya.", "baseSpeaker": "B"}
    )
    restore = await as_pepe.post(f"{BASE}/{audio_id}/segments/1/restore")

    assert detail["audio"]["canEdit"] is False
    assert (response.status_code, restore.status_code) == (403, 403)
    assert response.json()["error"]["code"] == "audio_forbidden"


async def test_409_audio_ocupado(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio(AudioStatus.ANALYZING)

    detail = (await as_ana.get(f"{BASE}/{audio_id}")).json()
    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/1", json={"text": "x", "baseText": "Ya.", "baseSpeaker": "B"}
    )

    assert detail["audio"]["canEdit"] is False
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "audio_busy"


async def test_409_alguien_mas_lo_cambio(
    world: World, as_ana: httpx2.AsyncClient, as_jefa: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()
    await as_jefa.patch(
        f"{BASE}/{audio_id}/segments/1",
        json={"text": "Ya, jefa.", "baseText": "Ya.", "baseSpeaker": "B"},
    )

    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/1",
        json={"text": "Ya, Ana.", "baseText": "Ya.", "baseSpeaker": "B"},
    )

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "segment_changed"
    assert error["details"] == {"current_text": "Ya, jefa.", "current_speaker": "B"}


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"text": "   ", "baseText": "Ya.", "baseSpeaker": "B"}, "invalid_segment_text"),
        ({"text": "Ya\u0000", "baseText": "Ya.", "baseSpeaker": "B"}, "invalid_segment_text"),
        ({"text": "x" * 2001, "baseText": "Ya.", "baseSpeaker": "B"}, "invalid_segment_text"),
        ({"speaker": "D", "baseText": "Ya.", "baseSpeaker": "B"}, "invalid_speaker"),
        ({"baseText": "Ya.", "baseSpeaker": "B"}, "empty_segment_edit"),
        ({"text": "Ya"}, "invalid_request"),
        ({"text": "Ya", "baseText": "Ya."}, "invalid_request"),
        ({"text": "x" * 601_001, "baseText": "Ya.", "baseSpeaker": "B"}, "invalid_request"),
        ({"text": "x", "baseText": "x" * 300_001, "baseSpeaker": "B"}, "invalid_request"),
    ],
)
async def test_422(
    world: World, as_ana: httpx2.AsyncClient, body: dict[str, str], code: str
) -> None:
    audio_id = await world.audio()

    response = await as_ana.patch(f"{BASE}/{audio_id}/segments/1", json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


async def test_un_renglon_de_la_maquina_muy_largo_se_corrige(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()
    # Un monólogo entero en un renglón (ElevenLabs no los corta): más de 20,000 letras.
    machine = ("Ya llegó el pollo. " * 1500).strip()
    world.store.segments[audio_id] = (Segment("A", 0, 900, machine), SEGMENTS[1])

    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/0",
        json={
            "text": machine.replace("pollo", "pollito", 1),
            "baseText": machine,
            "baseSpeaker": "A",
        },
    )

    assert response.status_code == 200
    assert response.json()["text"].startswith("Ya llegó el pollito.")


async def test_un_surrogado_suelto_es_422_y_no_500(
    world: World, as_ana: httpx2.AsyncClient
) -> None:
    audio_id = await world.audio()
    # Escrito a mano: JSON acepta "\ud800" aunque no sea un carácter que se pueda guardar.
    # Hoy lo rechaza el lector del cuerpo (invalid_request); si eso cambiara, lo
    # rechaza el dominio (invalid_segment_text). Nunca debe llegar a la base (500).
    body = '{"text": "Ya\\ud800llegó", "baseText": "Ya.", "baseSpeaker": "B"}'

    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/1",
        content=body.encode(),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] in {"invalid_request", "invalid_segment_text"}


async def test_posicion_negativa_es_422(world: World, as_ana: httpx2.AsyncClient) -> None:
    audio_id = await world.audio()

    response = await as_ana.patch(
        f"{BASE}/{audio_id}/segments/-1", json={"text": "x", "baseText": "Ya.", "baseSpeaker": "B"}
    )

    assert response.status_code == 422
