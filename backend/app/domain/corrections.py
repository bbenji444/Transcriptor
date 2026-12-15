"""Las reglas de la corrección a mano de la transcripción (F7, parte 2; ADR-0008).

Benji pidió poder corregir ahí mismo un renglón «que no cuadra». La
transcripción es evidencia: lo que escribió la máquina se conserva y el
renglón corregido lleva quién y cuándo (``ManualEdit``).

Aquí vive lo que no depende de la base ni de HTTP:

- quién corrige: la dueña del audio o un superusuario (como «Volver a
  transcribir»); quien lo ve por una carpeta compartida solo lo lee;
- cuándo: solo un audio listo y sin «Volver a transcribir» pendiente. Un
  «Volver a analizar» pendiente no bloquea: corregir varios renglones
  seguidos solo vuelve a pedirlo, y el trabajador descarta un análisis que
  se volvió a pedir a medias;
- el texto: sin espacios en los extremos, de 1 a ``MAX_SEGMENT_CHARS``
  letras (o lo que medía el renglón de la máquina, más un margen, si era más
  largo), con los saltos de línea y tabuladores vueltos espacio y sin otros
  caracteres invisibles (de control, de formato como la inversión bidi o el
  espacio de ancho cero, surrogados sueltos, de uso privado o sin asignar):
  en un texto que es evidencia, lo que se ve tiene que ser lo que se guarda;
- el hablante: uno de los que ya tiene el audio o, para una persona que la
  máquina no separó, la letra siguiente que esté libre (una a la vez);
- qué renglones cambiaron después del último análisis
  (``changed_after_analysis``): sus hallazgos ya no cuadran con el texto.

No hace: no guarda ni anota en la bitácora (``CorrectTranscript``).
"""

import unicodedata
from collections.abc import Sequence
from datetime import datetime

from app.domain.access import AuthUser
from app.domain.audios import Audio, AudioStatus
from app.domain.errors import ConflictError, InvalidRequestError, NotFoundError
from app.domain.transcription import Segment, speaker_label

# Un renglón corregido es una frase o dos; 2,000 letras sobran y cortan un
# pegado por error de toda una transcripción (diseño F7, parte 2).
MAX_SEGMENT_CHARS = 2000
# Pero la máquina puede escribir renglones mucho más largos: OpenAI sin
# hablantes arma uno por ventana de 10 minutos (miles de letras) y
# ElevenLabs junta un monólogo entero. Esos se pueden corregir con lo que ya
# miden más este margen: varias palabras que la máquina se comió, sin abrir
# la puerta a pegar otra transcripción.
SEGMENT_GROWTH_CHARS = 500
# Lo que se vuelve espacio: saltos de línea (también los de Unicode) y el tabulador.
_TO_SPACE = str.maketrans(dict.fromkeys("\n\r\t\v\f\x85  ", " "))
# Las categorías Unicode «Otro» (C): control (Cc), formato (Cf: U+202E
# invierte el texto en pantalla, U+200B no se ve), surrogado suelto (Cs: no
# se puede guardar en UTF-8 y la base fallaría), uso privado (Co) y sin
# asignar (Cn). Ninguna hace falta para escribir lo que se dijo.
_INVISIBLE = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})


class AudioBusyError(ConflictError):
    """El audio no está listo (en cola, transcribiendo…) o espera volver a transcribirse."""

    code = "audio_busy"


class SegmentNotFoundError(NotFoundError):
    """El audio no tiene ese renglón."""

    code = "segment_not_found"


class SegmentChangedError(ConflictError):
    """Alguien más cambió el renglón mientras se corregía (choque optimista).

    ``details`` trae ``current_text`` y ``current_speaker``: lo que dice ahora.
    """

    code = "segment_changed"


class InvalidSegmentTextError(InvalidRequestError):
    """El texto corregido está vacío, es muy largo o trae caracteres invisibles."""

    code = "invalid_segment_text"


class InvalidSpeakerError(InvalidRequestError):
    """El hablante no es de este audio ni la letra siguiente libre.

    ``details["allowed"]`` lista los que se aceptan.
    """

    code = "invalid_speaker"


class EmptySegmentEditError(InvalidRequestError):
    """La corrección no trae ni el texto ni el hablante."""

    code = "empty_segment_edit"


def max_segment_chars(machine_text: str) -> int:
    """Lo más largo que puede quedar un renglón corregido.

    Args:
        machine_text: Lo que escribió la máquina en ese renglón (el original,
            no lo corregido: así corregir varias veces no lo hace crecer).

    Returns:
        ``MAX_SEGMENT_CHARS`` o, si el renglón de la máquina ya era más
        largo, su largo más ``SEGMENT_GROWTH_CHARS``.

    Example:
        >>> max_segment_chars("Ya.")
        2000
        >>> max_segment_chars("x" * 8000)
        8500
    """
    return max(MAX_SEGMENT_CHARS, len(machine_text) + SEGMENT_GROWTH_CHARS)


