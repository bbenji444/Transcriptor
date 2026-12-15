"""Motor de prueba: contesta con transcripciones guardadas, sin salir de la máquina.

Sirve en las pruebas, en desarrollo sin llaves de la nube y en la
comparación de motores como «respuesta perfecta». Busca en su carpeta un
``<huella>.json`` con la huella SHA-256 del audio: así cada audio sintético
de ``make audios-sinteticos`` tiene su texto exacto. Un audio que no conoce
recibe un texto que dice claramente que es una simulación.

Formato del JSON (el mismo de ``Transcript``)::

    {"language": "es", "duration_seconds": 12.5,
     "segments": [{"speaker": "A", "start": 0.0, "end": 2.4, "text": "…"}]}

No hace: no escucha el audio.
"""

import asyncio
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from app.application.ports.transcriber import AudioInput, StageCallback
from app.domain.transcription import Segment, Transcript, TranscriptionFailedError

ENGINE = "fixture"
# Lo que dice un audio que el motor de prueba no conoce: que nadie lo
# confunda con una transcripción de verdad.
SIMULATED_TEXT = (
    "Transcripción simulada: el motor de prueba no escucha el audio. "
    "Para transcribir de verdad, pon TRANSCRIBER=whisper_local, assemblyai o "
    "elevenlabs en el .env."
)


def fingerprint(content: bytes) -> str:
    """La huella SHA-256 del audio, en hexadecimal (el nombre de su JSON)."""
    return hashlib.sha256(content).hexdigest()


class FixtureTranscriber:
    """``Transcriber`` que lee transcripciones guardadas.

    Args:
        directory: Carpeta con los ``<huella>.json``; ``None``, ninguna.
        delay_seconds: Cuánto tarda en contestar, para ver avanzar la cola
            en la pantalla (0 en las pruebas).
    """

    def __init__(self, directory: Path | None, delay_seconds: float = 0.0) -> None:
        self._directory = directory
        self._delay = delay_seconds

    @property
    def name(self) -> str:
        """Siempre ``fixture``."""
        return ENGINE

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """El texto guardado de ese audio, o la simulación.

        Args:
            audio: El archivo.
            hints: Se ignoran.
            on_diarizing: Se ignora: este motor no separa hablantes en un paso aparte.

        Returns:
            La transcripción.

        Raises:
            TranscriptionFailedError: Si el audio está vacío o su JSON está mal.
        """
        del hints, on_diarizing
        if not audio.content:
            msg = "El audio está vacío."
            raise TranscriptionFailedError(msg)
        if self._delay:
            await asyncio.sleep(self._delay)
        path = self._directory / f"{fingerprint(audio.content)}.json" if self._directory else None
        if path is None or not path.is_file():
            return Transcript(
                segments=(Segment("A", 0.0, 0.0, SIMULATED_TEXT),),
                language="es",
                duration_seconds=0.0,
                engine=ENGINE,
            )
        return _read(path)


def _read(path: Path) -> Transcript:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        segments = tuple(
            Segment(str(s["speaker"]), float(s["start"]), float(s["end"]), str(s["text"]))
            for s in data["segments"]
        )
        return Transcript(
            segments=segments,
            language=str(data.get("language", "es")),
            duration_seconds=float(data.get("duration_seconds", 0.0)),
            engine=ENGINE,
        )
    except (ValueError, KeyError, TypeError) as error:
        msg = "La transcripción guardada de este audio está mal formada."
        raise TranscriptionFailedError(msg) from error
