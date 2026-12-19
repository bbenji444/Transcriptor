"""Los audios que sube el analista: formatos, límites, estados y reintentos (F3).

Un audio pasa por estas etapas (``audios.status``)::

    en cola → transcribiendo → separando hablantes → analizando → listo
                     ↘ falló (se puede volver a intentar)

«Separando hablantes» (F7) solo aparece con un motor que separa a los
hablantes en un paso aparte, cuando ya tiene el texto (OpenAI híbrido); los
demás pasan directo de transcribiendo a analizando.

Volver a transcribir (F7): listo → en cola; si falla, regresa a listo con el
texto de antes.

Aquí viven las reglas que no dependen de la base, del disco ni de HTTP:

- qué archivos se aceptan (por extensión y tipo) y cómo se limpia su nombre;
- los límites de tamaño y duración (ADR-0004);
- cuándo se borra el archivo (90 días) y cuándo se reintenta un motor que no
  respondió (con espera creciente, CLAUDE.md §6.1);
- la forma de un audio, su transcripción y su análisis como los ve la
  pantalla (el análisis se calcula en ``domain/analysis.py``, F4).

No hace: no guarda, no cifra ni transcribe (repositorio, ``AudioVault`` y el
trabajador).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

from app.domain.analysis import AudioAnalysis, InterestLabel, TopicResult
from app.domain.errors import ConflictError, ForbiddenError, InvalidRequestError, NotFoundError
from app.domain.transcription import Segment


class AudioStatus(StrEnum):
    """En qué etapa va el audio."""

    QUEUED = "queued"
    TRANSCRIBING = "transcribing"
    DIARIZING = "diarizing"
    ANALYZING = "analyzing"
    DONE = "done"
    FAILED = "failed"


# Los que todavía no terminan: cuentan para apartar créditos (ADR-0005) y se
# muestran en «En proceso».
ACTIVE_STATUSES = frozenset(
    {
        AudioStatus.QUEUED,
        AudioStatus.TRANSCRIBING,
        AudioStatus.DIARIZING,
        AudioStatus.ANALYZING,
    }
)

# Formatos que se aceptan: lo que graba un celular, WhatsApp, una grabadora o
# un sistema de intervención. La extensión manda; el tipo que dice el
# navegador solo se usa si coincide (los navegadores no se ponen de acuerdo).
AUDIO_TYPES: dict[str, str] = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "opus": "audio/ogg",
    "oga": "audio/ogg",
    "flac": "audio/flac",
    "webm": "audio/webm",
    "amr": "audio/amr",
    "3gp": "audio/3gpp",
}
# El nombre se ve en una línea de la lista; 200 caracteres sobran.
MAX_NAME_CHARS = 200
# Un nombre que se queda vacío al limpiarlo.
DEFAULT_NAME = "audio"
# Lo que no puede ir en un nombre: separadores de carpetas y caracteres de
# control (el nombre nunca se usa como ruta, pero se muestra y se imprime).
_UNSAFE = re.compile(r"[\x00-\x1f\x7f]")
# Intentos con un motor que no respondió (caído, sin red, límite de uso)
# antes de dar el audio por fallido.
MAX_ATTEMPTS = 3
# Primera espera antes de reintentar; se duplica en cada intento (30 s,
# 60 s): da tiempo a que un servicio se recupere sin dejar la cola parada.
RETRY_BASE_SECONDS = 30
_BYTES_PER_MB = 1024 * 1024
# Lo que lee el analista si el archivo cifrado ya no se abre (cambió la
# llave o se alteró): no nombra la configuración ni el cifrado (regla de
# Benji, 11-12/12/2026); eso va en ``AudioFileGoneError.detail``.
AUDIO_FILE_UNREADABLE = "No se pudo abrir el archivo del audio; avisa a un superusuario."
_SECONDS_PER_MINUTE = 60


class AudioNotFoundError(NotFoundError):
    """El audio no existe o la persona no puede verlo (responde 404)."""

    code = "audio_not_found"


class UnsupportedAudioError(InvalidRequestError):
    """El archivo no es un audio que se acepte."""

    code = "unsupported_audio"


class AudioTooLargeError(InvalidRequestError):
    """El archivo pesa más de lo permitido."""

    code = "audio_too_large"


class AudioTooLongError(InvalidRequestError):
    """El audio dura más de lo permitido."""

    code = "audio_too_long"


class AudioNotRetryableError(ConflictError):
    """Solo se vuelve a intentar un audio que falló."""

    code = "audio_not_retryable"


class AudioForbiddenError(ForbiddenError):
    """La persona ve el audio (carpeta compartida o superusuario) pero no es suyo."""

    code = "audio_forbidden"


class AudioFileGoneError(ConflictError):
    """El archivo ya se borró (pasaron los días de guarda), nunca se guardó o no se abre.

    Attributes:
        detail: Lo técnico (por qué no se abrió), solo para el log; la API
            devuelve el mensaje y ``details``, nunca esto.
    """

    code = "audio_file_gone"

    def __init__(self, message: str, *, detail: str = "") -> None:
        """Arma el error.

        Args:
            message: Lo que lee el analista, sin decir cómo se guarda.
            detail: Lo técnico, para el log.
        """
        super().__init__(message)
        self.detail = detail


class AudioNotAnalyzableError(ConflictError):
    """Solo se vuelve a analizar un audio ya transcrito (F4)."""

    code = "audio_not_analyzable"


class AudioNotRetranscribableError(ConflictError):
    """Solo se vuelve a transcribir un audio ya transcrito y con su archivo."""

    code = "audio_not_retranscribable"


@dataclass(frozen=True, slots=True)
class AudioLimits:
    """Lo máximo que se acepta (``AUDIO_MAX_MB``, ``AUDIO_MAX_MINUTES``).

    Attributes:
        max_bytes: Tamaño máximo del archivo.
        max_seconds: Duración máxima.
    """

    max_bytes: int
    max_seconds: float

    @classmethod
    def of(cls, max_mb: int, max_minutes: int) -> "AudioLimits":
        """Los límites a partir de megabytes y minutos.

        Args:
            max_mb: Megabytes.
            max_minutes: Minutos.

        Returns:
            Los límites en bytes y segundos.
        """
        return cls(max_mb * _BYTES_PER_MB, float(max_minutes * _SECONDS_PER_MINUTE))

    def check_size(self, size_bytes: int) -> None:
        """Corta si el archivo pesa de más o está vacío.

        Args:
            size_bytes: Lo que pesa.

        Raises:
            AudioTooLargeError: Si pasa del máximo.
            UnsupportedAudioError: Si está vacío.
        """
        if size_bytes <= 0:
            msg = "El archivo está vacío."
            raise UnsupportedAudioError(msg)
        if size_bytes > self.max_bytes:
            max_mb = self.max_bytes // _BYTES_PER_MB
            msg = f"El audio pesa más de {max_mb} MB. Recórtalo o conviértelo a MP3 u OPUS."
            raise AudioTooLargeError(msg, {"max_mb": max_mb})

    def check_duration(self, seconds: float) -> None:
        """Corta si el audio dura de más o no tiene sonido.

        Args:
            seconds: Lo que dura.

        Raises:
            AudioTooLongError: Si pasa del máximo.
            UnsupportedAudioError: Si dura 0 segundos.
        """
        if seconds <= 0:
            msg = "El audio no tiene sonido o no se pudo leer su duración."
            raise UnsupportedAudioError(msg)
        if seconds > self.max_seconds:
            max_minutes = int(self.max_seconds // _SECONDS_PER_MINUTE)
            msg = f"El audio dura más de {max_minutes} minutos. Córtalo en partes."
            raise AudioTooLongError(msg, {"max_minutes": max_minutes})


def clean_name(raw: str) -> str:
    """El nombre del archivo como se guarda y se muestra.

    Quita la carpeta (algunos navegadores mandan la ruta completa), los
    caracteres de control y los espacios de sobra.

    Args:
        raw: El nombre como llegó.

    Returns:
        El nombre limpio, de hasta ``MAX_NAME_CHARS`` caracteres.

    Example:
        >>> clean_name("grabaciones/llamada  1.mp3")
        'llamada 1.mp3'
    """
    base = re.split(r"[\\/]", raw)[-1]
    name = " ".join(_UNSAFE.sub(" ", base).split())
    return name[:MAX_NAME_CHARS] or DEFAULT_NAME


def audio_type(name: str) -> str:
    """El tipo (MIME) con que se guarda y se reproduce el audio.

    Args:
        name: El nombre del archivo (con su extensión).

    Returns:
        El tipo, por ejemplo ``audio/mpeg``.

    Raises:
        UnsupportedAudioError: Si la extensión no es de un audio aceptado.
    """
    extension = name.rsplit(".", 1)[-1].casefold() if "." in name else ""
    if extension not in AUDIO_TYPES:
        accepted = ", ".join(sorted({e.upper() for e in AUDIO_TYPES}))
        msg = f"Ese archivo no es un audio que se pueda transcribir. Se aceptan: {accepted}."
        raise UnsupportedAudioError(msg, {"extension": extension})
    return AUDIO_TYPES[extension]


def purge_after(uploaded_at: datetime, retention_days: int) -> datetime:
    """Cuándo se borra el archivo del audio (el texto se queda, ADR-0004).

    Args:
        uploaded_at: Cuándo se subió.
        retention_days: Días de guarda (``AUDIO_RETENTION_DAYS``).

    Returns:
        El instante a partir del cual se borra.
    """
    return uploaded_at + timedelta(days=retention_days)


def retry_delay(attempt: int) -> timedelta:
    """Cuánto esperar antes de volver a intentar con el motor.

    Args:
        attempt: El intento que acaba de fallar (1, 2…).

    Returns:
        La espera: 30 s, 60 s, 120 s…
    """
    return timedelta(seconds=RETRY_BASE_SECONDS * 2 ** max(0, attempt - 1))


@dataclass(frozen=True, slots=True)
class Audio:
    """Un audio como lo ve la pantalla.

    Attributes:
        id: Su número.
        user_id: De quién es.
        owner_name: Nombre de quien lo subió (para la lista del equipo).
        case_id: La carpeta donde está, si está en una.
        name: Nombre del archivo.
        mime_type: Tipo de audio.
        size_bytes: Lo que pesa.
        duration_seconds: Lo que dura.
        status: La etapa.
        cost: Los créditos que cuesta (se cobran al terminar, ADR-0005).
        engine: El motor que lo transcribió («whisper/large-v3-turbo»).
        language: Idioma del texto.
        speakers: Cuántas personas hablan.
        error: Por qué falló, en español.
        attempts: Intentos con el motor.
        created_at: Cuándo se subió.
        finished_at: Cuándo terminó (bien o mal).
        purge_at: Cuándo se borra el archivo.
        file_deleted_at: Cuándo se borró el archivo (ya no se puede escuchar).
        interest_level: Nivel de interés de 0 a 100 (``None``: sin analizar).
        interest_label: El nivel en palabras (``None``: sin analizar).
        topics: Los temas que salieron, del más alto al más bajo.
        finding_count: Cuántas palabras del diccionario salieron.
        analysis_requested: Si alguien pidió «Volver a analizar» y aún no se hace.
        subject: El título del tema de la conversación según la IA (vacío sin IA, F7).
        category: El código de la categoría de la IA (``None`` sin IA, F7).
        ai_level: El código de la valoración de la IA (``None`` sin IA, F7).
        redo_pending: Si alguien pidió volver a transcribirlo y todavía no
            termina (F7).
        speaker_names: El nombre que la persona le puso a cada letra
            («A» → «Juan Pérez»); solo las que tienen nombre (F7, 16/12/2026).
    """

    id: int
    user_id: int
    owner_name: str
    case_id: int | None
    name: str
    mime_type: str
    size_bytes: int
    duration_seconds: float
    status: AudioStatus
    cost: int
    engine: str
    language: str
    speakers: int
    error: str
    attempts: int
    created_at: datetime
    finished_at: datetime | None
    purge_at: datetime
    file_deleted_at: datetime | None
    interest_level: int | None = None
    interest_label: InterestLabel | None = None
    topics: tuple[TopicResult, ...] = ()
    finding_count: int = 0
    analysis_requested: bool = False
    subject: str = ""
    category: str | None = None
    ai_level: str | None = None
    redo_pending: bool = False
    speaker_names: Mapping[str, str] = field(default_factory=dict)

    @property
    def playable(self) -> bool:
        """Si todavía se puede escuchar (no se ha borrado el archivo)."""
        return self.file_deleted_at is None


@dataclass(frozen=True, slots=True)
class AudioDetail:
    """Un audio con su transcripción y, si ya se analizó, su análisis."""

    audio: Audio
    segments: tuple[Segment, ...]
    analysis: AudioAnalysis | None = None

    @property
    def edited_segments(self) -> int:
        """Cuántos renglones se corrigieron a mano (F7; se pierden al volver a transcribir)."""
        return sum(1 for segment in self.segments if segment.edit is not None)

    @property
    def joined_segments(self) -> int:
        """Cuántos renglones llevan una unión a mano (F8; se pierden al volver a transcribir)."""
        return sum(1 for segment in self.segments if segment.joins)


@dataclass(frozen=True, slots=True)
class NewAudio:
    """Lo que se guarda al subir un audio (antes de tener id).

    Attributes:
        user_id: Quién lo sube.
        case_id: En qué carpeta va, si en alguna.
        name: Nombre limpio.
        mime_type: Tipo.
        size_bytes: Lo que pesa.
        duration_seconds: Lo que dura (medido en el servidor).
        sha256: Huella del archivo.
        cost: Lo que costará, con el precio de hoy.
        purge_at: Cuándo se borra el archivo.
    """

    user_id: int
    case_id: int | None
    name: str
    mime_type: str
    size_bytes: int
    duration_seconds: float
    sha256: str
    cost: int
    purge_at: datetime


@dataclass(frozen=True, slots=True)
class AudioJob:
    """Un audio que el trabajador tomó de la cola.

    Attributes:
        id: El audio.
        user_id: Su dueño (para el cobro y los avisos).
        is_superuser: Si el dueño es superusuario (no se le cobra).
        mime_type: Tipo, para el motor.
        storage_key: Nombre del archivo cifrado.
        cost: Lo que se cobra si sale bien.
        attempts: Intentos, contando este.
        redo: Si esta pasada es «volver a transcribir» (F7): si falla, el
            audio regresa a listo con su texto de antes.
        chargeable: Si se cobra al terminar (F7: no, cuando un superusuario
            pidió volver a transcribir un audio ajeno).
    """

    id: int
    user_id: int
    is_superuser: bool
    mime_type: str
    storage_key: str
    cost: int
    attempts: int
    redo: bool = False
    chargeable: bool = True


@dataclass(frozen=True, slots=True)
class AnalysisJob:
    """Un audio ya transcrito que alguien pidió volver a analizar (F4).

    Attributes:
        id: El audio.
        user_id: Su dueño (sus claves personales cuentan).
        language: Idioma del texto.
    """

    id: int
    user_id: int
    language: str
