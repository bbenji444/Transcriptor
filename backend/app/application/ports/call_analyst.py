"""Puerto ``CallAnalyst``: la IA lee la llamada y propone tema, papeles, temas y claves (F7).

Lo usa ``AnalyzeTranscript`` en lugar del ``Summarizer`` cuando
``SUMMARIZER=openai`` (ADR-0007): una sola llamada a la IA da el resumen y la
propuesta. Si falla, el análisis sigue con el resumen sin IA.

El adaptador vive en ``app/adapters/analysis/openai.py``.

No hace: no revisa lo que propone (``domain/insight.ground_insight``) ni guarda nada.
"""

from dataclasses import dataclass
from typing import Protocol

from app.application.ports.summarizer import SummaryInput
from app.domain.insight import ProposedInsight


@dataclass(frozen=True, slots=True)
class CallReading:
    """Lo que devuelve la IA: el resumen y su propuesta, todavía sin revisar.

    Attributes:
        summary: El resumen en unas cuantas oraciones.
        proposal: Tema, categoría, papeles, temas, claves, lugares y horas.
    """

    summary: str
    proposal: ProposedInsight


class CallAnalyst(Protocol):
    """Un analista con IA."""

    @property
    def name(self) -> str:
        """``openai/<modelo>`` (se guarda en ``summary_engine``)."""
        ...

    async def read(self, source: SummaryInput) -> CallReading:
        """Lee la llamada y propone su análisis.

        Args:
            source: La transcripción y las palabras del diccionario que salieron.

        Returns:
            El resumen y la propuesta, sin revisar contra el texto.

        Raises:
            SummarizerUnavailableError: Si no respondió, rechazó la llave o respondió mal.
        """
        ...
