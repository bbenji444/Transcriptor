"""Puerto ``Summarizer``: la transcripción y sus hallazgos → un resumen corto (F4, ADR-0002).

Los adaptadores viven en ``app/adapters/analysis/`` y se eligen con
``SUMMARIZER`` en el ``.env``:

- ``extractive``: sin IA, arma el resumen con los temas y los renglones con
  más hallazgos (siempre disponible, no sale de la máquina);
- ``claude``: Claude por su API (el texto sale de la red: requiere llave y
  la aprobación de Benji, CLAUDE.md §2.6);
- ``ollama``: un modelo en la propia máquina;
- ``openai`` (F7): el resumen lo da el analista con IA (puerto
  ``CallAnalyst``), junto con el resto de su análisis; este puerto queda
  con el resumen sin IA como respaldo.

No hace: no busca palabras ni calcula el nivel (``domain/analysis.py``).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.domain.analysis import Finding
from app.domain.transcription import Segment


@dataclass(frozen=True, slots=True)
class SummaryInput:
    """Lo que se resume.

    Attributes:
        segments: La transcripción, en orden.
        findings: Las palabras del diccionario que salieron.
        topic_names: Nombre de cada tema que salió.
        language: Idioma del audio («es»).
    """

    segments: Sequence[Segment]
    findings: Sequence[Finding]
    topic_names: Mapping[int, str]
    language: str = "es"


class Summarizer(Protocol):
    """Un motor de resumen."""

    @property
    def name(self) -> str:
        """Cómo se llama (se guarda junto al resumen y se muestra)."""
        ...

    async def summarize(self, source: SummaryInput) -> str:
        """El resumen en unas cuantas oraciones.

        Args:
            source: La transcripción y sus hallazgos.

        Returns:
            El resumen en texto plano.

        Raises:
            SummarizerUnavailableError: Si el motor no respondió o rechazó la llave.
        """
        ...
