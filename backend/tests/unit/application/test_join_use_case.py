"""«Unir con el siguiente» y «Separar» (F8; ADR-0009): permisos, estados, choques y bitácora.

Datos sintéticos: una llamada donde la máquina partió una oración en dos y
le puso cada mitad a una letra distinta.
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.application.audit import Actor, AuditEntry
from app.application.use_cases.corrections import (
    ACTION_SEGMENTS_JOINED,
    ACTION_SEGMENTS_UNJOINED,
    CorrectTranscript,
    SegmentEdit,
)
from app.domain.access import AuthUser, Role
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel
from app.domain.audios import AudioForbiddenError, AudioNotFoundError, AudioStatus, NewAudio
from app.domain.corrections import AudioBusyError, SegmentNotFoundError
from app.domain.joining import NoNextSegmentError, NotJoinedError, SegmentsChangedError
from app.domain.transcription import Segment
from tests.unit.fake_audios import WHEN, FakeAudios
from tests.unit.fake_changes import FakeChanges

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
LUIS = AuthUser(4, "luis", "Luis", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
IP = "198.51.100.7"
SEGMENTS = (
    Segment("A", 0, 2, "Bueno."),
    Segment("B", 2, 4, "Te veo en"),
    Segment("C", 4, 6, "la bodega."),
    Segment("A", 6, 8, "Va."),
)
BASE = ("Te veo en", "la bodega.")
JOINED = "Te veo en la bodega."
ANALYSIS = AudioAnalysis(
    level=10,
    label=InterestLabel.LOW,
    summary="Quedan de verse.",
    summary_engine="extractivo",
    topics=(),
    findings=(
        FindingView(2, 3, 9, 4.0, "bodega", "Lugar", None, "Tema", "violet"),
        FindingView(3, 0, 2, 6.0, "va", "Clave", None, "Tema", "violet"),
    ),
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
                duration_seconds=8,
                sha256="0" * 64,
                cost=1,
                purge_at=WHEN + timedelta(days=90),
            ),
            "0" * 32,
            AuditEntry(Actor("prueba"), "audio.uploaded", {}),
        )
        self.store.audits.clear()
        self.store.audios[audio.id] = replace(audio, status=self.status, speakers=3)
        self.store.segments[audio.id] = SEGMENTS
        self.store.analyses[audio.id] = ANALYSIS
        return audio.id

    def as_(self, user: AuthUser) -> CorrectTranscript:
        self.store.viewer = user.user_id
        return self.correct


async def test_la_duena_une_un_renglon_con_el_siguiente() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)

    assert result.position == 1
    segments = result.detail.segments
    assert [s.text for s in segments] == ["Bueno.", JOINED, "Va."]
    # El unido lleva el hablante del primero y va del inicio de uno al fin del otro.
    assert (segments[1].speaker, segments[1].start, segments[1].end) == ("B", 2, 6)
    assert len(segments[1].joins) == 1
    # «C» se quedó sin renglones: deja de contar, y las letras no se renumeran.
    assert result.detail.audio.speakers == 2
    assert [s.speaker for s in segments] == ["A", "B", "A"]
    assert result.detail.audio.analysis_requested is True
    assert result.detail.joined_segments == 1
    [(logged_id, audit)] = world.store.audits
    assert (logged_id, audit.action) == (audio_id, ACTION_SEGMENTS_JOINED)
    # El texto nunca va en la bitácora.
    assert audit.payload == {"name": "sintetico.wav", "position": 1}
    assert len(world.changes.published) == 1


async def test_unir_reacomoda_los_hallazgos_de_abajo() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)

    assert result.detail.analysis is not None
    findings = result.detail.analysis.findings
    # El del absorbido pasa al unido con sus letras recorridas; el de abajo sube.
    assert [(f.segment, f.start, f.end) for f in findings] == [(1, 13, 19), (2, 0, 2)]
    assert JOINED[13:19] == "bodega"


async def test_separar_regresa_los_dos_renglones() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)
    world.store.audits.clear()

    result = await world.as_(ANA).unjoin(ANA, audio_id, 1, JOINED, IP)

    segments = result.detail.segments
    assert [(s.speaker, s.start, s.end, s.text) for s in segments] == [
        (s.speaker, s.start, s.end, s.text) for s in SEGMENTS
    ]
    assert all(not s.joins for s in segments)
    assert result.detail.audio.speakers == 3
    assert result.detail.analysis is not None
    assert [f.segment for f in result.detail.analysis.findings] == [1, 3]
    [(_, audit)] = world.store.audits
    assert audit.action == ACTION_SEGMENTS_UNJOINED
    assert audit.payload == {"name": "sintetico.wav", "position": 1}


async def test_unir_tres_renglones_seguidos_y_separar_el_ultimo() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)

    three = await world.as_(ANA).join(ANA, audio_id, 1, (JOINED, "Va."), IP)

    assert [s.text for s in three.detail.segments] == ["Bueno.", "Te veo en la bodega. Va."]
    assert len(three.detail.segments[1].joins) == 2

    back = await world.as_(ANA).unjoin(ANA, audio_id, 1, "Te veo en la bodega. Va.", IP)
    assert [s.text for s in back.detail.segments] == ["Bueno.", JOINED, "Va."]
    assert len(back.detail.segments[1].joins) == 1


async def test_separar_pierde_lo_corregido_despues_de_unir() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)
    fixed = "Te veo en la bodega de siempre."
    await world.as_(ANA).edit(ANA, audio_id, 1, SegmentEdit(fixed, None, JOINED, "B"), IP)

    result = await world.as_(ANA).unjoin(ANA, audio_id, 1, fixed, IP)

    assert [s.text for s in result.detail.segments] == [s.text for s in SEGMENTS]
    assert all(s.edit is None for s in result.detail.segments)


async def test_un_superusuario_une_en_un_audio_ajeno() -> None:
    world = World()
    audio_id = await world.audio()

    result = await world.as_(JEFA).join(JEFA, audio_id, 1, BASE, IP)

    assert len(result.detail.segments) == len(SEGMENTS) - 1


async def test_quien_lo_ve_por_carpeta_compartida_no_une_ni_separa() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).join(PEPE, audio_id, 1, BASE, IP)
    await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)
    with pytest.raises(AudioForbiddenError):
        await world.as_(PEPE).unjoin(PEPE, audio_id, 1, JOINED, IP)


async def test_quien_no_lo_ve_recibe_404() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(AudioNotFoundError):
        await world.as_(LUIS).join(LUIS, audio_id, 1, BASE, IP)


async def test_un_audio_que_se_procesa_no_se_une() -> None:
    world = World(AudioStatus.TRANSCRIBING)
    audio_id = await world.audio()

    with pytest.raises(AudioBusyError):
        await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)


async def test_el_ultimo_renglon_no_tiene_con_cual_unirse() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(NoNextSegmentError) as error:
        await world.as_(ANA).join(ANA, audio_id, 3, ("Va.", ""), IP)
    assert error.value.code == "no_next_segment"
    with pytest.raises(SegmentNotFoundError):
        await world.as_(ANA).join(ANA, audio_id, 9, BASE, IP)


async def test_si_la_pantalla_tenia_otro_texto_no_se_une() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(SegmentsChangedError) as error:
        await world.as_(ANA).join(ANA, audio_id, 1, ("Te veo en", "otra cosa"), IP)

    assert error.value.code == "segments_changed"
    assert world.store.segments[audio_id] == SEGMENTS
    assert world.store.audits == []


async def test_alguien_cambia_un_renglon_entre_la_lectura_y_la_escritura() -> None:
    world = World()
    audio_id = await world.audio()

    def someone_else() -> None:
        segments = list(world.store.segments[audio_id])
        segments[2] = replace(segments[2], text="la tienda.")
        world.store.segments[audio_id] = tuple(segments)

    world.store.before_write = someone_else

    with pytest.raises(SegmentsChangedError):
        await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)

    # No se escribió nada, ni la bitácora, ni se pidió el análisis.
    assert len(world.store.segments[audio_id]) == len(SEGMENTS)
    assert world.store.audits == []
    assert world.store.audios[audio_id].analysis_requested is False


async def test_el_audio_se_ocupa_entre_la_lectura_y_la_escritura() -> None:
    world = World()
    audio_id = await world.audio()

    def redo() -> None:
        world.store.audios[audio_id] = replace(world.store.audios[audio_id], redo_pending=True)

    world.store.before_write = redo

    with pytest.raises(AudioBusyError):
        await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)
    assert world.store.audits == []


async def test_un_renglon_sin_unir_no_se_separa() -> None:
    world = World()
    audio_id = await world.audio()

    with pytest.raises(NotJoinedError) as error:
        await world.as_(ANA).unjoin(ANA, audio_id, 1, "Te veo en", IP)

    assert error.value.code == "segment_not_joined"
    assert world.store.audits == []


async def test_separar_con_otro_texto_en_pantalla_no_escribe() -> None:
    world = World()
    audio_id = await world.audio()
    await world.as_(ANA).join(ANA, audio_id, 1, BASE, IP)
    world.store.audits.clear()

    with pytest.raises(SegmentsChangedError):
        await world.as_(ANA).unjoin(ANA, audio_id, 1, "Te veo en", IP)

    assert len(world.store.segments[audio_id]) == len(SEGMENTS) - 1
    assert world.store.audits == []
