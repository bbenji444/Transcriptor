"""Caso de uso: lo que el diccionario aprende de los audios (F9, ADR-0012).

- ``view``: en cuántos audios salió cada palabra y la bandeja de claves
  sugeridas (las que no están ya en el diccionario que ve la persona ni
  descartó);
- ``dismiss``: descartar una sugerencia. Es personal: a los demás les
  sigue saliendo. Queda en la bitácora.

Aceptar una sugerencia es agregarla como cualquier palabra
(``ManageDictionary.add_keyword``): al entrar al diccionario deja de salir
en la bandeja de quien la ve.

Lo usa ``api/v1/dictionary.py``. No hace: no vuelve a analizar audios ni
llama a ningún servicio; solo lee lo ya guardado.
"""

from dataclasses import dataclass

from app.application.audit import Actor, AuditEntry
from app.application.ports.dictionary import DictionaryStore
from app.application.ports.dictionary_insights import DictionaryInsightsStore
from app.domain.access import AuthUser
from app.domain.dictionary import DictionaryValidationError, normalized_term
from app.domain.dictionary_insights import KeywordUsage, Suggestion, collect_suggestions

ACTION_SUGGESTION_DISMISSED = "dictionary.suggestion_dismissed"


@dataclass(frozen=True, slots=True)
class DictionaryInsights:
    """Lo que se le muestra a la persona junto a su diccionario."""

    usage: list[KeywordUsage]
    suggestions: list[Suggestion]


class DictionaryInsightsView:
    """Uso de las palabras y claves sugeridas.

    Args:
        store: El diccionario en la base (para saber qué ya está).
        insights: Lo leído de los audios y lo descartado.
    """

    def __init__(self, store: DictionaryStore, insights: DictionaryInsightsStore) -> None:
        self._store = store
        self._insights = insights

    async def view(self, user: AuthUser) -> DictionaryInsights:
        """El uso de cada palabra y las sugerencias pendientes de la persona.

        Args:
            user: Quien pide.

        Returns:
            Solo de los audios que ve.
        """
        topics = await self._store.topics()
        known = frozenset(keyword.normalized for topic in topics for keyword in topic.keywords)
        dismissed = await self._insights.dismissed(user.user_id)
        raw = await self._insights.raw_suggestions()
        return DictionaryInsights(
            usage=await self._insights.usage(),
            suggestions=collect_suggestions(raw, known, dismissed),
        )

    async def dismiss(self, user: AuthUser, term: str, ip: str | None) -> None:
        """Descarta una sugerencia para esa persona.

        Args:
            user: Quien pide.
            term: La clave sugerida, como se le mostró.
            ip: Desde dónde.

        Raises:
            DictionaryValidationError: Si no trae letras ni números.
        """
        normalized = normalized_term(term)
        if not normalized:
            msg = "Esa sugerencia no trae ninguna palabra."
            raise DictionaryValidationError(msg, {"field": "term"})
        clean = term.strip()
        await self._insights.dismiss(
            user.user_id,
            normalized,
            clean,
            AuditEntry(Actor(user.username, ip), ACTION_SUGGESTION_DISMISSED, {"term": clean}),
        )
