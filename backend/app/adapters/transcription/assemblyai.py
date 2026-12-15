"""Motor AssemblyAI: transcripción en la nube con hablantes separados.

Tres pasos de su API REST v2 (https://www.assemblyai.com/docs):

1. ``POST /v2/upload`` con los bytes del audio → ``upload_url`` (privada).
2. ``POST /v2/transcript`` con esa URL, español, hablantes y las palabras del
   diccionario (``word_boost``) → ``id``.
3. ``GET /v2/transcript/{id}`` cada ``_POLL_SECONDS`` hasta ``completed`` o
   ``error``. Los ``utterances`` (un tramo por hablante, en milisegundos) se
   vuelven segmentos.

Al terminar se pide ``DELETE /v2/transcript/{id}``: AssemblyAI borra el
audio y el texto de sus servidores (los audios son confidenciales).

VERIFICAR (09/12/2026, sin llave para probar): el nombre del modelo
(``ASSEMBLYAI_MODEL``, ``universal`` por omisión) y que ``word_boost`` siga
aceptándose con él. Se confirma con la primera llamada real, que espera la
aprobación de Benji (CLAUDE.md §2.6).

No hace: no guarda nada ni escribe el texto en los logs.
"""

import asyncio
import logging
import time
from collections.abc import Sequence
from typing import Any

import httpx2

from app.adapters.transcription.cloud import CloudOptions
from app.application.ports.transcriber import AudioInput, StageCallback
from app.domain.transcription import (
    UNTRANSCRIBABLE_AUDIO,
    Segment,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
    relabel_speakers,
)

logger = logging.getLogger(__name__)

# Cada cuánto se pregunta si ya terminó: una llamada de 5 min tarda unos
# 30 s en AssemblyAI; 3 s no satura su API y no hace esperar de más.
_POLL_SECONDS = 3.0
_MS_PER_SECOND = 1000
# AssemblyAI acepta hasta 1 000 palabras en word_boost, de hasta 6 palabras
# cada una; con 200 cabe el diccionario de un equipo sin mandar de más.
_MAX_HINTS = 200
_MAX_HINT_WORDS = 6
_AUTH_STATUSES = frozenset({401, 403})
_DONE = "completed"
_FAILED = "error"


