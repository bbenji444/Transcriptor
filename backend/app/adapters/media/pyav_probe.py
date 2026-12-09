"""Mide cuánto dura un audio con PyAV (las bibliotecas de FFmpeg).

La duración la mide el servidor, no la pantalla (ADR-0005): con ella se
cobran los créditos y se revisa el tope de minutos. PyAV lee cualquier
formato que conozca FFmpeg (WAV, MP3, M4A, OGG/OPUS de WhatsApp, AMR,
WebM…) sin decodificar el sonido: le basta con el encabezado o, si el
archivo no lo trae (algunos WebM grabados en el navegador), con sumar lo
que dura cada paquete.

PyAV ya venía con faster-whisper; desde la F3 es dependencia del backend
(licencia BSD).

No hace: no convierte ni guarda el audio.
"""

import asyncio
import io
from fractions import Fraction

import av
import av.error

from app.domain.audios import UnsupportedAudioError

# PyAV da la duración del contenedor en microsegundos (AV_TIME_BASE).
_MICROSECONDS = 1_000_000
_NOT_AUDIO = "Ese archivo no se pudo leer como audio (¿está dañado o es otro tipo de archivo?)."


class PyAvProbe:
    """``AudioProbe`` con PyAV."""

    async def duration_seconds(self, content: bytes) -> float:
        """Lo que dura el audio, en segundos.

        Args:
            content: Los bytes del archivo.

        Returns:
            La duración.

        Raises:
            UnsupportedAudioError: Si no es un audio que FFmpeg pueda leer.
        """
        return await asyncio.to_thread(_measure, content)


def _measure(content: bytes) -> float:
    try:
        with av.open(io.BytesIO(content), mode="r") as container:
            if not container.streams.audio:
                raise UnsupportedAudioError(_NOT_AUDIO)
            if container.duration:
                return float(container.duration) / _MICROSECONDS
            stream = container.streams.audio[0]
            total = Fraction(0)
            for packet in container.demux(stream):
                if packet.duration and packet.time_base:
                    total += packet.duration * packet.time_base
            return float(total)
    except (av.error.FFmpegError, OSError, ValueError, IndexError):
        raise UnsupportedAudioError(_NOT_AUDIO) from None