def clean_segment_text(raw: str, max_chars: int = MAX_SEGMENT_CHARS) -> str:
    """El texto corregido como se guarda.

    Args:
        raw: Lo que escribió la persona.
        max_chars: Su tope (``max_segment_chars`` del renglón).

    Returns:
        El texto sin espacios en los extremos y con los saltos de línea
        vueltos espacio.

    Raises:
        InvalidSegmentTextError: Si queda vacío, pasa de ``max_chars``
            o trae un carácter invisible (control, formato, surrogado suelto…).

    Example:
        >>> clean_segment_text("  ¿Ya llegó el pollo?  ")
        '¿Ya llegó el pollo?'
    """
    text = raw.replace("\r\n", " ").translate(_TO_SPACE).strip()
    if not text:
        msg = "El renglón no puede quedar vacío."
        raise InvalidSegmentTextError(msg, {"field": "text"})
    if len(text) > max_chars:
        msg = f"El renglón puede tener hasta {max_chars:,} letras."
        raise InvalidSegmentTextError(msg, {"field": "text", "max_chars": max_chars})
    if any(unicodedata.category(char) in _INVISIBLE for char in text):
        msg = "El renglón trae caracteres que no se pueden guardar; vuelve a escribirlo."
        raise InvalidSegmentTextError(msg, {"field": "text"})
    return text


def allowed_speakers(segments: Sequence[Segment]) -> tuple[str, ...]:
    """Los hablantes que puede llevar un renglón corregido.

    Los que ya tiene el audio, en orden de aparición, y la primera letra que
    no usa nadie (por ejemplo «C» si hay «A» y «B»): una persona que la
    máquina no separó se agrega de una en una.

    Args:
        segments: Los renglones del audio, como están ahora.

    Returns:
        Las letras aceptadas; la última es la nueva.
    """
    present = tuple(dict.fromkeys(segment.speaker for segment in segments))
    index = 0
    while speaker_label(index) in present:
        index += 1
    return (*present, speaker_label(index))


def check_speaker(raw: str, segments: Sequence[Segment]) -> str:
    """El hablante corregido como se guarda.

    Args:
        raw: La letra que eligió la persona («b» vale como «B»).
        segments: Los renglones del audio.

    Returns:
        La letra en mayúsculas.

    Raises:
        InvalidSpeakerError: Si no es de este audio ni la siguiente libre.
    """
    speaker = raw.strip().upper()
    allowed = allowed_speakers(segments)
    if speaker not in allowed:
        msg = "Elige uno de los hablantes del audio o agrega a la persona siguiente."
        raise InvalidSpeakerError(msg, {"field": "speaker", "allowed": list(allowed)})
    return speaker


def may_correct(audio: Audio, user: AuthUser) -> bool:
    """Si la persona puede corregir la transcripción de este audio (si es suyo o es superusuaria).

    Args:
        audio: El audio.
        user: Quién pide.

    Returns:
        ``True`` para la dueña y el superusuario.
    """
    return audio.user_id == user.user_id or user.is_superuser


def is_busy(audio: Audio) -> bool:
    """Si el audio no deja corregir por su etapa.

    Args:
        audio: El audio.

    Returns:
        ``True`` si no está listo o espera volver a transcribirse (sus
        renglones se van a reemplazar).
    """
    return audio.status != AudioStatus.DONE or audio.redo_pending


def can_edit(audio: Audio, user: AuthUser) -> bool:
    """Si la pantalla muestra el lápiz habilitado: puede corregir y el audio lo deja.

    Args:
        audio: El audio.
        user: Quién lo ve.

    Returns:
        ``True`` si es suyo (o es superusuario) y el audio está listo.
    """
    return may_correct(audio, user) and not is_busy(audio)


def changed_after_analysis(
    segments: Sequence[Segment], analyzed_at: datetime | None
) -> frozenset[int]:
    """Los renglones que cambiaron después del análisis que se muestra.

    Sus hallazgos y las citas de la IA son del texto de antes: sus letras ya
    no cuadran con el texto de ahora (y la palabra tal vez ya no está). La
    pantalla y los reportes no los marcan hasta que el análisis se rehaga;
    si el análisis rehecho falla, siguen sin marcarse.

    Args:
        segments: Los renglones como están ahora.
        analyzed_at: Cuándo se hizo el análisis (``None``: todavía no).

    Returns:
        Sus posiciones (desde 0).
    """
    return frozenset(
        position
        for position, segment in enumerate(segments)
        if segment.changed_at is not None
        and (analyzed_at is None or segment.changed_at > analyzed_at)
    )
