"""Corregir y restaurar un renglón a mano (F7, parte 2): permisos, estados, choque y bitácora."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.application.audit import Actor, AuditEntry
from app.application.use_cases.corrections import (
    ACTION_SEGMENT_EDITED,
    ACTION_SEGMENT_RESTORED,
    CorrectTranscript,
    SegmentEdit,
)
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioForbiddenError, AudioNotFoundError, AudioStatus, NewAudio
from app.domain.corrections import (
    AudioBusyError,
    EmptySegmentEditError,
    InvalidSegmentTextError,
    InvalidSpeakerError,
    SegmentChangedError,
    SegmentNotFoundError,
)
from app.domain.transcription import Doubt, Segment
from tests.unit.fake_audios import WHEN, FakeAudios
from tests.unit.fake_changes import FakeChanges

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
LUIS = AuthUser(4, "luis", "Luis", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
IP = "198.51.100.7"
SECRET = "¿Ya llegó el pollo?"
SEGMENTS = (
    Segment("A", 0, 1.5, SECRET, (Doubt(14, 18, 0.3),)),
    Segment("B", 1.6, 3, "Ya."),
)


class World:
    def __init__(self, status: AudioStatus = AudioStatus.DONE) -> None:
        # La carpeta 7 es de Ana y la ve Pepe; Luis no ve nada.
        self.store = FakeAudios(superusers=[JEFA.user_id], shared={7: {PEPE.user_id}}, cases={7: 2})
        self.changes = FakeChanges()
        self.correct = CorrectTranscript(self.store, self.changes)
        self.audio_id = 0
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
                duration_seconds=3,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            _no_audit(),
        )
        self.store.audits.clear()
        self.store.audios[audio.id] = replace(audio, status=self.status, speakers=2)
        self.store.segments[audio.id] = SEGMENTS
        self.audio_id = audio.id
        return audio.id

    def as_(self, user: AuthUser) -> CorrectTranscript:
        self.store.viewer = user.user_id
        return self.correct


def _no_audit() -> AuditEntry:
    return AuditEntry(Actor("prueba"), "audio.uploaded", {})


def _text(text: str, base: str = SECRET, speaker: str = "A") -> SegmentEdit:
    return SegmentEdit(text=text, speaker=None, base_text=base, base_speaker=speaker)


async def test_la_duena_corrige_el_texto() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).edit(ANA, audio_id, 0, _text("¿Ya llegó el pollito?\n"), IP)

    segment = result.segment
    assert (result.position, result.analysis_pending) == (0, True)
    assert (segment.text, segment.speaker) == ("¿Ya llegó el pollito?", "A")
    assert segment.edit is not None
    assert (segment.edit.editor_id, segment.edit.original_text) == (ANA.user_id, SECRET)
    assert segment.edit.original_speaker == "A"
    # Las dudas eran del texto de la máquina.
    assert segment.doubts == ()
    # Se pide volver a analizar (sin cobro: el mecanismo de la F4).
    assert world.store.audios[audio_id].analysis_requested is True
    assert [c.entity_id for c in world.changes.published] == [audio_id]


async def test_la_bitacora_no_lleva_el_texto(caplog: pytest.LogCaptureFixture) -> None:
    world = World()
    audio_id = await world.audio()
    caplog.set_level("INFO")

    await world.as_(ANA).edit(ANA, audio_id, 0, _text("Texto nuevo secreto"), IP)

    ((logged_id, audit),) = world.store.audits
    assert logged_id == audio_id
    assert (audit.action, audit.actor.user_id, audit.actor.ip) == (ACTION_SEGMENT_EDITED, "ana", IP)
    assert audit.payload == {"name": "sintetico.wav", "position": 0, "fields": ["text"]}
    assert "secreto" not in str(audit.payload)
    assert "secreto" not in caplog.text
    assert SECRET not in caplog.text
    assert "sintetico" not in caplog.text


async def test_el_superusuario_corrige_un_audio_ajeno() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(JEFA).edit(
        JEFA,
        audio_id,
        1,
        SegmentEdit(text=None, speaker="c", base_text="Ya.", base_speaker="B"),
        IP,
    )

    assert (result.segment.text, result.segment.speaker) == ("Ya.", "C")
    assert result.segment.edit is not None
    assert result.segment.edit.editor_id == JEFA.user_id
    # «B» pasó a «C»: siguen siendo dos voces.
    assert world.store.audios[audio_id].speakers == 2
    assert world.store.audits[0][1].payload["fields"] == ["speaker"]


async def test_texto_y_hablante_a_la_vez() -> None:
    world = World()
    audio_id = await world.audio()

    await world.as_(ANA).edit(ANA, audio_id, 0, SegmentEdit("Otro", "B", SECRET, "A"), IP)

    assert world.store.audits[0][1].payload["fields"] == ["text", "speaker"]


async def test_quien_lo_ve_por_carpeta_compartida_no_corrige() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).edit(PEPE, audio_id, 0, _text("Otro"), IP)
    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).restore(PEPE, audio_id, 0, IP)

    assert world.store.segments[audio_id] == SEGMENTS
    assert world.store.audits == []


async def test_otra_persona_ni_lo_ve() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(AudioNotFoundError):
        await world.as_(LUIS).edit(LUIS, audio_id, 0, _text("Otro"), IP)
    with pytest.raises(AudioNotFoundError):
        await world.as_(LUIS).restore(LUIS, audio_id, 0, IP)


@pytest.mark.parametrize(
    "status",
    [
        AudioStatus.QUEUED,
        AudioStatus.TRANSCRIBING,
        AudioStatus.DIARIZING,
        AudioStatus.ANALYZING,
        AudioStatus.FAILED,
    ],
)
async def test_un_audio_ocupado_no_se_corrige(status: AudioStatus) -> None:
    world = World(status)
    audio_id = await world.audio()

    with pytest.raises(AudioBusyError):
        await world.as_(ANA).edit(ANA, audio_id, 0, _text("Otro"), IP)
    with pytest.raises(AudioBusyError):
        await world.as_(ANA).restore(ANA, audio_id, 0, IP)


async def test_con_volver_a_transcribir_pendiente_no_se_corrige() -> None:
    world = World()
    audio_id = await world.audio()
    world.store.audios[audio_id] = replace(world.store.audios[audio_id], redo_pending=True)

    with pytest.raises(AudioBusyError) as error:
        await world.as_(ANA).edit(ANA, audio_id, 0, _text("Otro"), IP)

    assert error.value.code == "audio_busy"


async def test_varias_correcciones_seguidas_no_se_bloquean() -> None:
    world = World()
    audio_id = await world.audio()

    await world.as_(ANA).edit(ANA, audio_id, 0, _text("Uno"), IP)
    # El análisis quedó pendiente por la corrección anterior: se puede seguir.
    await world.as_(ANA).edit(ANA, audio_id, 1, _text("Dos", base="Ya.", speaker="B"), IP)

    assert [s.text for s in world.store.segments[audio_id]] == ["Uno", "Dos"]


async def test_choque_con_otra_persona() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(JEFA).edit(JEFA, audio_id, 0, _text("Lo de la jefa"), IP)

    with pytest.raises(SegmentChangedError) as error:
        await world.as_(ANA).edit(ANA, audio_id, 0, _text("Lo de Ana"), IP)

    assert error.value.code == "segment_changed"
    assert error.value.details == {"current_text": "Lo de la jefa", "current_speaker": "A"}
    # «Usar el mío de todos modos»: manda otra vez con el texto de ahora.
    again = await world.as_(ANA).edit(ANA, audio_id, 0, _text("Lo de Ana", "Lo de la jefa"), IP)
    assert again.segment.text == "Lo de Ana"


async def test_choque_entre_la_lectura_y_la_escritura() -> None:
    world = World()
    audio_id = await world.audio()

    def someone_else() -> None:
        segments = list(world.store.segments[audio_id])
        segments[0] = replace(segments[0], text="Se adelantó")
        world.store.segments[audio_id] = tuple(segments)

    world.store.before_write = someone_else

    with pytest.raises(SegmentChangedError) as error:
        await world.as_(ANA).edit(ANA, audio_id, 0, _text("Lo de Ana"), IP)

    assert error.value.details["current_text"] == "Se adelantó"
    assert world.store.audits == []


async def test_un_cambio_de_hablante_no_pisa_otro() -> None:
    world = World()
    audio_id = await world.audio()
    # La jefa cambia el hablante del renglón 0 de «A» a «C» sin tocar el texto.
    await world.as_(JEFA).edit(JEFA, audio_id, 0, SegmentEdit(None, "C", SECRET, "A"), IP)

    # Ana tenía el editor abierto desde antes (texto igual, hablante «A») y elige «B».
    with pytest.raises(SegmentChangedError) as error:
        await world.as_(ANA).edit(ANA, audio_id, 0, SegmentEdit(None, "B", SECRET, "A"), IP)

    assert error.value.details == {"current_text": SECRET, "current_speaker": "C"}
    assert world.store.segments[audio_id][0].speaker == "C"


async def test_corregir_el_texto_no_revierte_un_hablante_que_entro_en_medio() -> None:
    world = World()
    audio_id = await world.audio()

    def someone_else() -> None:
        segments = list(world.store.segments[audio_id])
        segments[0] = replace(segments[0], speaker="C")
        world.store.segments[audio_id] = tuple(segments)

    world.store.before_write = someone_else

    with pytest.raises(SegmentChangedError) as error:
        await world.as_(ANA).edit(ANA, audio_id, 0, _text("Lo de Ana"), IP)

    # No se escribió el texto de Ana sobre el hablante de la otra persona.
    assert error.value.details == {"current_text": SECRET, "current_speaker": "C"}
    assert world.store.segments[audio_id][0].text == SECRET
    assert world.store.audits == []


async def test_el_audio_se_ocupa_entre_la_lectura_y_la_escritura() -> None:
    world = World()
    audio_id = await world.audio()

    def redo() -> None:
        world.store.audios[audio_id] = replace(world.store.audios[audio_id], redo_pending=True)

    world.store.before_write = redo

    with pytest.raises(AudioBusyError):
        await world.as_(ANA).edit(ANA, audio_id, 0, _text("Lo de Ana"), IP)


async def test_la_primera_correccion_conserva_el_original_y_la_segunda_no_lo_pisa() -> None:
    world = World()
    audio_id = await world.audio()

    await world.as_(ANA).edit(ANA, audio_id, 0, SegmentEdit("Uno", "B", SECRET, "A"), IP)
    second = await world.as_(JEFA).edit(JEFA, audio_id, 0, SegmentEdit("Dos", "A", "Uno", "B"), IP)

    assert second.segment.edit is not None
    assert (second.segment.edit.original_text, second.segment.edit.original_speaker) == (
        SECRET,
        "A",
    )
    assert second.segment.edit.editor_id == JEFA.user_id


async def test_sin_cambios_no_escribe_ni_anota() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).edit(
        ANA, audio_id, 0, SegmentEdit(f"  {SECRET} ", "a", SECRET, "A"), IP
    )

    assert result.segment == SEGMENTS[0]
    assert result.analysis_pending is False
    assert world.store.audits == []
    assert world.changes.published == []
    assert world.store.audios[audio_id].analysis_requested is False


async def test_validaciones() -> None:
    world = World()
    audio_id = await world.audio()
    correct = world.as_(ANA)

    with pytest.raises(EmptySegmentEditError):
        await correct.edit(ANA, audio_id, 0, SegmentEdit(None, None, SECRET, "A"), IP)
    with pytest.raises(InvalidSegmentTextError):
        await correct.edit(ANA, audio_id, 0, _text("   "), IP)
    with pytest.raises(InvalidSpeakerError):
        await correct.edit(ANA, audio_id, 0, SegmentEdit(None, "D", SECRET, "A"), IP)
    with pytest.raises(SegmentNotFoundError):
        await correct.edit(ANA, audio_id, 2, _text("Otro"), IP)
    with pytest.raises(SegmentNotFoundError):
        await correct.edit(ANA, audio_id, -1, _text("Otro"), IP)
    with pytest.raises(AudioNotFoundError):
        await correct.edit(ANA, 99, 0, _text("Otro"), IP)

    assert world.store.audits == []


async def test_un_renglon_largo_de_la_maquina_se_puede_corregir() -> None:
    world = World()
    audio_id = await world.audio()
    # La máquina escribió un renglón de unas 8,000 letras (una ventana sin hablantes).
    machine = "dijo que sí " * 700
    world.store.segments[audio_id] = (Segment("A", 0, 600, machine.strip()), SEGMENTS[1])
    base = machine.strip()

    first = await world.as_(ANA).edit(
        ANA, audio_id, 0, _text(base.replace("sí", "no", 1), base), IP
    )
    # La segunda corrección se mide contra el original de la máquina, no contra lo corregido.
    grown = first.segment.text + " y algo más" * 40
    second = await world.as_(ANA).edit(ANA, audio_id, 0, _text(grown, first.segment.text), IP)
    with pytest.raises(InvalidSegmentTextError):
        await world.as_(ANA).edit(
            ANA, audio_id, 0, _text(grown + " x" * 300, second.segment.text), IP
        )

    assert first.segment.text.startswith("dijo que no dijo que sí")
    assert second.segment.text == grown


async def test_restaurar_el_original() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).edit(ANA, audio_id, 0, SegmentEdit("Uno", "C", SECRET, "A"), IP)
    world.store.audits.clear()
    world.changes.published.clear()

    result = await world.as_(JEFA).restore(JEFA, audio_id, 0, IP)

    assert (result.segment.text, result.segment.speaker, result.segment.edit) == (SECRET, "A", None)
    assert result.analysis_pending is True
    assert world.store.audios[audio_id].speakers == 2
    ((_, audit),) = world.store.audits
    assert (audit.action, audit.payload) == (
        ACTION_SEGMENT_RESTORED,
        {"name": "sintetico.wav", "position": 0},
    )
    assert [c.entity_id for c in world.changes.published] == [audio_id]


async def test_restaurar_uno_sin_corregir_no_hace_nada() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).restore(ANA, audio_id, 1, IP)

    assert result.segment == SEGMENTS[1]
    assert world.store.audits == []
    with pytest.raises(SegmentNotFoundError):
        await world.as_(ANA).restore(ANA, audio_id, 5, IP)


async def test_restaurar_a_la_vez_que_otra_persona() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).edit(ANA, audio_id, 0, _text("Uno"), IP)
    world.store.audits.clear()

    def restored_by_someone() -> None:
        segments = list(world.store.segments[audio_id])
        segments[0] = SEGMENTS[0]
        world.store.segments[audio_id] = tuple(segments)

    world.store.before_write = restored_by_someone

    result = await world.as_(ANA).restore(ANA, audio_id, 0, IP)

    assert result.segment == SEGMENTS[0]
    assert world.store.audits == []
