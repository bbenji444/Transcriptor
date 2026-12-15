"""Segmentos, hablantes, normalización, WER y los errores que lee el analista.

``app.domain.transcription``.
"""

import pytest

from app.domain.technical_words import TECHNICAL_WORDS
from app.domain.transcription import (
    AUDIO_LONGER_THAN_SAID,
    AUDIO_TOO_HEAVY,
    SPEAKERS_FAILED,
    UNAVAILABLE_GAVE_UP,
    UNAVAILABLE_RETRYING,
    UNREADABLE_AUDIO,
    UNTRANSCRIBABLE_AUDIO,
    UNTRANSCRIBED,
    Doubt,
    Segment,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
    audio_clock,
    line_clock,
    normalize_words,
    phrase_found,
    relabel_speakers,
    shown_error,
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


def test_los_errores_de_la_transcripcion_no_dicen_con_que() -> None:
    unavailable = TranscriberUnavailableError(detail="OpenAI rechazó la llave (OPENAI_API_KEY).")
    failed = TranscriptionFailedError(UNTRANSCRIBABLE_AUDIO, detail="OpenAI no pudo con él.")

    # El analista lee el mensaje; lo técnico va aparte y no sale en la API.
    assert unavailable.message == UNAVAILABLE_RETRYING
    assert str(unavailable) == UNAVAILABLE_RETRYING
    assert unavailable.detail == "OpenAI rechazó la llave (OPENAI_API_KEY)."
    assert (unavailable.details, failed.details) == ({}, {})
    assert (failed.message, failed.detail) == (UNTRANSCRIBABLE_AUDIO, "OpenAI no pudo con él.")
    assert TranscriptionFailedError(UNREADABLE_AUDIO).detail == ""
    for shown in (
        UNAVAILABLE_RETRYING,
        UNAVAILABLE_GAVE_UP,
        UNREADABLE_AUDIO,
        UNTRANSCRIBABLE_AUDIO,
        AUDIO_TOO_HEAVY,
        AUDIO_LONGER_THAN_SAID,
        SPEAKERS_FAILED,
        UNTRANSCRIBED,
    ):
        # La misma lista que revisan la pantalla y los reportes.
        assert TECHNICAL_WORDS.search(shown) is None, shown
        assert shown_error(shown) == shown


@pytest.mark.parametrize(
    "stored",
    [
        "OpenAI rechazó la llave (OPENAI_API_KEY).",
        "La cuenta de OpenAI no tiene saldo. Avísale al administrador.",
        "El audio pesa demasiado para OpenAI aun comprimido.",
        "Whisper no pudo leer este audio (¿está dañado?).",
        "AssemblyAI tardó más de lo permitido. Intenta de nuevo más tarde.",
        "ElevenLabs rechazó la llave (ELEVENLABS_API_KEY).",
        "El audio dura más de lo permitido (AUDIO_MAX_MINUTES), aunque su archivo decía menos.",
        "El motor no pudo con este audio.",
        "El archivo del audio no se pudo descifrar (¿cambió AUDIO_KEY?).",
        # Lo que la lista de antes dejaba pasar (revisión del 14/12/2026).
        "Los motores de hoy no pudieron con este audio.",
        "ElevenLabs (scribe_v1) no respondió.",
        "Whisper large-v3-turbo se quedó sin memoria.",
        "Ollama no respondió.",
        "Claude rechazó la petición.",
        "Se acabaron los tokens de la cuenta.",
        "El plan gratis no alcanza para este audio.",
        "La I.A. no respondió.",
    ],
)
def test_un_motivo_guardado_antes_de_la_regla_se_muestra_neutro(stored: str) -> None:
    assert shown_error(stored) == UNTRANSCRIBED


def test_un_motivo_neutro_pasa_igual() -> None:
    for stored in ("", "El archivo del audio está dañado.", "falló"):
        assert shown_error(stored) == stored
