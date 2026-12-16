"""Nombre de los participantes (16/12/2026): reglas, permisos, estados y bitácora.

Datos sintéticos: una llamada con dos letras.
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.application.audit import Actor, AuditEntry
from app.application.use_cases.corrections import ACTION_SPEAKER_NAMED, CorrectTranscript
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioForbiddenError, AudioNotFoundError, AudioStatus, NewAudio
from app.domain.corrections import (
    MAX_SPEAKER_NAME_CHARS,
    AudioBusyError,
    InvalidSpeakerError,
    InvalidSpeakerNameError,
    check_named_letter,
    clean_speaker_name,
)
from app.domain.transcription import Segment
from tests.unit.fake_audios import WHEN, FakeAudios
from tests.unit.fake_changes import FakeChanges

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
LUIS = AuthUser(4, "luis", "Luis", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
IP = "198.51.100.7"
NAME = "Juan Pérez"
SEGMENTS = (
    Segment("A", 0, 2, "Bueno."),
    Segment("B", 2, 4, "Sí, aquí."),
)


class World:
    def __init__(self, status: AudioStatus = AudioStatus.DONE) -> None:
        # La carpeta 7 es de Ana y la ve Pepe; Luis no ve nada.
        self.store = FakeAudios(superusers=[JEFA.user_id], shared={7: {PEPE.user_id}}, cases={7: 2})
        self.changes = FakeChanges()
        self.correct = CorrectTranscript(self.store, self.changes)
        self.status = status

    async def audio(self) -> int:
        self.store.viewer = ANA.user_id
        audio = await self.store.add(
            NewAudio(
                user_id=ANA.user_id,
                case_id=7,
                name="sintetico.wav",
                mime_type="audio/wav",
                size_bytes=10,
                duration_seconds=4,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            AuditEntry(Actor("prueba"), "audio.uploaded", {}),
        )
        self.store.audits.clear()
        self.store.audios[audio.id] = replace(audio, status=self.status, speakers=2)
        self.store.segments[audio.id] = SEGMENTS
        return audio.id

    def as_(self, user: AuthUser) -> CorrectTranscript:
        self.store.viewer = user.user_id
        return self.correct


# --- Reglas del dominio ---


def test_el_nombre_se_limpia_de_espacios() -> None:
    assert clean_speaker_name("  Juan \n  Pérez\t") == NAME


def test_un_nombre_vacio_quita_el_nombre() -> None:
    assert clean_speaker_name("   ") == ""


def test_un_nombre_muy_largo_no_se_acepta() -> None:
    assert clean_speaker_name("x" * MAX_SPEAKER_NAME_CHARS) == "x" * MAX_SPEAKER_NAME_CHARS
    with pytest.raises(InvalidSpeakerNameError) as caught:
        clean_speaker_name("x" * (MAX_SPEAKER_NAME_CHARS + 1))
    assert caught.value.details["max_chars"] == MAX_SPEAKER_NAME_CHARS


def test_un_nombre_con_invisibles_no_se_acepta() -> None:
    with pytest.raises(InvalidSpeakerNameError):
        clean_speaker_name("Juan\u202ePérez")


def test_solo_se_nombra_una_letra_que_habla() -> None:
    assert check_named_letter(" b ", SEGMENTS) == "B"
    with pytest.raises(InvalidSpeakerError) as caught:
        check_named_letter("C", SEGMENTS)
    assert caught.value.details["allowed"] == ["A", "B"]


# --- El caso de uso ---


async def test_la_duena_nombra_a_un_participante_sin_rehacer_el_analisis() -> None:
    world = World()
    audio_id = await world.audio()
    audio = await world.as_(ANA).name_speaker(ANA, audio_id, "a", "  Juan Pérez ", IP)
    assert audio.speaker_names == {"A": NAME}
    assert not audio.analysis_requested
    [(logged_id, audit)] = world.store.audits
    assert logged_id == audio_id
    assert audit.action == ACTION_SPEAKER_NAMED
    # El nombre de la persona no va en la bitácora.
    assert audit.payload == {"name": "sintetico.wav", "letter": "A", "cleared": False}
    assert NAME not in str(audit.payload)
    assert len(world.changes.published) == 1


async def test_con_el_nombre_vacio_se_le_quita() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).name_speaker(ANA, audio_id, "A", NAME, IP)
    audio = await world.as_(ANA).name_speaker(ANA, audio_id, "A", "", IP)
    assert audio.speaker_names == {}
    assert world.store.audits[-1][1].payload["cleared"] is True


async def test_el_mismo_nombre_no_escribe_ni_anota() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).name_speaker(ANA, audio_id, "A", NAME, IP)
    world.store.audits.clear()
    audio = await world.as_(ANA).name_speaker(ANA, audio_id, "A", f" {NAME} ", IP)
    assert audio.speaker_names == {"A": NAME}
    assert world.store.audits == []


async def test_un_superusuario_nombra_en_un_audio_ajeno() -> None:
    world = World()
    audio_id = await world.audio()
    audio = await world.as_(JEFA).name_speaker(JEFA, audio_id, "B", "El Chuy", IP)
    assert audio.speaker_names == {"B": "El Chuy"}


async def test_quien_lo_ve_por_carpeta_compartida_no_nombra() -> None:
    world = World()
    audio_id = await world.audio()
    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).name_speaker(PEPE, audio_id, "A", NAME, IP)
    assert world.store.audits == []


async def test_quien_no_lo_ve_recibe_404() -> None:
    world = World()
    audio_id = await world.audio()
    with pytest.raises(AudioNotFoundError):
        await world.as_(LUIS).name_speaker(LUIS, audio_id, "A", NAME, IP)


async def test_un_audio_que_se_procesa_no_se_nombra() -> None:
    world = World(AudioStatus.ANALYZING)
    audio_id = await world.audio()
    with pytest.raises(AudioBusyError):
        await world.as_(ANA).name_speaker(ANA, audio_id, "A", NAME, IP)


async def test_una_letra_que_no_habla_no_se_nombra() -> None:
    world = World()
    audio_id = await world.audio()
    with pytest.raises(InvalidSpeakerError):
        await world.as_(ANA).name_speaker(ANA, audio_id, "Z", NAME, IP)
    assert world.store.audits == []
