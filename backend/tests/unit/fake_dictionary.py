"""El diccionario en memoria para las pruebas (F4).

``FakeDictionary`` cumple ``DictionaryStore`` y ``KeywordSource`` con la
misma regla de lectura que la seguridad por filas de la migración 0003:
``viewer`` ve lo del equipo y lo suyo; si es superusuario, todo. Los
índices únicos (nombre por nivel, palabra por tema y nivel) también se
revisan aquí.
"""

from dataclasses import replace
from datetime import UTC, datetime

from app.application.audit import AuditEntry
from app.domain.dictionary import (
    Keyword,
    KeywordDraft,
    KeywordKind,
    KeywordTakenError,
    Topic,
    TopicDraft,
    TopicNameTakenError,
    normalized_term,
)

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)


class FakeDictionary:
    """``DictionaryStore`` y ``KeywordSource`` en memoria.

    Args:
        names: Nombre por id de persona.
        superusers: Quiénes ven todo.
    """

    def __init__(self, names: dict[int, str], superusers: list[int]) -> None:
        self.names = names
        self.superusers = set(superusers)
        self.viewer = 0
        self.topics_: dict[int, Topic] = {}
        self.keywords_: dict[int, Keyword] = {}
        self.audits: list[tuple[int, AuditEntry]] = []
        self._next = 0

    def seed_topic(self, name: str, color: str = "violet", owner_id: int | None = None) -> int:
        """Agrega un tema sin bitácora (como la migración)."""
        topic_id = self._new_id()
        self.topics_[topic_id] = Topic(topic_id, name, color, owner_id, "", ())
        return topic_id

    def seed_keyword(
        self, topic_id: int, term: str, meaning: str = "", owner_id: int | None = None
    ) -> int:
        """Agrega una palabra sin bitácora (como la migración)."""
        keyword_id = self._new_id()
        self.keywords_[keyword_id] = Keyword(
            keyword_id,
            topic_id,
            owner_id,
            term,
            normalized_term(term),
            meaning,
            KeywordKind.CODE,
            "Sistema" if owner_id is None else self.names.get(owner_id, ""),
            NOW,
        )
        return keyword_id

    def _new_id(self) -> int:
        self._next += 1
        return self._next

    def _sees(self, owner_id: int | None) -> bool:
        return owner_id is None or owner_id == self.viewer or self.viewer in self.superusers

    def _topic(self, topic_id: int) -> Topic | None:
        topic = self.topics_.get(topic_id)
        if topic is None or not self._sees(topic.owner_id):
            return None
        keywords = sorted(
            (
                k
                for k in self.keywords_.values()
                if k.topic_id == topic_id and self._sees(k.owner_id)
            ),
            key=lambda k: (k.owner_id is not None, k.term, k.id),
        )
        owner = "" if topic.owner_id is None else self.names.get(topic.owner_id, "")
        return replace(topic, owner_name=owner, keywords=tuple(keywords))

    def _check_name(self, name: str, owner_id: int | None, topic_id: int | None) -> None:
        for topic in self.topics_.values():
            same_level = topic.owner_id == owner_id
            if topic.id != topic_id and same_level and topic.name.lower() == name.lower():
                raise TopicNameTakenError(f"Ya hay un tema «{name}».")

    def _check_term(
        self, topic_id: int, owner_id: int | None, normalized: str, keyword_id: int | None
    ) -> None:
        for keyword in self.keywords_.values():
            if (
                keyword.id != keyword_id
                and keyword.topic_id == topic_id
                and keyword.owner_id == owner_id
                and keyword.normalized == normalized
            ):
                raise KeywordTakenError("Ya está.")

    async def topics(self) -> list[Topic]:
        found = [self._topic(topic_id) for topic_id in self.topics_]
        return sorted(
            (t for t in found if t is not None),
            key=lambda t: (t.owner_id is not None, t.name.lower(), t.id),
        )

    async def topic(self, topic_id: int) -> Topic | None:
        return self._topic(topic_id)

    async def add_topic(
        self, owner_id: int | None, created_by: int, draft: TopicDraft, audit: AuditEntry
    ) -> Topic:
        del created_by
        self._check_name(draft.name, owner_id, None)
        topic_id = self.seed_topic(draft.name, draft.color, owner_id)
        self.audits.append((topic_id, audit))
        found = self._topic(topic_id)
        assert found is not None  # recién creado por quien lo ve
        return found

    async def update_topic(
        self, topic_id: int, draft: TopicDraft, audit: AuditEntry
    ) -> Topic | None:
        current = self._topic(topic_id)
        if current is None:
            return None
        self._check_name(draft.name, current.owner_id, topic_id)
        self.topics_[topic_id] = replace(self.topics_[topic_id], name=draft.name, color=draft.color)
        self.audits.append((topic_id, audit))
        return self._topic(topic_id)

    async def delete_topic(self, topic_id: int, audit: AuditEntry) -> bool:
        if self._topic(topic_id) is None:
            return False
        del self.topics_[topic_id]
        self.keywords_ = {k: v for k, v in self.keywords_.items() if v.topic_id != topic_id}
        self.audits.append((topic_id, audit))
        return True

    async def keyword(self, keyword_id: int) -> Keyword | None:
        keyword = self.keywords_.get(keyword_id)
        if keyword is None or not self._sees(keyword.owner_id):
            return None
        return keyword

    async def add_keyword(
        self,
        topic_id: int,
        owner_id: int | None,
        created_by: int,
        draft: KeywordDraft,
        audit: AuditEntry,
    ) -> Keyword:
        self._check_term(topic_id, owner_id, draft.normalized, None)
        keyword_id = self._new_id()
        self.keywords_[keyword_id] = Keyword(
            keyword_id,
            topic_id,
            owner_id,
            draft.term,
            draft.normalized,
            draft.meaning,
            draft.kind,
            self.names.get(created_by, ""),
            NOW,
        )
        self.audits.append((keyword_id, audit))
        return self.keywords_[keyword_id]

    async def update_keyword(
        self, keyword_id: int, draft: KeywordDraft, audit: AuditEntry
    ) -> Keyword | None:
        current = await self.keyword(keyword_id)
        if current is None:
            return None
        self._check_term(current.topic_id, current.owner_id, draft.normalized, keyword_id)
        self.keywords_[keyword_id] = replace(
            current,
            term=draft.term,
            normalized=draft.normalized,
            meaning=draft.meaning,
            kind=draft.kind,
        )
        self.audits.append((keyword_id, audit))
        return self.keywords_[keyword_id]

    async def delete_keyword(self, keyword_id: int, audit: AuditEntry) -> bool:
        if await self.keyword(keyword_id) is None:
            return False
        del self.keywords_[keyword_id]
        self.audits.append((keyword_id, audit))
        return True

    async def share_keyword(self, keyword_id: int, audit: AuditEntry) -> Keyword | None:
        current = await self.keyword(keyword_id)
        if current is None or current.owner_id is None:
            return None
        self._check_term(current.topic_id, None, current.normalized, keyword_id)
        self.keywords_[keyword_id] = replace(current, owner_id=None)
        self.audits.append((keyword_id, audit))
        return self.keywords_[keyword_id]

    async def keywords_for(self, owner_id: int) -> list[Keyword]:
        return [
            k
            for k in self.keywords_.values()
            if k.owner_id in {None, owner_id}
            and k.topic_id in self.topics_
            and self.topics_[k.topic_id].owner_id in {None, owner_id}
        ]

    async def topic_styles(self, topic_ids: list[int]) -> dict[int, tuple[str, str]]:
        return {
            topic_id: (self.topics_[topic_id].name, self.topics_[topic_id].color)
            for topic_id in topic_ids
            if topic_id in self.topics_
        }
