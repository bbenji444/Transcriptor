"""Motor Whisper local (faster-whisper): transcribe en la propia máquina, sin nube.

Usa ``faster-whisper`` (Whisper con CTranslate2), que corre en CPU con
pesos de 8 bits (``int8``). El modelo se baja de Hugging Face la primera vez
a ``WHISPER_DOWNLOAD_DIR`` y se queda cargado en memoria mientras viva el
proceso (cargarlo tarda segundos; transcribir, lo que dure el audio o algo
menos en un procesador rápido).

Es una dependencia opcional (``uv sync --extra whisper``): en una VM con un
motor en la nube no hace falta instalarla.

Limitación: Whisper no separa hablantes; todo sale como «Hablante A». Las
palabras del diccionario van como ``initial_prompt``, que le ayuda a
escribirlas bien.

No hace: no guarda nada ni escribe el texto en los logs.
"""

import asyncio
import io
import threading
from collections.abc import Sequence
from typing import Any

from app.application.ports.transcriber import AudioInput
from app.domain.transcription import (
    Segment,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
)

# Ancho del haz de búsqueda: 5 es el de Whisper original; más no mejora en
# español y tarda más.
_BEAM_SIZE = 5
# El prompt inicial de Whisper admite unos 220 tokens; 60 palabras clave caben.
_MAX_HINTS = 60


class WhisperLocalTranscriber:
    """``Transcriber`` con faster-whisper en CPU.

    Args:
        model: Tamaño o nombre del modelo («large-v3-turbo», «small»…).
        compute_type: Precisión de los pesos («int8» en CPU).
        language: Idioma del audio («es»).
        download_dir: Dónde se guarda el modelo; ``None``, la caché de
            Hugging Face.
        threads: Hilos de CPU; 0 deja que decida CTranslate2.
    """

    def __init__(
        self,
        model: str,
        *,
        compute_type: str,
        language: str,
        download_dir: str | None,
        threads: int = 0,
    ) -> None:
        self._model_name = model
        self._compute_type = compute_type
        self._language = language
        self._download_dir = download_dir
        self._threads = threads
        self._model: Any = None
        self._lock = threading.Lock()

    @property
    def name(self) -> str:
        """``whisper/<modelo>``."""
        return f"whisper/{self._model_name}"

    async def transcribe(self, audio: AudioInput, hints: Sequence[str] = ()) -> Transcript:
        """Transcribe en un hilo aparte, para no detener a los demás.

        Args:
            audio: El archivo.
            hints: Palabras del diccionario, como ``initial_prompt``.

        Returns:
            La transcripción (un solo hablante).

        Raises:
            TranscriptionFailedError: Si el audio no se pudo leer.
            TranscriberUnavailableError: Si faster-whisper no está instalado
                o el modelo no se pudo cargar.
        """
        return await asyncio.to_thread(self._run, audio.content, tuple(hints))

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel  # noqa: PLC0415 - dependencia opcional
                except ImportError:
                    msg = "Whisper local no está instalado (uv sync --extra whisper)."
                    raise TranscriberUnavailableError(msg) from None
                try:
                    self._model = WhisperModel(
                        self._model_name,
                        device="cpu",
                        compute_type=self._compute_type,
                        download_root=self._download_dir,
                        cpu_threads=self._threads,
                    )
                except (OSError, RuntimeError, ValueError):
                    msg = f"No se pudo cargar el modelo de Whisper «{self._model_name}»."
                    raise TranscriberUnavailableError(msg) from None
            return self._model

    def _run(self, content: bytes, hints: tuple[str, ...]) -> Transcript:
        model = self._load()
        prompt = ", ".join(hints[:_MAX_HINTS]) or None
        try:
            pieces, info = model.transcribe(
                io.BytesIO(content),
                language=self._language,
                beam_size=_BEAM_SIZE,
                vad_filter=True,
                initial_prompt=prompt,
            )
            segments = tuple(
                Segment("A", float(piece.start), float(piece.end), str(piece.text).strip())
                for piece in pieces
                if str(piece.text).strip()
            )
        except (OSError, RuntimeError, ValueError):
            msg = "Whisper no pudo leer este audio (¿está dañado?)."
            raise TranscriptionFailedError(msg) from None
        return Transcript(
            segments=segments,
            language=str(getattr(info, "language", self._language) or self._language),
            duration_seconds=float(getattr(info, "duration", 0.0) or 0.0),
            engine=self.name,
        )
