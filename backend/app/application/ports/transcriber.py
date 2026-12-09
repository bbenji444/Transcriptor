"""Puerto del motor de transcripción (especificación §7, ADR-0002).

El resto del sistema pide «transcribe este audio» sin saber qué motor lo
hace. Cada motor (``adapters/transcription/``) traduce su formato a
``Transcript``; cambiar de motor es cambiar ``TRANSCRIBER`` en el ``.env``.

No hace: no guarda el audio ni el texto, ni cobra créditos.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.domain.transcription import Transcript


@dataclass(frozen=True, slots=True)
class AudioInput:
    """El audio que se manda a transcribir.

    Attributes:
        content: Los bytes del archivo, ya descifrados.
        filename: Un nombre para el motor (nunca el original: puede decir de
            qué caso es).
        mime_type: El tipo del archivo («audio/mpeg», «audio/wav»…).
    """

    content: bytes
    filename: str
    mime_type: str


class Transcriber(Protocol):
    """Un motor que pasa un audio a texto por hablante."""

    @property
    def name(self) -> str:
        """Nombre corto del motor y su modelo («assemblyai/universal»)."""
        ...

    async def transcribe(self, audio: AudioInput, hints: Sequence[str] = ()) -> Transcript:
        """Transcribe el audio en español.

        Args:
            audio: El archivo.
            hints: Palabras y claves del diccionario que el motor debería
                reconocer («el pollo», «cuerno de chivo»). Cada motor las usa
                como pueda; alguno las ignora.

        Returns:
            Los segmentos por hablante.

        Raises:
            TranscriptionFailedError: Si el motor no pudo con ese audio.
            TranscriberUnavailableError: Si el motor no respondió, rechazó la
                llave o no está instalado.
        """
        ...
