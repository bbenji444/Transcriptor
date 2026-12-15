"""Motor ElevenLabs Scribe: transcripción en la nube con hablantes separados.

Una sola llamada a su API (https://elevenlabs.io/docs): ``POST
/v1/speech-to-text`` con el archivo, el modelo, el idioma y ``diarize``.
Responde las palabras con su segundo de inicio y fin y su ``speaker_id``;
las palabras seguidas del mismo hablante se juntan en un segmento.

VERIFICAR (09/12/2026, sin llave para probar): el nombre del modelo
(``ELEVENLABS_MODEL``, ``scribe_v1`` por omisión) y el código del idioma
(``spa``). Scribe no recibe palabras sugeridas: las del diccionario se
ignoran. Se confirma con la primera llamada real, que espera la aprobación
de Benji (CLAUDE.md §2.6).

No hace: no guarda nada ni escribe el texto en los logs.
"""

import logging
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

_AUTH_STATUSES = frozenset({401, 403})
# ElevenLabs usa ISO 639-3 para el idioma; el resto del sistema, ISO 639-1.
_ISO3 = {"es": "spa", "en": "eng"}
_WORD = "word"


class ElevenLabsTranscriber:
    """``Transcriber`` con ElevenLabs Scribe.

    Args:
        client: Cliente HTTP (la API lo crea y lo cierra).
        options: Llave (``ELEVENLABS_API_KEY``), dirección, modelo, idioma y espera.
    """

    def __init__(self, client: httpx2.AsyncClient, options: CloudOptions) -> None:
        api_key, base_url, model = options.api_key, options.base_url, options.model
        language, timeout_seconds = options.language, options.timeout_seconds
        self._client = client
        self._headers = {"xi-api-key": api_key}
        self._url = f"{base_url.rstrip('/')}/v1/speech-to-text"
        self._model = model
        self._language = language
        self._timeout = timeout_seconds

    @property
    def name(self) -> str:
        """``elevenlabs/<modelo>``."""
        return f"elevenlabs/{self._model}"

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """Manda el audio y arma los segmentos por hablante.

        Args:
            audio: El archivo.
            hints: Se ignoran (Scribe no los recibe).
            on_diarizing: Se ignora: este motor no separa hablantes en un paso aparte.

        Returns:
            La transcripción por hablante.

        Raises:
            TranscriptionFailedError: Si ElevenLabs no pudo con el audio.
            TranscriberUnavailableError: Si no respondió o rechazó la llave.
        """
        del hints, on_diarizing
        try:
            response = await self._client.post(
                self._url,
                headers=self._headers,
                data={
                    "model_id": self._model,
                    "language_code": _ISO3.get(self._language, self._language),
                    "diarize": "true",
                    "tag_audio_events": "false",
                    "timestamps_granularity": _WORD,
                },
                files={"file": (audio.filename, audio.content, audio.mime_type)},
                timeout=self._timeout,
            )
        except httpx2.HTTPError:
            msg = "No se pudo conectar con ElevenLabs. Intenta de nuevo más tarde."
            raise TranscriberUnavailableError(detail=msg) from None
        if response.status_code in _AUTH_STATUSES:
            msg = "ElevenLabs rechazó la llave (ELEVENLABS_API_KEY)."
            raise TranscriberUnavailableError(detail=msg)
        if response.status_code >= httpx2.codes.INTERNAL_SERVER_ERROR:
            msg = "ElevenLabs tuvo una falla. Intenta de nuevo más tarde."
            raise TranscriberUnavailableError(detail=msg)
        if response.status_code >= httpx2.codes.BAD_REQUEST:
            logger.warning("ElevenLabs rechazó la petición", extra={"status": response.status_code})
            msg = "ElevenLabs no pudo transcribir este audio (¿está dañado o no tiene voz?)."
            raise TranscriptionFailedError(UNTRANSCRIBABLE_AUDIO, detail=msg)
        try:
            data = response.json()
        except ValueError:
            msg = "ElevenLabs respondió algo que no se entiende."
            raise TranscriberUnavailableError(detail=msg) from None
        return self._to_transcript(data if isinstance(data, dict) else {})

    def _to_transcript(self, data: dict[str, Any]) -> Transcript:
        groups: list[tuple[str, float, float, list[str]]] = []
        for word in data.get("words") or []:
            kind = word.get("type", _WORD)
            text = str(word.get("text", ""))
            speaker = str(word.get("speaker_id") or "speaker_0")
            if kind != _WORD:
                # Los espacios van pegados al tramo en curso; los sonidos
                # («(risas)») no van al texto.
                if kind == "spacing" and groups:
                    groups[-1][3].append(text)
                continue
            start = float(word.get("start") or 0)
            end = float(word.get("end") or start)
            if groups and groups[-1][0] == speaker:
                who, first, _, parts = groups[-1]
                groups[-1] = (who, first, end, [*parts, text])
            else:
                groups.append((speaker, start, end, [text]))
        speakers = relabel_speakers([group[0] for group in groups])
        segments = tuple(
            Segment(label, start, end, "".join(parts).strip())
            for label, (_, start, end, parts) in zip(speakers, groups, strict=True)
        )
        if not segments and data.get("text"):
            segments = (Segment("A", 0.0, 0.0, str(data["text"]).strip()),)
        return Transcript(
            segments=segments,
            language=self._language,
            duration_seconds=max((segment.end for segment in segments), default=0.0),
            engine=self.name,
        )
