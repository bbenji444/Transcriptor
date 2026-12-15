"""Segmentos, hablantes, normalización y WER (``app.domain.transcription``)."""

import pytest

from app.domain.transcription import (
    Doubt,
    Segment,
    Transcript,
    audio_clock,
    line_clock,
    normalize_words,
    phrase_found,
    relabel_speakers,
    speaker_label,
    word_error_rate,
)


def test_normaliza_sin_mayusculas_acentos_ni_puntuacion() -> None:
    assert normalize_words("¿Ya llegó el POLLO, güey?") == ["ya", "llego", "el", "pollo", "guey"]


def test_la_enie_se_queda() -> None:
    assert normalize_words("Año, NIÑO") == ["año", "niño"]


def test_numeros_cuentan_como_palabras() -> None:
    assert normalize_words("son 50 mil") == ["son", "50", "mil"]


@pytest.mark.parametrize(
    ("reference", "hypothesis", "expected"),
    [
        ("el pollo llega mañana", "El pollo llega mañana.", 0.0),
        ("el pollo llega mañana", "el pollo llega", 0.25),
        ("el pollo llega mañana", "el polo llega mañana", 0.25),
        ("el pollo", "el pollo sí llega mañana", 1.5),
        ("", "", 0.0),
        ("", "algo", 1.0),
    ],
)
def test_wer(reference: str, hypothesis: str, expected: float) -> None:
    assert word_error_rate(reference, hypothesis) == pytest.approx(expected)


def test_frase_completa_sin_acentos() -> None:
    assert phrase_found("cuerno de chivo", "Traigo dos CUERNOS de chivo... no, un cuerno de chivo")
    assert not phrase_found("cuerno de chivo", "un cuerno, de cabra")
    assert not phrase_found("", "algo")


def test_hablantes_en_orden_de_aparicion() -> None:
    assert relabel_speakers(["speaker_1", "speaker_0", "speaker_1"]) == ["A", "B", "A"]
    assert speaker_label(0) == "A"
    assert speaker_label(26) == "A2"


def test_texto_y_hablantes_de_la_transcripcion() -> None:
    transcript = Transcript(
        segments=(Segment("A", 0, 1, " Hola. "), Segment("B", 1, 2, ""), Segment("B", 2, 3, "Sí.")),
        language="es",
        duration_seconds=3,
        engine="fixture",
    )

    assert transcript.text == "Hola. Sí."
    assert transcript.speakers == ("A", "B")


def test_segmento_sin_dudas_por_omision() -> None:
    # Las llamadas de antes de la F7 (cuatro campos) siguen sirviendo.
    assert Segment("A", 0, 1, "Hola").doubts == ()
    doubtful = Segment("A", 0, 1, "Ya llegó", (Doubt(3, 8, 0.42),))
    assert doubtful.text[doubtful.doubts[0].start : doubtful.doubts[0].end] == "llegó"


def test_reloj_del_renglon_y_de_la_duracion() -> None:
    # La misma forma que ve la IA: «(00:12)» al inicio de cada renglón.
    assert [line_clock(s) for s in (0, 12.9, 75, 3600, 3725.4, -3)] == [
        "00:00",
        "00:12",
        "01:15",
        "1:00:00",
        "1:02:05",
        "00:00",
    ]
    assert audio_clock(37, pad_minutes=False) == "0:37"
    assert audio_clock(3725, pad_minutes=False) == "1:02:05"
