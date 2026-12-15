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

El audio lo decodifica este adaptador con PyAV (16 kHz, mono) y le pasa
las muestras a Whisper: la lectura propia de faster-whisper 1.2.1 llama a
``av.open(..., metadata_errors=...)``, que PyAV quitó (medido el
09/12/2026 con PyAV 19).

No hace: no guarda nada ni escribe el texto en los logs.
"""

import asyncio
import io
import threading
from collections.abc import Sequence
from typing import Any

from app.application.ports.transcriber import AudioInput, StageCallback
from app.domain.transcription import (
    UNREADABLE_AUDIO,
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
# Whisper escucha a 16 kHz, en mono (frecuencia con que se entrenó).
_SAMPLE_RATE = 16_000


def decode_audio(content: bytes) -> Any:
    """Las muestras del audio como las espera Whisper: 16 kHz, mono, float32.

    Necesita PyAV y numpy (vienen con el extra «whisper»).

    Args:
        content: Los bytes del archivo, en cualquier formato que lea FFmpeg.

    Returns:
        Un arreglo de numpy con las muestras entre -1 y 1.

    Raises:
        ValueError: Si el archivo no se pudo decodificar.
    """
    import av  # noqa: PLC0415 - dependencia opcional (extra whisper)
    import av.error  # noqa: PLC0415 - dependencia opcional (extra whisper)
    import numpy as np  # noqa: PLC0415 - dependencia opcional (extra whisper)

    resampler = av.AudioResampler(format="flt", layout="mono", rate=_SAMPLE_RATE)
    chunks: list[Any] = []
    try:
        with av.open(io.BytesIO(content), mode="r") as container:
            for frame in container.decode(audio=0):
                chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(frame))
            chunks.extend(out.to_ndarray().reshape(-1) for out in resampler.resample(None))
    except (av.error.FFmpegError, OSError, IndexError) as error:
        msg = "No se pudo decodificar el audio."
        raise ValueError(msg) from error
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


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

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """Transcribe en un hilo aparte, para no detener a los demás.

        Args:
            audio: El archivo.
            hints: Palabras del diccionario, como ``initial_prompt``.
            on_diarizing: Se ignora: este motor no separa hablantes en un paso aparte.

        Returns:
            La transcripción (un solo hablante).

        Raises:
            TranscriptionFailedError: Si el audio no se pudo leer.
            TranscriberUnavailableError: Si faster-whisper no está instalado
                o el modelo no se pudo cargar.
        """
        del on_diarizing
        return await asyncio.to_thread(self._run, audio.content, tuple(hints))

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel  # noqa: PLC0415 - dependencia opcional
                except ImportError:
                    msg = "Whisper local no está instalado (uv sync --extra whisper)."
                    raise TranscriberUnavailableError(detail=msg) from None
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
                    raise TranscriberUnavailableError(detail=msg) from None
            return self._model

    def _run(self, content: bytes, hints: tuple[str, ...]) -> Transcript:
        model = self._load()
        prompt = ", ".join(hints[:_MAX_HINTS]) or None
        try:
            pieces, info = model.transcribe(
                decode_audio(content),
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
            detail = "Whisper no pudo leer este audio."
            raise TranscriptionFailedError(UNREADABLE_AUDIO, detail=detail) from None
        return Transcript(
            segments=segments,
            language=str(getattr(info, "language", self._language) or self._language),
            duration_seconds=float(getattr(info, "duration", 0.0) or 0.0),
            engine=self.name,
        )
