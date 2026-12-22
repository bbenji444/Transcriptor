"""Puerto de lo que el diccionario aprende de los audios (F9, ADR-0012).

Lo implementa ``PostgresDictionaryInsights``; las pruebas, uno en memoria.

No hace: no junta ni filtra las sugerencias (``collect_suggestions``).
"""

from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.dictionary_insights import KeywordUsage, RawSuggestion


class DictionaryInsightsStore(Protocol):
    """Lo que se lee de los audios que ve quien pide, y lo que descartó."""

    async def usage(self) -> list[KeywordUsage]:
        """En cuántos audios (de los que ve) salió cada palabra de cada tema."""
        ...

    async def raw_suggestions(self) -> list[RawSuggestion]:
        """Las posibles claves anotadas en sus audios, de la más reciente a la más vieja."""
        ...

    async def dismissed(self, user_id: int) -> frozenset[str]:
        """Las formas normalizadas que esa persona descartó."""
        ...

    async def dismiss(self, user_id: int, normalized: str, term: str, audit: AuditEntry) -> None:
        """Guarda que esa persona descartó la sugerencia (repetirlo no falla)."""
        ...