class AssemblyAITranscriber:
    """``Transcriber`` con la API de AssemblyAI.

    Args:
        client: Cliente HTTP (la API lo crea y lo cierra).
        options: Llave (``ASSEMBLYAI_API_KEY``), dirección, modelo, idioma y espera.
    """

    def __init__(self, client: httpx2.AsyncClient, options: CloudOptions) -> None:
        api_key, base_url, model = options.api_key, options.base_url, options.model
        language, timeout_seconds = options.language, options.timeout_seconds
        self._client = client
        self._headers = {"authorization": api_key}
        self._base = base_url.rstrip("/")
        self._model = model
        self._language = language
        self._timeout = timeout_seconds

    @property
    def name(self) -> str:
        """``assemblyai/<modelo>``."""
        return f"assemblyai/{self._model}"

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """Sube el audio, pide la transcripción y espera el resultado.

        Args:
            audio: El archivo.
            hints: Palabras del diccionario para ``word_boost``.
            on_diarizing: Se ignora: este motor no separa hablantes en un paso aparte.

        Returns:
            La transcripción por hablante.

        Raises:
            TranscriptionFailedError: Si AssemblyAI no pudo con el audio.
            TranscriberUnavailableError: Si no respondió, rechazó la llave o
                tardó más de lo permitido.
        """
        del on_diarizing
        upload = await self._call("POST", "/v2/upload", content=audio.content)
        request: dict[str, Any] = {
            "audio_url": upload["upload_url"],
            "speech_model": self._model,
            "language_code": self._language,
            "speaker_labels": True,
            "punctuate": True,
            "format_text": True,
        }
        boost = [h for h in hints if 0 < len(h.split()) <= _MAX_HINT_WORDS][:_MAX_HINTS]
        if boost:
            request["word_boost"] = boost
            request["boost_param"] = "high"
        job = await self._call("POST", "/v2/transcript", json=request)
        transcript_id = str(job["id"])
        try:
            result = await self._wait(transcript_id)
        finally:
            await self._forget(transcript_id)
        return self._to_transcript(result)

    async def _wait(self, transcript_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + self._timeout
        while True:
            result = await self._call("GET", f"/v2/transcript/{transcript_id}")
            status = result.get("status")
            if status == _DONE:
                return result
            if status == _FAILED:
                # El mensaje de AssemblyAI es técnico y en inglés: va al log;
                # a la persona se le dice en español.
                logger.warning(
                    "AssemblyAI no pudo transcribir", extra={"motivo": result.get("error")}
                )
                msg = "AssemblyAI no pudo transcribir este audio (¿está dañado o no tiene voz?)."
                raise TranscriptionFailedError(UNTRANSCRIBABLE_AUDIO, detail=msg)
            if time.monotonic() >= deadline:
                msg = "AssemblyAI tardó más de lo permitido. Intenta de nuevo más tarde."
                raise TranscriberUnavailableError(detail=msg)
            await asyncio.sleep(_POLL_SECONDS)

    async def _forget(self, transcript_id: str) -> None:
        """Pide a AssemblyAI borrar el audio y el texto (si falla, solo se anota)."""
        try:
            await self._call("DELETE", f"/v2/transcript/{transcript_id}")
        except (TranscriberUnavailableError, TranscriptionFailedError):
            logger.warning(
                "No se pudo borrar la transcripción en AssemblyAI", extra={"id": transcript_id}
            )

    def _to_transcript(self, result: dict[str, Any]) -> Transcript:
        utterances = result.get("utterances") or []
        if utterances:
            speakers = relabel_speakers([str(u.get("speaker", "A")) for u in utterances])
            segments = tuple(
                Segment(
                    speaker,
                    float(u.get("start", 0)) / _MS_PER_SECOND,
                    float(u.get("end", 0)) / _MS_PER_SECOND,
                    str(u.get("text", "")),
                )
                for speaker, u in zip(speakers, utterances, strict=True)
            )
        else:
            # Sin hablantes (audio muy corto o sin voz): todo como un tramo.
            text = str(result.get("text") or "")
            segments = (
                (Segment("A", 0.0, float(result.get("audio_duration") or 0), text),) if text else ()
            )
        return Transcript(
            segments=segments,
            language=str(result.get("language_code") or self._language),
            duration_seconds=float(result.get("audio_duration") or 0),
            engine=self.name,
        )

    async def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = await self._client.request(
                method,
                f"{self._base}{path}",
                headers=self._headers,
                timeout=self._timeout,
                **kwargs,
            )
        except httpx2.HTTPError:
            # Sin encadenar: la excepción original lleva la petición completa.
            msg = "No se pudo conectar con AssemblyAI. Intenta de nuevo más tarde."
            raise TranscriberUnavailableError(detail=msg) from None
        if response.status_code in _AUTH_STATUSES:
            msg = "AssemblyAI rechazó la llave (ASSEMBLYAI_API_KEY)."
            raise TranscriberUnavailableError(detail=msg)
        if response.status_code >= httpx2.codes.INTERNAL_SERVER_ERROR:
            msg = "AssemblyAI tuvo una falla. Intenta de nuevo más tarde."
            raise TranscriberUnavailableError(detail=msg)
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            logger.warning("AssemblyAI rechazó la petición", extra={"status": response.status_code})
            msg = "AssemblyAI rechazó el audio o la petición."
            raise TranscriptionFailedError(UNTRANSCRIBABLE_AUDIO, detail=msg)
        if method == "DELETE":
            return {}
        try:
            data = response.json()
        except ValueError:
            msg = "AssemblyAI respondió algo que no se entiende."
            raise TranscriberUnavailableError(detail=msg) from None
        if not isinstance(data, dict):
            msg = "AssemblyAI respondió algo que no se entiende."
            raise TranscriberUnavailableError(detail=msg)
        return data
