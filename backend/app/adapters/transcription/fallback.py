"""Motor con respaldo: si el principal se queda sin saldo, transcribe el otro (ADR-0015).

Lo usa ``build_transcriber`` cuando el ``.env`` trae ``TRANSCRIBER_FALLBACK``
(Benji, 22/12/2026: «siempre OpenAI y, si se acaba el saldo, Whisper», sin
preguntar a nadie). El texto guardado dice qué motor lo hizo de verdad
(``Transcript.engine``), así que la bitácora distingue los audios del respaldo.

No hace: no cambia de motor por otras fallas (red, llave rechazada, servicio
caído): esas se siguen reintentando con el principal. Tampoco recuerda que
no hay saldo: cada audio pregunta primero al principal, que contesta «sin
saldo» en menos de un segundo y sin cobrar, y así vuelve solo al principal
en cuanto la cuenta se recarga.
"""

import logging
from collections.abc import Sequence

from app.application.ports.transcriber import AudioInput, StageCallback, Transcriber
from app.domain.transcription import TranscriberNoCreditError, Transcript

logger = logging.getLogger(__name__)


class FallbackTranscriber:
    """Transcribe con el motor principal y, sin saldo, con el de respaldo."""

    def __init__(self, primary: Transcriber, backup: Transcriber) -> None:
        """Arma el motor.

        Args:
            primary: El motor de ``TRANSCRIBER``.
            backup: El de ``TRANSCRIBER_FALLBACK``.
        """
        self._primary = primary
        self._backup = backup

    @property
    def name(self) -> str:
        """El nombre del motor principal: el que se intenta siempre primero."""
        return self._primary.name

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """Transcribe con el principal; si no tiene saldo, con el respaldo.

        Args:
            audio: El archivo.
            hints: Palabras del diccionario que el motor debería reconocer.
            on_diarizing: Aviso de que solo falta separar hablantes.

        Returns:
            La transcripción, con el motor que la hizo en ``engine``.

        Raises:
            TranscriptionFailedError: Si el motor que lo intentó no pudo con el audio.
            TranscriberUnavailableError: Si el principal falló por otra cosa
                o el respaldo tampoco está disponible.
        """
        try:
            return await self._primary.transcribe(audio, hints, on_diarizing=on_diarizing)
        except TranscriberNoCreditError as error:
            logger.warning(
                "El motor principal no tiene saldo; transcribe el de respaldo",
                extra={
                    "engine": self._primary.name,
                    "fallback": self._backup.name,
                    "detail": error.detail,
                },
            )
        return await self._backup.transcribe(audio, hints)
