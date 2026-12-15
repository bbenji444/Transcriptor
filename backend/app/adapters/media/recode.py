"""Dejar un audio listo para OpenAI: leerlo, pasarlo a MP3 mono de 16 kHz y partirlo (F7).

OpenAI recibe pocos formatos y cobra todo lo que se suba aunque pase de su
tope de 25 MB (medido el 14/12/2026). Aquí se decide qué se manda (ADR-0007,
decisión A2):

- ``decode``: el audio como muestras de 16 bits, mono, a 16 kHz (lo que
  necesita una voz por teléfono), y lo que dura;
- ``prepare``: el archivo tal cual si OpenAI acepta su tipo y cabe; si no,
  ``encode_mp3`` lo pasa a MP3 mono de 16 kHz a 48 kbps (60 min = 21.6 MB);
- ``silence_cuts`` y ``slice_pcm``: partirlo en ventanas que cortan en el
  silencio más hondo, para mandar el texto de un audio largo en partes.

Sin numpy: solo PyAV (que trae su propio FFmpeg con ``libmp3lame``) y la
biblioteca estándar. Todo es lento para el ciclo de eventos: el motor lo
corre con ``asyncio.to_thread``.

No hace: no llama a nadie ni guarda archivos.
"""

import io
import math
from array import array
from dataclasses import dataclass

import av
import av.error

from app.domain.audios import AUDIO_TYPES

# Muestras por segundo: la voz telefónica no pasa de 8 kHz de banda, así que
# 16 kHz no pierde nada y es lo que usan los modelos de voz.
SPEECH_RATE = 16_000
# 48 kbps en mono: 0.36 MB por minuto, así 60 min = 21.6 MB caben en una sola
# petición de diarize (tope de 25 MB) y la voz se entiende igual.
SPEECH_BITRATE = 48_000
_BYTES_PER_SAMPLE = 2  # s16
# Ventanas de 50 ms para medir el silencio: más cortas que una sílaba.
_FRAME_SECONDS = 0.05
# El corte se busca en los últimos 30 s de cada ventana: así la ventana casi
# nunca queda corta y casi siempre hay una pausa entre frases ahí.
_SILENCE_SEARCH_SECONDS = 30.0
# Muestras por cuadro al codificar: múltiplo de los 1152 de un cuadro de MP3.
_ENCODE_CHUNK_SAMPLES = 1152 * 8
# Los tipos que OpenAI recibe tal cual (su documentación: flac, mp3, mp4, mpeg,
# mpga, m4a, ogg, wav, webm). VERIFICAR: ogg con opus adentro (lo usa WhatsApp).
OPENAI_TYPES = frozenset(
    {"audio/wav", "audio/mpeg", "audio/mp4", "audio/ogg", "audio/flac", "audio/webm"}
)
_MP3_TYPE = "audio/mpeg"
_MP3_EXTENSION = "mp3"


@dataclass(frozen=True, slots=True)
class EncodedAudio:
    """Un archivo listo para mandarse.

    Attributes:
        content: Los bytes.
        mime_type: Su tipo («audio/mpeg»).
        extension: La extensión que le toca al nombre («mp3»).
    """

    content: bytes
    mime_type: str
    extension: str


@dataclass(frozen=True, slots=True)
class DecodedAudio:
    """El audio ya leído.

    Attributes:
        pcm: Muestras de 16 bits con signo, mono, a ``SPEECH_RATE``.
        duration_seconds: Lo que dura.
    """

    pcm: bytes
    duration_seconds: float


def _duration(pcm: bytes) -> float:
    return len(pcm) / _BYTES_PER_SAMPLE / SPEECH_RATE


class AudioTooLongError(ValueError):
    """El audio dura más que el tope que se pidió al leerlo."""


@dataclass(slots=True)
class _Samples:
    """Las muestras leídas hasta ahora, con un tope opcional en bytes."""

    limit: int | None
    chunks: list[bytes]
    size: int = 0

    def add(self, frames: list[av.AudioFrame]) -> None:
        for out in frames:
            chunk = bytes(out.planes[0])[: out.samples * _BYTES_PER_SAMPLE]
            self.chunks.append(chunk)
            self.size += len(chunk)
        if self.limit is not None and self.size > self.limit:
            msg = "audio más largo que el tope"
            raise AudioTooLongError(msg)


def decode(content: bytes, *, max_seconds: float | None = None) -> DecodedAudio:
    """Lee cualquier audio que conozca FFmpeg y lo deja mono a 16 kHz.

    La duración sale de las muestras, no del metadato del contenedor (que
    escribe quien sube el archivo y puede decir menos de lo que dura).

    Args:
        content: Los bytes del archivo.
        max_seconds: Si se da, deja de leer en cuanto el audio pasa de ahí:
            un archivo chico de pocos kbps puede durar horas y llenar la
            memoria con sus muestras.

    Returns:
        Las muestras y la duración.

    Raises:
        AudioTooLongError: Si dura más de ``max_seconds``.
        ValueError: Si no se pudo leer (el mensaje no lleva el nombre del archivo).
    """
    limit = (
        None if max_seconds is None else math.ceil(max_seconds * SPEECH_RATE) * _BYTES_PER_SAMPLE
    )
    try:
        with av.open(io.BytesIO(content), mode="r") as container:
            if not container.streams.audio:
                msg = "sin pista de audio"
                raise ValueError(msg)
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SPEECH_RATE)
            samples = _Samples(limit, [])
            for frame in container.decode(container.streams.audio[0]):
                samples.add(resampler.resample(frame))
            samples.add(resampler.resample(None))
    except AudioTooLongError:
        raise
    except (av.error.FFmpegError, OSError, ValueError, IndexError):
        msg = "audio ilegible"
        raise ValueError(msg) from None
    pcm = b"".join(samples.chunks)
    return DecodedAudio(pcm, _duration(pcm))


