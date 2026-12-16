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
  (``changed_after_analysis``): sus hallazgos ya no cuadran con el texto;
- «Unir letras» (ADR-0008, apartado «Unir letras»): todos los renglones de
  una letra pasan a otra de un jalón (``check_merge``, ``lines_of``), como
  una corrección a mano de cada uno (``reassign``); «Separar» la regresa
  (``check_split``, ``split_lines``); y qué letras quedaron unidas
  (``merged_speakers``), lo que dicen la pantalla y los reportes. Las letras
  no se vuelven a nombrar: el analista compara con reportes ya entregados.
- el nombre de un participante (16/12/2026): a una letra que habla se le
  pone el nombre que diga la persona («Juan Pérez»), hasta
  ``MAX_SPEAKER_NAME_CHARS`` letras y sin caracteres invisibles
  (``clean_speaker_name``, ``check_named_letter``). La letra sigue igual:
  el nombre va junto a ella.

No hace: no guarda ni anota en la bitácora (``CorrectTranscript``).
"""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from app.domain.access import AuthUser
from app.domain.audios import Audio, AudioStatus
from app.domain.errors import ConflictError, InvalidRequestError, NotFoundError
from app.domain.transcription import ManualEdit, Segment, speaker_label

# Un renglón corregido es una frase o dos; 2,000 letras sobran y cortan un
# pegado por error de toda una transcripción (diseño F7, parte 2).
MAX_SEGMENT_CHARS = 2000
# Pero la máquina puede escribir renglones mucho más largos: OpenAI sin
# hablantes arma uno por ventana de 10 minutos (miles de letras) y
# ElevenLabs junta un monólogo entero. Esos se pueden corregir con lo que ya
# miden más este margen: varias palabras que la máquina se comió, sin abrir
# la puerta a pegar otra transcripción.
SEGMENT_GROWTH_CHARS = 500
# El nombre de un participante («Juan Pérez», «el Chuy», «Comandante de
# Tultitlán»): 60 letras caben en la tarjeta y en la tabla del reporte
# (diseño del 16/12/2026).
MAX_SPEAKER_NAME_CHARS = 60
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


class InvalidSpeakerNameError(InvalidRequestError):
    """El nombre del participante es muy largo o trae caracteres invisibles."""

    code = "invalid_speaker_name"


class SameSpeakerError(InvalidRequestError):
    """Se pidió unir una letra consigo misma."""

    code = "same_speaker"


class SpeakersChangedError(ConflictError):
    """Alguien más cambió los hablantes mientras se unían o separaban letras.

    Pasa si entre la lectura y la escritura otra persona movió un renglón de
    esa letra; no se escribe nada y la pantalla vuelve a pedir el audio.
    """

    code = "speakers_changed"


@dataclass(frozen=True, slots=True)
class MergedSpeaker:
    """Una letra de la máquina que ya no tiene renglones: se unió a mano con otra.

    Attributes:
        letter: La letra que puso la máquina («C»).
        into: Dónde quedaron sus renglones, en orden de aparición («A»; dos o
            más si después se movió alguno con el lápiz a otra letra).
        lines: Cuántos renglones le había puesto la máquina.
    """

    letter: str
    into: tuple[str, ...]
    lines: int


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


def machine_speaker(segment: Segment) -> str:
    """La letra que puso la máquina en un renglón (la de hoy si nadie lo corrigió).

    Args:
        segment: El renglón.

    Returns:
        Su letra original.
    """
    return segment.edit.original_speaker if segment.edit else segment.speaker


def present_speakers(segments: Sequence[Segment]) -> tuple[str, ...]:
    """Las letras que tienen renglones hoy, en orden de aparición.

    Args:
        segments: Los renglones del audio, como están ahora.

    Returns:
        Las letras, sin repetir.
    """
    return tuple(dict.fromkeys(segment.speaker for segment in segments))


def allowed_speakers(segments: Sequence[Segment]) -> tuple[str, ...]:
    """Los hablantes que puede llevar un renglón corregido.

    Los que ya tiene el audio, en orden de aparición, y la primera letra que
    no usa nadie (por ejemplo «C» si hay «A» y «B»): una persona que la
    máquina no separó se agrega de una en una. Después de «Unir letras», la
    letra unida es la primera libre: así un renglón que sí era de esa voz
    puede regresar a ella con el lápiz.

    Args:
        segments: Los renglones del audio, como están ahora.

    Returns:
        Las letras aceptadas; la última es la nueva.
    """
    present = present_speakers(segments)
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


def _letter(raw: str) -> str:
    """Una letra como se guarda («c » vale como «C»)."""
    return raw.strip().upper()


def check_merge(raw_from: str, raw_into: str, segments: Sequence[Segment]) -> tuple[str, str]:
    """Las dos letras de «Unir letras», revisadas.

    Args:
        raw_from: La letra que se une (sus renglones pasan a la otra).
        raw_into: La letra que se queda.
        segments: Los renglones del audio, como están ahora.

    Returns:
        ``(from, into)`` en mayúsculas.

    Raises:
        InvalidSpeakerError: Si alguna no tiene renglones hoy
            (``details["field"]`` dice cuál y ``details["allowed"]`` las que hay),
            o si la que se une la agregó el lápiz y no la máquina: su
            «Deshacer» sería «Separar» esa letra, que solo regresa los
            renglones que la máquina le puso (``details["allowed"]``: las
            que sí se pueden unir).
        SameSpeakerError: Si son la misma.
    """
    source, target = _letter(raw_from), _letter(raw_into)
    present = present_speakers(segments)
    for field, letter in (("from", source), ("into", target)):
        if letter not in present:
            msg = "Elige dos letras que tengan renglones en este audio."
            raise InvalidSpeakerError(msg, {"field": field, "allowed": list(present)})
    machine = _machine_letters(segments)
    if source not in machine:
        msg = "Esa letra se agregó a mano: pasa sus renglones con el lápiz."
        allowed = [letter for letter in present if letter in machine]
        raise InvalidSpeakerError(msg, {"field": "from", "allowed": allowed})
    if source == target:
        msg = "Elige otra letra para unir: es la misma."
        raise SameSpeakerError(msg, {"field": "into"})
    return source, target


def _machine_letters(segments: Sequence[Segment]) -> tuple[str, ...]:
    """Las letras que puso la máquina, en orden de aparición."""
    return tuple(dict.fromkeys(machine_speaker(segment) for segment in segments))


def lines_of(segments: Sequence[Segment], speaker: str) -> tuple[int, ...]:
    """Los renglones que tiene hoy una letra (los que pasan a otra al unirla).

    Args:
        segments: Los renglones del audio.
        speaker: La letra.

    Returns:
        Sus posiciones (desde 0), en orden.
    """
    return tuple(index for index, segment in enumerate(segments) if segment.speaker == speaker)


def check_split(raw: str, segments: Sequence[Segment]) -> str:
    """La letra de «Separar», revisada: una que puso la máquina en este audio.

    Args:
        raw: La letra que se separa.
        segments: Los renglones del audio.

    Returns:
        La letra en mayúsculas.

    Raises:
        InvalidSpeakerError: Si la máquina no la usó (``details["allowed"]``
            lista las que sí).
    """
    letter = _letter(raw)
    machine = _machine_letters(segments)
    if letter not in machine:
        msg = "Esa letra no es de este audio."
        raise InvalidSpeakerError(msg, {"field": "letter", "allowed": list(machine)})
    return letter


def split_lines(segments: Sequence[Segment], letter: str) -> tuple[int, ...]:
    """Los renglones que regresan a su letra al separarla.

    Son los que la máquina le puso a ``letter`` y hoy están en otra: los que
    se unieron y también los que se movieron uno a uno con el lápiz (separar
    regresa la letra como la dejó la máquina).

    Args:
        segments: Los renglones del audio.
        letter: La letra que se separa.

    Returns:
        Sus posiciones (desde 0), en orden; vacío si no hay nada que regresar.
    """
    return tuple(
        index
        for index, segment in enumerate(segments)
        if segment.edit is not None
        and segment.edit.original_speaker == letter
        and segment.speaker != letter
    )


def reassign(
    segment: Segment, speaker: str, editor_id: int, editor_name: str, when: datetime
) -> Segment:
    """Un renglón con otra letra, como lo deja «Unir letras» o «Separar».

    Es una corrección a mano del hablante: la primera vez guarda lo de la
    máquina, después no lo toca; el texto y sus palabras dudosas se quedan.
    Si el renglón queda igual que lo de la máquina (su texto original y su
    letra original), deja de contar como corregido: así unir y luego separar
    lo deja como estaba. ``PostgresAudioStore`` hace lo mismo en SQL.

    Args:
        segment: El renglón como está.
        speaker: Su letra nueva.
        editor_id: Quién lo cambia.
        editor_name: Su nombre para mostrar.
        when: Cuándo.

    Returns:
        El renglón nuevo.
    """
    machine_text = segment.edit.original_text if segment.edit else segment.text
    machine = machine_speaker(segment)
    if segment.text == machine_text and speaker == machine:
        return replace(segment, speaker=speaker, edit=None, changed_at=when)
    edit = ManualEdit(editor_id, editor_name, when, machine_text, machine)
    return replace(segment, speaker=speaker, edit=edit, changed_at=when)


def merged_speakers(segments: Sequence[Segment]) -> tuple[MergedSpeaker, ...]:
    """Las letras que quedaron unidas a mano con otra.

    Una letra está unida si la máquina la usó y hoy no tiene ningún renglón:
    una persona movió todos los suyos (con «Unir letras» o uno a uno con el
    lápiz). Si todavía le queda alguno, no se cuenta: esos cambios se ven
    renglón por renglón («Corregido a mano»).

    Args:
        segments: Los renglones del audio.

    Returns:
        Cada letra unida, en el orden en que la usó la máquina.
    """
    present = set(present_speakers(segments))
    moved: dict[str, list[str]] = {}
    for segment in segments:
        letter = machine_speaker(segment)
        if letter not in present:
            moved.setdefault(letter, []).append(segment.speaker)
    return tuple(
        MergedSpeaker(letter, tuple(dict.fromkeys(into)), len(into))
        for letter, into in moved.items()
    )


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


def clean_speaker_name(raw: str) -> str:
    """El nombre de un participante como se guarda (vacío: se le quita).

    Args:
        raw: Lo que escribió la persona.

    Returns:
        El nombre sin espacios en los extremos, con los saltos de línea y los
        espacios repetidos vueltos un espacio. Vacío si no escribió nada.

    Raises:
        InvalidSpeakerNameError: Si pasa de ``MAX_SPEAKER_NAME_CHARS`` o trae
            un carácter invisible.

    Example:
        >>> clean_speaker_name("  Juan   Pérez ")
        'Juan Pérez'
    """
    name = " ".join(raw.translate(_TO_SPACE).split())
    if len(name) > MAX_SPEAKER_NAME_CHARS:
        msg = f"El nombre puede tener hasta {MAX_SPEAKER_NAME_CHARS} letras."
        raise InvalidSpeakerNameError(msg, {"field": "name", "max_chars": MAX_SPEAKER_NAME_CHARS})
    if any(unicodedata.category(char) in _INVISIBLE for char in name):
        msg = "El nombre trae caracteres que no se pueden guardar; vuelve a escribirlo."
        raise InvalidSpeakerNameError(msg, {"field": "name"})
    return name


def check_named_letter(raw: str, segments: Sequence[Segment]) -> str:
    """La letra a la que se le pone nombre: una que tiene renglones hoy.

    Args:
        raw: La letra («b» vale como «B»).
        segments: Los renglones del audio.

    Returns:
        La letra en mayúsculas.

    Raises:
        InvalidSpeakerError: Si esa letra no habla en el audio
            (``details["allowed"]`` lista las que sí).
    """
    letter = _letter(raw)
    present = present_speakers(segments)
    if letter not in present:
        msg = "Esa letra no habla en este audio."
        raise InvalidSpeakerError(msg, {"field": "letter", "allowed": list(present)})
    return letter
