"""«Unir letras» y «Separar» (F7, parte 2; ADR-0008): permisos, estados, choque y bitácora.

Datos sintéticos con el patrón de una llamada real del 14/12/2026: dos voces
que la máquina partió en cuatro letras.
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.application.audit import Actor, AuditEntry
from app.application.use_cases.corrections import (
    ACTION_SPEAKERS_MERGED,
    ACTION_SPEAKERS_SPLIT,
    CorrectTranscript,
    SegmentEdit,
)
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioForbiddenError, AudioNotFoundError, AudioStatus, NewAudio
from app.domain.corrections import (
    AudioBusyError,
    InvalidSpeakerError,
    SameSpeakerError,
    SpeakersChangedError,
    merged_speakers,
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
    Segment("A", 0, 2, SECRET, (Doubt(13, 18, 0.4),)),
    Segment("B", 2, 4, "Ya, aquí está."),
    Segment("C", 4, 5, "¿Y el otro?", (Doubt(5, 10, 0.3),)),
    Segment("D", 5, 6, "Mañana."),
    Segment("C", 6, 7, "Va."),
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
                duration_seconds=7,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            AuditEntry(Actor("prueba"), "audio.uploaded", {}),
        )
        self.store.audits.clear()
        self.store.audios[audio.id] = replace(audio, status=self.status, speakers=4)
        self.store.segments[audio.id] = SEGMENTS
        return audio.id

    def as_(self, user: AuthUser) -> CorrectTranscript:
        self.store.viewer = user.user_id
        return self.correct


async def test_unir_pasa_todos_los_renglones_como_correccion_a_mano() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).merge(ANA, audio_id, "c", "a", IP)

    segments = result.detail.segments
    assert (result.lines, result.positions) == (2, (2, 4))
    assert [s.speaker for s in segments] == ["A", "B", "A", "D", "A"]
    # El texto y las dudas no cambian; el original de la máquina se guarda.
    assert [s.text for s in segments] == [s.text for s in SEGMENTS]
    assert segments[2].doubts == SEGMENTS[2].doubts
    assert segments[2].edit is not None
    assert (segments[2].edit.editor_id, segments[2].edit.original_speaker) == (ANA.user_id, "C")
    assert segments[2].edit.original_text == SEGMENTS[2].text
    # Los demás renglones no se tocan.
    assert segments[0] == SEGMENTS[0]
    assert segments[1].edit is None
    # Se pide volver a analizar (el mecanismo de la corrección) y se avisa en vivo.
    assert world.store.audios[audio_id].analysis_requested is True
    assert world.store.audios[audio_id].speakers == 3
    assert [c.entity_id for c in world.changes.published] == [audio_id]
    # Sin volver a nombrar: quedan A, B y D, y C dice con quién se unió.
    assert [m.letter for m in merged_speakers(segments)] == ["C"]


async def test_la_bitacora_dice_las_letras_y_cuantos_renglones_sin_el_texto(
    caplog: pytest.LogCaptureFixture,
) -> None:
    world = World()
    audio_id = await world.audio()
    caplog.set_level("INFO")

    await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)

    ((logged_id, audit),) = world.store.audits
    assert logged_id == audio_id
    assert (audit.action, audit.actor.user_id, audit.actor.ip) == (
        ACTION_SPEAKERS_MERGED,
        "ana",
        IP,
    )
    assert audit.payload == {"name": "sintetico.wav", "from": "C", "into": "A", "lines": 2}
    for said in (SECRET, "¿Y el otro?", "Va."):
        assert said not in str(audit.payload)
        assert said not in caplog.text
    assert "sintetico" not in caplog.text


async def test_el_superusuario_une_en_un_audio_ajeno() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(JEFA).merge(JEFA, audio_id, "D", "B", IP)

    assert result.lines == 1
    edit = result.detail.segments[3].edit
    assert edit is not None
    assert edit.editor_id == JEFA.user_id


async def test_quien_lo_ve_por_carpeta_compartida_no_une_ni_separa() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).merge(PEPE, audio_id, "C", "A", IP)
    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).split(PEPE, audio_id, "C", IP)
    assert world.store.audits == []


async def test_otra_persona_ni_lo_ve() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(AudioNotFoundError):
        await world.as_(LUIS).merge(LUIS, audio_id, "C", "A", IP)
    with pytest.raises(AudioNotFoundError):
        await world.as_(LUIS).split(LUIS, audio_id, "C", IP)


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
async def test_un_audio_ocupado_no_se_une(status: AudioStatus) -> None:
    world = World(status)
    audio_id = await world.audio()

    with pytest.raises(AudioBusyError):
        await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)
    with pytest.raises(AudioBusyError):
        await world.as_(ANA).split(ANA, audio_id, "C", IP)


async def test_con_volver_a_transcribir_pendiente_no_se_une() -> None:
    world = World()
    audio_id = await world.audio()
    world.store.audios[audio_id] = replace(world.store.audios[audio_id], redo_pending=True)

    with pytest.raises(AudioBusyError) as error:
        await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)

    assert error.value.code == "audio_busy"


async def test_un_analisis_pendiente_no_bloquea() -> None:
    world = World()
    audio_id = await world.audio()
    world.store.audios[audio_id] = replace(world.store.audios[audio_id], analysis_requested=True)

    first = await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)
    second = await world.as_(ANA).merge(ANA, audio_id, "D", "B", IP)

    assert (first.lines, second.lines) == (2, 1)
    assert [s.speaker for s in second.detail.segments] == ["A", "B", "A", "B", "A"]


async def test_la_misma_letra_o_una_que_no_existe_no_se_une() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(SameSpeakerError) as same:
        await world.as_(ANA).merge(ANA, audio_id, "A", "a", IP)
    with pytest.raises(InvalidSpeakerError) as missing:
        await world.as_(ANA).merge(ANA, audio_id, "E", "A", IP)
    with pytest.raises(InvalidSpeakerError) as missing_into:
        await world.as_(ANA).merge(ANA, audio_id, "C", "Z", IP)

    assert same.value.code == "same_speaker"
    assert missing.value.details["field"] == "from"
    assert missing_into.value.details["field"] == "into"
    assert world.store.segments[audio_id] == SEGMENTS
    assert world.store.audits == []
    assert world.store.audios[audio_id].analysis_requested is False


async def test_una_letra_que_agrego_el_lapiz_no_se_une_y_otra_si_se_une_con_ella() -> None:
    # Antes, «E se unió con A» y su «Deshacer» fallaba con 422: «Separar E»
    # no encuentra renglones que la máquina le haya puesto a E.
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).edit(ANA, audio_id, 1, SegmentEdit(None, "E", SEGMENTS[1].text, "B"), IP)
    added = world.store.segments[audio_id]
    world.store.audits.clear()

    with pytest.raises(InvalidSpeakerError) as error:
        await world.as_(ANA).merge(ANA, audio_id, "E", "A", IP)

    assert error.value.details["field"] == "from"
    assert world.store.segments[audio_id] == added
    assert world.store.audits == []
    # Al revés sí, y «Deshacer» (separar A) la regresa.
    joined = await world.as_(ANA).merge(ANA, audio_id, "A", "E", IP)
    undone = await world.as_(ANA).split(ANA, audio_id, "A", IP)
    assert joined.lines == undone.lines == 1
    assert [s.speaker for s in undone.detail.segments] == ["A", "E", "C", "D", "C"]


async def test_una_letra_ya_unida_no_se_une_otra_vez() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)

    with pytest.raises(InvalidSpeakerError):
        await world.as_(ANA).merge(ANA, audio_id, "C", "B", IP)


async def test_todo_o_nada_si_alguien_cambia_la_letra_en_medio() -> None:
    world = World()
    audio_id = await world.audio()

    def someone_else() -> None:
        # La jefa pasa un renglón de C a B entre la lectura y la escritura.
        segments = list(world.store.segments[audio_id])
        segments[4] = replace(segments[4], speaker="B")
        world.store.segments[audio_id] = tuple(segments)

    world.store.before_write = someone_else

    with pytest.raises(SpeakersChangedError) as error:
        await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)

    assert error.value.code == "speakers_changed"
    # No se escribió ningún renglón, ni la bitácora, ni se pidió el análisis.
    assert [s.speaker for s in world.store.segments[audio_id]] == ["A", "B", "C", "D", "B"]
    assert all(s.edit is None for s in world.store.segments[audio_id])
    assert world.store.audits == []
    assert world.store.audios[audio_id].analysis_requested is False


async def test_el_audio_se_ocupa_entre_la_lectura_y_la_escritura() -> None:
    world = World()
    audio_id = await world.audio()

    def redo() -> None:
        world.store.audios[audio_id] = replace(world.store.audios[audio_id], redo_pending=True)

    world.store.before_write = redo

    with pytest.raises(AudioBusyError):
        await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)
    assert world.store.audits == []


async def test_unir_conserva_una_correccion_de_texto_y_su_original() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).edit(
        ANA, audio_id, 2, SegmentEdit("¿Y el otro qué?", None, "¿Y el otro?", "C"), IP
    )

    result = await world.as_(JEFA).merge(JEFA, audio_id, "C", "A", IP)

    moved = result.detail.segments[2]
    assert (moved.text, moved.speaker, moved.doubts) == ("¿Y el otro qué?", "A", ())
    assert moved.edit is not None
    assert (moved.edit.original_text, moved.edit.original_speaker) == ("¿Y el otro?", "C")


async def test_separar_deshace_la_union() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)
    world.store.audits.clear()

    result = await world.as_(ANA).split(ANA, audio_id, "c", IP)

    assert (result.lines, result.positions) == (2, (2, 4))
    # Quedó como lo dejó la máquina: sin marca de corregido y con sus dudas.
    assert result.detail.segments == tuple(
        replace(s, changed_at=WHEN) if s.speaker == "C" else s for s in SEGMENTS
    )
    assert merged_speakers(result.detail.segments) == ()
    assert world.store.audios[audio_id].speakers == 4
    ((_, audit),) = world.store.audits
    assert audit.action == ACTION_SPEAKERS_SPLIT
    assert audit.payload == {"name": "sintetico.wav", "letter": "C", "lines": 2}


async def test_separar_conserva_la_correccion_del_texto() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)
    await world.as_(ANA).edit(ANA, audio_id, 4, SegmentEdit("Va, pues.", None, "Va.", "A"), IP)

    result = await world.as_(JEFA).split(JEFA, audio_id, "C", IP)

    kept, plain = result.detail.segments[4], result.detail.segments[2]
    assert (kept.speaker, kept.text) == ("C", "Va, pues.")
    assert kept.edit is not None
    assert (kept.edit.editor_id, kept.edit.original_speaker) == (JEFA.user_id, "C")
    assert (plain.speaker, plain.edit) == ("C", None)


async def test_separar_sin_nada_que_regresar_no_escribe() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).split(ANA, audio_id, "C", IP)

    assert (result.lines, result.positions) == (0, ())
    assert world.store.audits == []
    assert world.store.audios[audio_id].analysis_requested is False
    assert world.changes.published == []


async def test_separar_una_letra_que_la_maquina_no_puso() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(InvalidSpeakerError) as error:
        await world.as_(ANA).split(ANA, audio_id, "E", IP)

    assert error.value.details["allowed"] == ["A", "B", "C", "D"]


async def test_separar_choca_si_alguien_lo_cambio_en_medio() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).merge(ANA, audio_id, "C", "A", IP)
    world.store.audits.clear()
    # Otra persona ya separó mientras tanto.
    joined = world.store.segments[audio_id]
    world.store.before_write = lambda: world.store.segments.__setitem__(audio_id, SEGMENTS)

    with pytest.raises(SpeakersChangedError):
        await world.as_(ANA).split(ANA, audio_id, "C", IP)

    assert world.store.audits == []
    assert joined != SEGMENTS
