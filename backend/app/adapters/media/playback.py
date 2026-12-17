"""Dejar un audio listo para el reproductor del navegador (16/12/2026).

Benji abrió una llamada en «Transcribir» y el reproductor dijo «No se pudo
cargar el audio para escucharlo». El archivo era un WAV de telefonía con
GSM 6.10 adentro (formato 49 en su encabezado): el texto salió bien, pero
los navegadores solo tocan WAV con muestras PCM o de punto flotante. Lo
mismo pasa con AMR y 3GP (notas de voz de teléfonos viejos).

Aquí se decide qué se manda al reproductor:

- un WAV con PCM o punto flotante, y los demás tipos que el navegador toca
  (MP3, M4A, AAC, OGG/OPUS, FLAC, WebM), van tal cual;
- un WAV con otro códec, AMR y 3GP se pasan a MP3 mono de 16 kHz con
  ``recode`` (lo mismo que se manda a OpenAI): 0.36 MB por minuto.

El reproductor pide el archivo por pedazos (cada salto es otra petición),
así que lo convertido se guarda en memoria, por la huella del original,
para los últimos ``_CACHE_ITEMS`` audios. No se escribe en disco: el
original se guarda cifrado (ADR-0004) y una copia en claro no.

No hace: no cambia el original ni decide quién puede escuchar.
"""

import hashlib
import struct
from collections import OrderedDict
from threading import Lock

from app.adapters.media.recode import decode, encode_mp3

# Los códecs de un WAV que los navegadores tocan (campo «format» del
# encabezado «fmt »): 1 = PCM, 3 = punto flotante. 0xFFFE (extensible) dice
# el suyo en los dos primeros bytes de su «SubFormat».
_WAV_PLAYABLE = frozenset({1, 3})
_WAV_EXTENSIBLE = 0xFFFE
# Dónde va cada dato en un WAV: «RIFF» (4) + tamaño (4) + «WAVE» (4), y
# después cada bloque con su nombre (4) y su tamaño (4).
_RIFF_HEADER = 12
_CHUNK_HEADER = 8
# En el bloque «fmt »: el SubFormat de un WAV extensible empieza en el byte 24.
_SUBFORMAT_OFFSET = 24
_FORMAT_FIELD = 2
# Los tipos que ningún navegador toca: siempre se convierten.
_ALWAYS_CONVERT = frozenset({"audio/amr", "audio/3gpp"})
_WAV = "audio/wav"
# Cuántos audios convertidos se guardan en memoria: el que se escucha y
# algunos más que se abren y cierran (a 0.36 MB por minuto, 8 llamadas de
# 30 minutos son ~90 MB).
_CACHE_ITEMS = 8


def _wav_format(content: bytes) -> int | None:
    """El códec de un WAV (su campo «format»), o ``None`` si no se encuentra."""
    if len(content) < _RIFF_HEADER or content[:4] != b"RIFF" or content[8:12] != b"WAVE":
        return None
    offset = _RIFF_HEADER
    while offset + _CHUNK_HEADER <= len(content):
        name = content[offset : offset + 4]
        (size,) = struct.unpack_from("<I", content, offset + 4)
        body = offset + _CHUNK_HEADER
        if name == b"fmt " and body + _FORMAT_FIELD <= len(content):
            (code,) = struct.unpack_from("<H", content, body)
            extended = body + _SUBFORMAT_OFFSET + _FORMAT_FIELD
            if code == _WAV_EXTENSIBLE and extended <= len(content):
                (code,) = struct.unpack_from("<H", content, body + _SUBFORMAT_OFFSET)
            return int(code)
        # Los bloques de tamaño impar llevan un byte de relleno.
        offset = body + size + (size % 2)
    return None


def needs_conversion(content: bytes, mime_type: str) -> bool:
    """Si el navegador no podría tocar este audio tal cual.

    Args:
        content: Los bytes del archivo original.
        mime_type: Su tipo, como se guardó al subirlo.

    Returns:
        ``True`` para AMR, 3GP y un WAV con un códec que no es PCM ni punto
        flotante (o cuyo encabezado no se entiende).
    """
    if mime_type in _ALWAYS_CONVERT:
        return True
    if mime_type != _WAV:
        return False
    return _wav_format(content) not in _WAV_PLAYABLE


class PlayableCache:
    """Lo convertido para el reproductor, en memoria, por la huella del original."""

    def __init__(self, items: int = _CACHE_ITEMS) -> None:
        self._items = items
        self._saved: OrderedDict[str, bytes] = OrderedDict()
        self._lock = Lock()

    def playable(self, content: bytes, mime_type: str) -> tuple[bytes, str]:
        """El audio en un formato que toca el navegador (lento: va en un hilo).

        Args:
            content: Los bytes del archivo original.
            mime_type: Su tipo.

        Returns:
            Los bytes y su tipo: los mismos si ya se puede tocar; si no, MP3.
            Si no se puede convertir, los mismos (el reproductor dirá que no
            pudo, como antes).
        """
        if not needs_conversion(content, mime_type):
            return content, mime_type
        key = hashlib.sha256(content).hexdigest()
        with self._lock:
            saved = self._saved.get(key)
            if saved is not None:
                self._saved.move_to_end(key)
                return saved, "audio/mpeg"
        try:
            encoded = encode_mp3(decode(content).pcm)
        except ValueError:
            return content, mime_type
        with self._lock:
            self._saved[key] = encoded.content
            self._saved.move_to_end(key)
            while len(self._saved) > self._items:
                self._saved.popitem(last=False)
        return encoded.content, encoded.mime_type