def encode_mp3(pcm: bytes) -> EncodedAudio:
    """Pasa las muestras a MP3 mono de 16 kHz a 48 kbps.

    Args:
        pcm: Muestras como las da ``decode``.

    Returns:
        El MP3.
    """
    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format="mp3") as container:
        stream = container.add_stream("libmp3lame", rate=SPEECH_RATE)
        # En av 19 la distribución de canales va en el stream (probado).
        stream.layout = "mono"
        stream.bit_rate = SPEECH_BITRATE
        step = _ENCODE_CHUNK_SAMPLES * _BYTES_PER_SAMPLE
        pts = 0
        for offset in range(0, len(pcm), step):
            chunk = pcm[offset : offset + step]
            samples = len(chunk) // _BYTES_PER_SAMPLE
            frame = av.AudioFrame(format="s16", layout="mono", samples=samples)
            frame.planes[0].update(chunk[: samples * _BYTES_PER_SAMPLE])
            frame.sample_rate = SPEECH_RATE
            frame.pts = pts
            pts += samples
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return EncodedAudio(buffer.getvalue(), _MP3_TYPE, _MP3_EXTENSION)


def prepare(
    content: bytes, mime_type: str, decoded: DecodedAudio, *, max_bytes: int
) -> EncodedAudio:
    """Lo que se manda a OpenAI: el archivo tal cual o recodificado a MP3.

    Args:
        content: El archivo original.
        mime_type: Su tipo.
        decoded: El mismo audio ya leído (``decode``).
        max_bytes: Lo más que puede pesar lo que se manda.

    Returns:
        El archivo, con su tipo y extensión.

    Raises:
        ValueError: Si aun en MP3 pasa de ``max_bytes`` (no pasa con 60 minutos).
    """
    if mime_type in OPENAI_TYPES and len(content) <= max_bytes:
        extension = next(ext for ext, kind in AUDIO_TYPES.items() if kind == mime_type)
        return EncodedAudio(content, mime_type, extension)
    encoded = encode_mp3(decoded.pcm)
    if len(encoded.content) > max_bytes:
        msg = "muy grande"
        raise ValueError(msg)
    return encoded


def _rms(pcm: bytes, first: int, count: int) -> float:
    """La energía de ``count`` muestras desde la muestra ``first``."""
    chunk = array("h", pcm[first * _BYTES_PER_SAMPLE : (first + count) * _BYTES_PER_SAMPLE])
    return math.sqrt(sum(value * value for value in chunk) / max(1, len(chunk)))


def _quietest(pcm: bytes, start: float, end: float) -> float:
    """El segundo a la mitad del cuadro de 50 ms más callado entre ``start`` y ``end``.

    Con empate gana el último: así la ventana queda lo más larga posible.
    """
    frame = int(SPEECH_RATE * _FRAME_SECONDS)
    first = int(start * SPEECH_RATE)
    last = int(end * SPEECH_RATE) - frame
    best_at, best = first, math.inf
    for position in range(first, max(first, last) + 1, frame):
        energy = _rms(pcm, position, frame)
        if energy <= best:
            best_at, best = position, energy
    return (best_at + frame / 2) / SPEECH_RATE


def silence_cuts(pcm: bytes, max_seconds: float) -> list[tuple[float, float]]:
    """Ventanas de hasta ``max_seconds`` que cortan en el silencio más hondo.

    Cada corte se busca en los últimos ``_SILENCE_SEARCH_SECONDS`` de su
    ventana, para no partir una palabra a la mitad.

    Args:
        pcm: Muestras como las da ``decode``.
        max_seconds: Lo más que dura una ventana.

    Returns:
        Pares (inicio, fin) en segundos, seguidos y sin huecos.
    """
    duration = _duration(pcm)
    if duration <= max_seconds:
        return [(0.0, duration)]
    windows: list[tuple[float, float]] = []
    start = 0.0
    while duration - start > max_seconds:
        limit = start + max_seconds
        # El corte cae a la mitad de un cuadro que empieza en ``start`` o
        # después: la ventana siempre avanza.
        cut = _quietest(pcm, max(start, limit - _SILENCE_SEARCH_SECONDS), limit)
        windows.append((start, cut))
        start = cut
    windows.append((start, duration))
    return windows


def slice_pcm(pcm: bytes, start: float, end: float) -> bytes:
    """Las muestras entre dos segundos.

    Args:
        pcm: Muestras como las da ``decode``.
        start: Segundo de inicio.
        end: Segundo de fin (sin incluirlo).

    Returns:
        Ese pedazo.
    """
    first = int(start * SPEECH_RATE) * _BYTES_PER_SAMPLE
    last = int(end * SPEECH_RATE) * _BYTES_PER_SAMPLE
    return pcm[first:last]
