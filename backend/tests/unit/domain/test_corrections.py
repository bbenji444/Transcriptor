"""Las reglas de la corrección a mano (F7, parte 2): el texto, los hablantes y quién corrige."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.domain.access import AuthUser, Role
from app.domain.audios import Audio, AudioDetail, AudioStatus
from app.domain.corrections import (
    MAX_SEGMENT_CHARS,
    SEGMENT_GROWTH_CHARS,
    InvalidSegmentTextError,
    InvalidSpeakerError,
    allowed_speakers,
    can_edit,
    changed_after_analysis,
    check_speaker,
    clean_segment_text,
    is_busy,
    max_segment_chars,
    may_correct,
)
from app.domain.transcription import ManualEdit, Segment, speaker_label
from tests.unit.fake_audios import WHEN

ANA = AuthUser(2, "ana", "Ana", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe", Role.USER)
JEFA = AuthUser(1, "jefa", "Jefa", Role.SUPERUSER)
AUDIO = Audio(
    id=1,
    user_id=ANA.user_id,
    owner_name="Ana",
    case_id=None,
    name="sintetico.wav",
    mime_type="audio/wav",
    size_bytes=10,
    duration_seconds=3,
    status=AudioStatus.DONE,
    cost=1,
    engine="fixture",
    language="es",
    speakers=2,
    error="",
    attempts=1,
    created_at=WHEN,
    finished_at=WHEN,
    purge_at=WHEN,
    file_deleted_at=None,
)
SEGMENTS = (Segment("A", 0, 1, "¿Ya llegó?"), Segment("B", 1, 2, "Ya."))


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("  ¿Ya llegó el pollo?  ", "¿Ya llegó el pollo?"),
        ("¿Ya llegó\nel pollo?", "¿Ya llegó el pollo?"),
        ("¿Ya llegó\r\nel pollo?", "¿Ya llegó el pollo?"),
        ("Uno\tdos tres", "Uno dos tres"),
        ("x" * MAX_SEGMENT_CHARS, "x" * MAX_SEGMENT_CHARS),
        ("Año, güey", "Año, güey"),
    ],
)
def test_el_texto_se_limpia(raw: str, clean: str) -> None:
    assert clean_segment_text(raw) == clean


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "\n\n",
        "x" * (MAX_SEGMENT_CHARS + 1),
        "Ya\x00llegó",
        "Ya\x1bllegó",
        "Ya\x7f",
        # Un surrogado suelto (JSON acepta "\ud800"): no se puede guardar en UTF-8.
        "Ya\ud800llegó",
        # La inversión bidi y los invisibles: en pantalla se vería otra cosa.
        "Ya\u202ellegó",
        "Ya\u2066llegó\u2069",
        "Ya\u200bllegó",
        "Ya\u200fllegó",
        "Ya\u2060llegó",
        "\ufeffYa llegó",
        # Uso privado y sin asignar.
        "Ya\ue000",
        "Ya\U000e0080",
    ],
)
def test_el_texto_que_no_sirve(raw: str) -> None:
    with pytest.raises(InvalidSegmentTextError) as error:
        clean_segment_text(raw)

    assert error.value.details["field"] == "text"


def test_el_texto_muy_largo_dice_el_tope() -> None:
    with pytest.raises(InvalidSegmentTextError) as error:
        clean_segment_text("x" * (MAX_SEGMENT_CHARS + 1))

    assert error.value.details["max_chars"] == MAX_SEGMENT_CHARS
    assert "2,000" in error.value.message


def test_un_renglon_largo_de_la_maquina_se_corrige_con_su_largo_y_un_margen() -> None:
    machine = "palabra " * 1000  # unas 8,000 letras, como una ventana de OpenAI sin hablantes
    limit = max_segment_chars(machine)

    fixed = clean_segment_text(machine.replace("palabra", "palabras", 1), limit)

    assert limit == len(machine) + SEGMENT_GROWTH_CHARS
    assert fixed.startswith("palabras palabra")
    assert max_segment_chars("Ya.") == MAX_SEGMENT_CHARS
    with pytest.raises(InvalidSegmentTextError) as error:
        clean_segment_text("x" * (limit + 1), limit)
    assert error.value.details["max_chars"] == limit


def test_hablantes_permitidos_son_los_del_audio_y_la_letra_siguiente() -> None:
    assert allowed_speakers(SEGMENTS) == ("A", "B", "C")
    assert allowed_speakers(()) == ("A",)
    # Si «B» ya no dice nada, la letra libre es «B».
    assert allowed_speakers((Segment("A", 0, 1, "x"), Segment("C", 1, 2, "y"))) == ("A", "C", "B")


def test_despues_de_la_z_sigue_a2() -> None:
    letters = [Segment(speaker_label(i), i, i + 1, "x") for i in range(26)]

    assert allowed_speakers(letters)[-1] == "A2"


def test_el_hablante_se_revisa() -> None:
    assert check_speaker(" b ", SEGMENTS) == "B"
    assert check_speaker("C", SEGMENTS) == "C"
    with pytest.raises(InvalidSpeakerError) as error:
        # Solo una persona nueva a la vez: «D» todavía no.
        check_speaker("D", SEGMENTS)

    assert error.value.details["allowed"] == ["A", "B", "C"]


def test_quien_corrige() -> None:
    assert may_correct(AUDIO, ANA) is True
    assert may_correct(AUDIO, JEFA) is True
    assert may_correct(AUDIO, PEPE) is False


@pytest.mark.parametrize(
    ("status", "redo", "busy"),
    [
        (AudioStatus.DONE, False, False),
        (AudioStatus.DONE, True, True),
        (AudioStatus.QUEUED, False, True),
        (AudioStatus.TRANSCRIBING, False, True),
        (AudioStatus.DIARIZING, False, True),
        (AudioStatus.ANALYZING, False, True),
        (AudioStatus.FAILED, False, True),
    ],
)
def test_cuando_se_corrige(status: AudioStatus, redo: bool, busy: bool) -> None:
    audio = replace(AUDIO, status=status, redo_pending=redo)

    assert is_busy(audio) is busy
    assert can_edit(audio, ANA) is not busy
    assert can_edit(audio, PEPE) is False


def test_un_analisis_pendiente_no_bloquea() -> None:
    assert can_edit(replace(AUDIO, analysis_requested=True), ANA) is True


def test_el_detalle_cuenta_los_corregidos() -> None:
    edit = ManualEdit(2, "Ana", WHEN, "Ya.", "B")
    detail = AudioDetail(AUDIO, (SEGMENTS[0], replace(SEGMENTS[1], text="Ya, ya.", edit=edit)))

    assert detail.edited_segments == 1
    assert AudioDetail(AUDIO, SEGMENTS).edited_segments == 0


def test_que_renglones_cambiaron_despues_del_analisis() -> None:
    later = WHEN + timedelta(minutes=1)
    segments = (
        Segment("A", 0, 1, "Corregido antes", changed_at=WHEN - timedelta(minutes=1)),
        Segment("B", 1, 2, "Corregido después", changed_at=later),
        Segment("A", 2, 3, "Restaurado después", changed_at=later),
        Segment("B", 3, 4, "Nunca cambió"),
    )

    assert changed_after_analysis(segments, WHEN) == {1, 2}
    assert changed_after_analysis(segments, later) == frozenset()
    # Sin análisis guardado, todo lo que cambió cuenta.
    assert changed_after_analysis(segments, None) == {0, 1, 2}
