"""La transcripción de un audio: segmentos por hablante y cómo se compara.

Un motor (AssemblyAI, ElevenLabs, Whisper…) devuelve el texto en segmentos:
quién habla, desde qué segundo hasta cuál y qué dijo. Este módulo define esa
forma, la única que conoce el resto del sistema (especificación §7), y las
cuentas que no dependen de ningún motor:

- ``normalize_words``: el texto en palabras sin mayúsculas, acentos ni
  puntuación. La usan la comparación de motores (F2) y la búsqueda de
  palabras clave (F4), para que «Cocaína», «cocaina» y «COCAÍNA.» cuenten
  igual.
- ``word_error_rate``: la tasa de error por palabra (WER) contra el texto
  real, la medida estándar para comparar motores.
- ``line_clock`` y ``audio_clock``: el minuto de un renglón y la duración
  como reloj, igual que los ve la IA (el prompt del analista y el
  aterrizaje usan la misma forma).

``Doubt`` marca una palabra que el motor escribió con poca seguridad (F7):
se subraya en pantalla para revisarla en el audio, nunca se corrige sola.

Los errores de la transcripción llevan un mensaje para el analista que no
dice con qué se transcribe y, aparte, ``detail`` con lo técnico, solo para
el log (regla de Benji, 11-12/12/2026); ``shown_error`` cambia por uno
neutro el motivo que un audio guardó antes de esa regla.

``ManualEdit`` dice que una persona corrigió el renglón a mano (F7, parte 2):
quién, cuándo y lo que había escrito la máquina (las reglas de la corrección
están en ``domain/corrections.py``).

No hace: no llama a ningún motor ni lee archivos.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from app.domain.errors import DomainError, ServiceUnavailableError
from app.domain.technical_words import TECHNICAL_WORDS

# Los hablantes se nombran con letras, como en la maqueta («Hablante A»).
SPEAKER_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600


# Lo que lee el analista cuando algo sale mal al transcribir. No dice con qué
# servicio ni por qué (regla de Benji, 11-12/12/2026): eso va en ``detail``,
# que solo llega al log.
UNAVAILABLE_RETRYING = "No se pudo transcribir por ahora; se reintenta solo."
UNAVAILABLE_GAVE_UP = "El servicio de transcripción no está disponible; avisa a un superusuario."
UNREADABLE_AUDIO = "No se pudo leer el audio (¿está dañado?)."
UNTRANSCRIBABLE_AUDIO = "No se pudo transcribir este audio (¿está dañado o no tiene voz?)."
AUDIO_TOO_HEAVY = "El audio pesa demasiado para transcribirlo, aun comprimido. Córtalo en partes."
AUDIO_LONGER_THAN_SAID = "El audio dura más de lo permitido, aunque su archivo decía menos."
SPEAKERS_FAILED = "No se pudo separar a los hablantes de este audio. Avisa a un superusuario."
# Lo que se muestra en lugar de un motivo guardado antes de la regla.
UNTRANSCRIBED = "No se pudo transcribir este audio."
# Un motivo que dice con qué se transcribió: una palabra de
# ``TECHNICAL_WORDS`` (la misma lista que revisan las pruebas de la pantalla
# y de los reportes: un servicio, un modelo, «IA», «motor», tokens o dinero)
# o una variable de configuración en mayúsculas con guion bajo
# («OPENAI_API_KEY», «AUDIO_MAX_MINUTES»).
_SETTING_NAME = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b")


def shown_error(message: str) -> str:
    """El motivo de una falla como lo lee el analista.

    Los audios que fallaron antes de la regla de Benji (11-12/12/2026)
    guardaron un motivo que dice con qué se transcribió («OpenAI rechazó la
    llave (OPENAI_API_KEY).»). No se reescriben en la base: al mostrarse,
    uno así se cambia por ``UNTRANSCRIBED``. Los de ahora ya son neutros y
    pasan igual.

    Args:
        message: El motivo guardado (vacío si no falló).

    Returns:
        El mismo motivo, o ``UNTRANSCRIBED`` si dice con qué se hizo.
    """
    if TECHNICAL_WORDS.search(message) or _SETTING_NAME.search(message):
        return UNTRANSCRIBED
    return message


class TranscriptionFailedError(DomainError):
    """El motor recibió el audio pero no pudo transcribirlo (audio dañado, sin voz…).

    Attributes:
        detail: Lo técnico (qué motor y qué respondió), solo para el log;
            nunca el texto transcrito ni el nombre del archivo.
    """

    code = "transcription_failed"

    def __init__(self, message: str, *, detail: str = "") -> None:
        """Arma el error.

        Args:
            message: Lo que lee el analista, sin decir con qué se transcribe
                (una de las frases de arriba).
            detail: Lo técnico, para el log.
        """
        super().__init__(message)
        self.detail = detail


class TranscriberUnavailableError(ServiceUnavailableError):
    """El motor no respondió, rechazó la llave o no está instalado.

    El analista lee siempre ``UNAVAILABLE_RETRYING`` (el trabajador lo
    reintenta y, si se rinde, guarda ``UNAVAILABLE_GAVE_UP``).

    Attributes:
        detail: Qué pasó y con qué motor, solo para el log.
    """

    code = "transcriber_unavailable"

    def __init__(self, *, detail: str) -> None:
        """Arma el error.

        Args:
            detail: Lo técnico, para el log.
        """
        super().__init__(UNAVAILABLE_RETRYING)
        self.detail = detail


class TranscriberNoCreditError(TranscriberUnavailableError):
    """La cuenta del motor de pago se quedó sin saldo.

    Sin respaldo se trata igual que cualquier otra caída del motor. Con
    ``TRANSCRIBER_FALLBACK``, el audio lo transcribe el motor de respaldo
    (ADR-0015).
    """


@dataclass(frozen=True, slots=True)
class Doubt:
    """Una palabra que el motor escribió con poca seguridad (F7).

    Attributes:
        start: Letra donde empieza dentro del texto de su segmento (como ``str``
            de Python: puntos de código, igual que los hallazgos).
        end: Letra donde termina (sin incluirla).
        probability: Qué tan seguro estaba el motor, de 0 a 1.
    """

    start: int
    end: int
    probability: float


@dataclass(frozen=True, slots=True)
class ManualEdit:
    """La corrección a mano de un renglón (F7, parte 2; ADR-0008).

    Attributes:
        editor_id: Quién hizo la última corrección.
        editor_name: Su nombre para mostrar (vacío si no se pidió).
        edited_at: Cuándo (UTC).
        original_text: Lo que escribió la máquina antes de la primera corrección.
        original_speaker: El hablante que puso la máquina.
    """

    editor_id: int
    editor_name: str
    edited_at: datetime
    original_text: str
    original_speaker: str


@dataclass(frozen=True, slots=True)
class Segment:
    """Un tramo del audio dicho por una persona.

    Attributes:
        speaker: Letra del hablante («A», «B»…), en el orden en que aparece.
        start: Segundo en que empieza.
        end: Segundo en que termina.
        text: Lo que dijo: lo que escribió el motor o, si una persona lo
            corrigió, lo corregido (siempre lo vigente).
        doubts: Las palabras de ``text`` que el motor escribió con poca
            seguridad (F7); vacío si el motor no lo dice o si se corrigió.
        edit: La corrección a mano, si la hubo (F7, parte 2).
        changed_at: La última vez que una persona cambió su texto o su
            hablante (al corregir, restaurar, unir o separar); ``None`` si
            nunca. Si es posterior al análisis, sus hallazgos son de un texto
            que ya no está.
        joins: Las uniones a mano que lleva (F8, ADR-0009), de la primera a
            la última; vacío si es un renglón como lo dejó la máquina.
    """

    speaker: str
    start: float
    end: float
    text: str
    doubts: tuple[Doubt, ...] = ()
    edit: ManualEdit | None = None
    changed_at: datetime | None = None
    joins: tuple["Join", ...] = ()


@dataclass(frozen=True, slots=True)
class Join:
    """Una unión a mano de dos renglones seguidos (F8, ADR-0009).

    Guarda cómo estaban los dos antes de unirlos: la transcripción es
    evidencia y «Separar» los regresa de aquí.

    Attributes:
        head: El primero, como estaba (sin sus uniones anteriores: esas
            siguen en ``Segment.joins`` del renglón unido).
        absorbed: El segundo, como estaba, con sus propias uniones si las tenía.
    """

    head: Segment
    absorbed: Segment


@dataclass(frozen=True, slots=True)
class Transcript:
    """El resultado de transcribir un audio.

    Attributes:
        segments: Los tramos, en orden de tiempo.
        language: Idioma que detectó o usó el motor («es»).
        duration_seconds: Lo que dura el audio según el motor.
        engine: Qué motor y modelo lo hizo («assemblyai/universal»).
    """

    segments: tuple[Segment, ...]
    language: str
    duration_seconds: float
    engine: str

    @property
    def text(self) -> str:
        """Todo el texto, un segmento tras otro."""
        return " ".join(segment.text.strip() for segment in self.segments if segment.text.strip())

    @property
    def speakers(self) -> tuple[str, ...]:
        """Los hablantes distintos, en el orden en que aparecen."""
        return tuple(dict.fromkeys(segment.speaker for segment in self.segments))


def speaker_label(index: int) -> str:
    """La letra del hablante número ``index`` (0 → «A»); después de la Z, «A2», «B2», etc.

    Args:
        index: Orden de aparición, desde 0.

    Returns:
        La etiqueta del hablante.
    """
    letter = SPEAKER_LABELS[index % len(SPEAKER_LABELS)]
    round_ = index // len(SPEAKER_LABELS)
    return letter if round_ == 0 else f"{letter}{round_ + 1}"


def relabel_speakers(raw: list[str]) -> list[str]:
    """Cambia los nombres del motor («speaker_0», «B») por letras en orden de aparición.

    Así todos los motores se ven igual: el primero que habla es «A».

    Args:
        raw: El hablante de cada segmento, como lo nombró el motor.

    Returns:
        La letra de cada segmento, en el mismo orden.
    """
    seen: dict[str, str] = {}
    for name in raw:
        if name not in seen:
            seen[name] = speaker_label(len(seen))
    return [seen[name] for name in raw]


def audio_clock(seconds: float, *, pad_minutes: bool = True) -> str:
    """Un segundo del audio (o una duración) como reloj, en segundos completos.

    Args:
        seconds: Los segundos; uno negativo cuenta como 0.
        pad_minutes: Si los minutos llevan dos cifras («00:37») o no («0:37»).

    Returns:
        «mm:ss» (o «m:ss» sin ``pad_minutes``), y «h:mm:ss» desde una hora.

    Example:
        >>> audio_clock(12.7)
        '00:12'
        >>> audio_clock(37, pad_minutes=False)
        '0:37'
        >>> audio_clock(3725)
        '1:02:05'
    """
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, _SECONDS_PER_HOUR)
    minutes, secs = divmod(rest, _SECONDS_PER_MINUTE)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}" if pad_minutes else f"{minutes}:{secs:02d}"


def line_clock(start: float) -> str:
    """La marca de un renglón, como la recibe la IA: el minuto en que empieza.

    El prompt del analista la pone entre paréntesis al inicio de cada
    renglón («[3] (00:12) B: …»), y el aterrizaje la usa para reconocer
    cuando la IA la copia como si fuera una hora dicha.

    Args:
        start: El segundo en que empieza el renglón.

    Returns:
        «00:12» (o «1:00:00» desde una hora).
    """
    return audio_clock(start)


def normalize_words(text: str) -> list[str]:
    """Las palabras del texto en minúsculas, sin acentos ni puntuación.

    La «ñ» se queda (``año`` no es ``ano``); los demás acentos y la diéresis
    se quitan, porque los motores no siempre los ponen.

    Args:
        text: Cualquier texto.

    Returns:
        Las palabras, en orden.

    Example:
        >>> normalize_words("¿Ya llegó el POLLO, güey?")
        ['ya', 'llego', 'el', 'pollo', 'guey']
    """
    words: list[str] = []
    current: list[str] = []
    for char in text.casefold():
        if char == "ñ":
            current.append(char)
            continue
        base = unicodedata.normalize("NFD", char)[0]
        if base.isalnum():
            current.append(base)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Tasa de error por palabra (WER): cambios, faltantes y sobrantes entre las palabras reales.

    Se compara con ``normalize_words``: la puntuación, las mayúsculas y los
    acentos no cuentan como error.

    Args:
        reference: El texto real (el guion del audio).
        hypothesis: Lo que escribió el motor.

    Returns:
        De 0 (perfecto) en adelante; puede pasar de 1 si el motor inventa
        mucho. Con la referencia vacía: 0 si el motor tampoco escribió nada,
        1 si sí.
    """
    ref = normalize_words(reference)
    hyp = normalize_words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    # Distancia de Levenshtein por palabras, guardando solo la fila anterior.
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i]
        for j, hyp_word in enumerate(hyp, start=1):
            cost = 0 if ref_word == hyp_word else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1] / len(ref)


def phrase_found(phrase: str, text: str) -> bool:
    """Si la frase aparece completa, palabra por palabra, en el texto (sin acentos ni mayúsculas).

    Args:
        phrase: La palabra o frase buscada («el pollo»).
        text: Donde se busca.

    Returns:
        ``True`` si aparece; una frase vacía nunca aparece.
    """
    needle = normalize_words(phrase)
    haystack = normalize_words(text)
    if not needle:
        return False
    size = len(needle)
    return any(haystack[i : i + size] == needle for i in range(len(haystack) - size + 1))
