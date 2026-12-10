"""Puertos del diccionario (F4, ADR-0003).

- ``DictionaryStore``: temas y palabras en la base, a nombre de quien pide
  (la seguridad por filas deja ver lo del equipo y lo propio; al
  superusuario, todo).
- ``KeywordSource``: las palabras que aplican a un audio (las del equipo y
  las de su dueño), como el sistema; la usa el análisis.

No hace: no decide quién puede cambiar qué (``ManageDictionary``).
"""

from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.dictionary import Keyword, KeywordDraft, Topic, TopicDraft


class DictionaryStore(Protocol):
    """El diccionario en la base."""

    async def topics(self) -> list[Topic]:
        """Los temas que ve quien pide, cada uno con las palabras que ve."""
        ...

    async def topic(self, topic_id: int) -> Topic | None:
        """Un tema (``None`` si no existe o no lo ve)."""
        ...

    async def add_topic(
        self, owner_id: int | None, created_by: int, draft: TopicDraft, audit: AuditEntry
    ) -> Topic:
        """Crea un tema (``owner_id`` ``None``: del equipo; ``created_by``: quién lo pidió).

        Raises:
            TopicNameTakenError: Si ya hay uno con ese nombre en el mismo nivel.
        """
        ...

    async def update_topic(
        self, topic_id: int, draft: TopicDraft, audit: AuditEntry
    ) -> Topic | None:
        """Cambia nombre y color (``None`` si no lo puede cambiar).

        Raises:
            TopicNameTakenError: Si ya hay otro con ese nombre en el mismo nivel.
        """
        ...

    async def delete_topic(self, topic_id: int, audit: AuditEntry) -> bool:
        """Borra el tema con sus palabras (``False`` si no lo puede borrar)."""
        ...

    async def keyword(self, keyword_id: int) -> Keyword | None:
        """Una palabra (``None`` si no existe o no la ve)."""
        ...

    async def add_keyword(
        self,
        topic_id: int,
        owner_id: int | None,
        created_by: int,
        draft: KeywordDraft,
        audit: AuditEntry,
    ) -> Keyword:
        """Agrega una palabra a un tema (``owner_id`` ``None``: del equipo).

        Raises:
            KeywordTakenError: Si ya está en ese tema y nivel.
        """
        ...

    async def update_keyword(
        self, keyword_id: int, draft: KeywordDraft, audit: AuditEntry
    ) -> Keyword | None:
        """Cambia la palabra (``None`` si no la puede cambiar).

        Raises:
            KeywordTakenError: Si ya hay otra igual en ese tema y nivel.
        """
        ...

    async def delete_keyword(self, keyword_id: int, audit: AuditEntry) -> bool:
        """Borra una palabra (``False`` si no la puede borrar)."""
        ...

    async def share_keyword(self, keyword_id: int, audit: AuditEntry) -> Keyword | None:
        """La pasa al equipo (solo superusuario; ``None`` si no se pudo).

        Raises:
            KeywordTakenError: Si el equipo ya tiene una igual en ese tema.
        """
        ...


class KeywordSource(Protocol):
    """Las palabras con las que se analiza un audio (como el sistema)."""

    async def keywords_for(self, owner_id: int) -> list[Keyword]:
        """Las del equipo y las personales de ``owner_id``."""
        ...

    async def topic_styles(self, topic_ids: list[int]) -> dict[int, tuple[str, str]]:
        """Nombre y color de cada tema."""
        ...
