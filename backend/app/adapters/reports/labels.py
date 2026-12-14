"""Textos y cifras del reporte en español, con las palabras de la pantalla (F5).

Los rótulos son los de ``frontend/src/ui/texts.ts`` («Hablante A»,
«Listo», «Alto · 82»), para que el reporte diga lo mismo que la pantalla.
Las fechas van en hora de la Ciudad de México.

No hace: no decide qué va en el reporte ni lo dibuja.
"""

from datetime import datetime

from app.application.clock import MEXICO_CITY
from app.domain.analysis import InterestLabel
from app.domain.audios import AudioStatus

_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600
_BYTES_PER_KB = 1024
_BYTES_PER_MB = 1024 * 1024

# Las etapas, como en ``texts.ts`` (audio.status).
STATUS_NAMES = {
    AudioStatus.QUEUED: "En cola",
    AudioStatus.TRANSCRIBING: "Transcribiendo",
    AudioStatus.DIARIZING: "Separando hablantes",
    AudioStatus.ANALYZING: "Analizando",
    AudioStatus.DONE: "Listo",
    AudioStatus.FAILED: "Falló",
}

# El nivel de interés en palabras (especificación §2 y ADR-0003).
INTEREST_NAMES = {
    InterestLabel.HIGH: "Alto",
    InterestLabel.MEDIUM: "Medio",
    InterestLabel.LOW: "Bajo",
    InterestLabel.NONE: "Sin hallazgos",
}

# Los idiomas que pueden salir del motor; el resto va con su código.
_LANGUAGES = {"es": "Español", "en": "Inglés", "pt": "Portugués", "fr": "Francés"}

# Los motores por su prefijo («whisper/large-v3»), con el nombre que se lee.
_ENGINES = {
    "whisper": "Whisper local",
    "assemblyai": "AssemblyAI",
    "elevenlabs": "ElevenLabs",
    "fixture": "Respuesta grabada (pruebas)",
    "claude": "Claude",
    "ollama": "Ollama local",
}

# El resumen que no hace una IA (arma frases con los hallazgos). Cuando la IA
# no responde, el motor guardado es «extractivo (sin IA: …)»: por eso se
# compara el principio y no la cadena entera (A14-1).
_EXTRACTIVE = "extractivo"


def clock_text(seconds: float) -> str:
    """Un segundo del audio como en el reproductor: «01:05» o «1:02:03».

    Args:
        seconds: Segundos desde el inicio.

    Returns:
        Minutos y segundos (con horas si pasa de una).
    """
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, _SECONDS_PER_HOUR)
    minutes, secs = divmod(rest, _SECONDS_PER_MINUTE)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def mexico_datetime(value: datetime | None) -> str:
    """Una fecha como «09/12/2026 14:32», en hora de la Ciudad de México.

    Args:
        value: La fecha (con zona).

    Returns:
        El texto, o «—» si no hay fecha.
    """
    if value is None:
        return "—"
    return value.astimezone(MEXICO_CITY).strftime("%d/%m/%Y %H:%M")


def size_text(size_bytes: int) -> str:
    """El tamaño del archivo: «812 KB» o «4.6 MB».

    Args:
        size_bytes: Bytes.

    Returns:
        El tamaño redondeado.
    """
    if size_bytes >= _BYTES_PER_MB:
        return f"{size_bytes / _BYTES_PER_MB:.1f} MB"
    return f"{max(1, round(size_bytes / _BYTES_PER_KB))} KB"


def status_name(status: AudioStatus) -> str:
    """La etapa del audio en palabras («Listo»)."""
    return STATUS_NAMES[status]


def interest_name(label: InterestLabel | None) -> str:
    """El nivel en palabras («Alto»); sin análisis, «Sin análisis»."""
    if label is None:
        return "Sin análisis"
    return INTEREST_NAMES[label]


def interest_text(level: int | None, label: InterestLabel | None) -> str:
    """El nivel como en la lista de «Audios»: «Alto · 82».

    Args:
        level: De 0 a 100.
        label: El nivel en palabras.

    Returns:
        El texto; «Sin hallazgos» o «Sin análisis» sin cifra.
    """
    if level is None or label is None or label is InterestLabel.NONE:
        return interest_name(label)
    return f"{INTEREST_NAMES[label]} · {level}"


def speaker_name(letter: str) -> str:
    """«Hablante A», como en la pantalla."""
    return f"Hablante {letter}"


def speakers_text(count: int) -> str:
    """«1 hablante» o «2 hablantes»."""
    return "1 hablante" if count == 1 else f"{count} hablantes"


def language_name(code: str) -> str:
    """El idioma en palabras («Español»); si no se conoce, su código."""
    return _LANGUAGES.get(code, code or "—")


def engine_name(engine: str) -> str:
    """El motor como se lee: «Whisper local (large-v3)».

    Args:
        engine: Como lo guarda la base («whisper/large-v3», «claude/…»).

    Returns:
        El nombre, con el modelo entre paréntesis si lo trae.
    """
    if not engine:
        return "—"
    if engine == _EXTRACTIVE:
        return "Extractivo (sin IA)"
    prefix, _, model = engine.partition("/")
    name = _ENGINES.get(prefix, prefix)
    return f"{name} ({model})" if model else name


def summary_by_ai(engine: str) -> bool:
    """Si el resumen lo hizo una IA y hay que revisarlo.

    Args:
        engine: El motor del resumen como lo guarda la base («claude/…»,
            «extractivo» o el respaldo «extractivo (sin IA: …)»).

    Returns:
        ``False`` si no hay motor o si es el extractivo, también cuando
        quedó como respaldo porque la IA no respondió.
    """
    return engine != "" and not engine.startswith(_EXTRACTIVE)


def count_text(count: int, one: str, many: str) -> str:
    """«1 hallazgo», «3 hallazgos».

    Args:
        count: Cuántos.
        one: La palabra en singular.
        many: En plural.

    Returns:
        La cifra con su palabra.
    """
    return f"{count} {one if count == 1 else many}"
