"""Caso de uso del diccionario: ver, crear, cambiar, borrar y pasar al equipo (F4, ADR-0003).

Quién cambia qué:

- lo del equipo (temas y palabras sin dueño): solo un superusuario;
- lo personal: solo su dueño (el superusuario lo ve, pero no lo cambia; sí
  lo puede pasar al equipo);
- cualquiera agrega palabras personales a un tema del equipo; un tema
  personal solo lleva palabras de su dueño.

No se repite una palabra que ya se ve en el mismo tema (sin contar
mayúsculas ni acentos), ni un nombre de tema. Cada cambio queda en la
bitácora y se avisa en vivo (lo del equipo, a todos).

Lo usa ``api/v1/dictionary.py``. No hace: no vuelve a analizar los audios;
eso lo pide la persona con «Volver a analizar» (``ManageAudios``).
"""

from app.application.audit import Actor, AuditEntry
from app.application.ports.changes import ChangePublisherPort
from app.application.ports.dictionary import DictionaryStore
from app.domain.access import AuthUser
from app.domain.changes import Change, ChangeKind
from app.domain.dictionary import (
    DictionaryForbiddenError,
    DictionaryNotFoundError,
    DictionaryValidationError,
    Keyword,
    KeywordDraft,
    KeywordTakenError,
    Topic,
    TopicDraft,
    TopicNameTakenError,
)

ACTION_TOPIC_CREATED = "dictionary.topic_created"
ACTION_TOPIC_UPDATED = "dictionary.topic_updated"
ACTION_TOPIC_DELETED = "dictionary.topic_deleted"
ACTION_KEYWORD_ADDED = "dictionary.keyword_added"
ACTION_KEYWORD_UPDATED = "dictionary.keyword_updated"
ACTION_KEYWORD_DELETED = "dictionary.keyword_deleted"
ACTION_KEYWORD_SHARED = "dictionary.keyword_shared"


def _forbidden(what: str) -> DictionaryForbiddenError:
    return DictionaryForbiddenError(f"{what} Pídeselo a un superusuario o a su dueño.")


def _not_found() -> DictionaryNotFoundError:
    return DictionaryNotFoundError("Ese tema o palabra no existe o no lo puedes ver.")


class ManageDictionary:
    """Temas y palabras.

    Args:
        store: El diccionario en la base.
        changes: Dónde se dejan los avisos en vivo.
    """

    def __init__(self, store: DictionaryStore, changes: ChangePublisherPort) -> None:
        self._store = store
        self._changes = changes

    async def view(self, user: AuthUser) -> list[Topic]:
        """Los temas con las palabras que ve la persona.

        Args:
            user: Quien pide.

        Returns:
            Los del equipo y los suyos (al superusuario, también los de los demás).
        """
        del user
        return await self._store.topics()

    async def topic(self, user: AuthUser, topic_id: int) -> Topic:
        """Un tema con las palabras que ve la persona.

        Args:
            user: Quien pide.
            topic_id: El tema.

        Returns:
            El tema.

        Raises:
            DictionaryNotFoundError: Si no existe o no lo ve.
        """
        del user
        topic = await self._store.topic(topic_id)
        if topic is None:
            raise _not_found()
        return topic

    async def create_topic(
        self, user: AuthUser, name: str, color: str, *, shared: bool, ip: str | None
    ) -> Topic:
        """Crea un tema del equipo (superusuario) o personal.

        Raises:
            DictionaryForbiddenError: Si pide uno del equipo sin ser superusuario.
            DictionaryValidationError: Si el nombre o el color no sirven.
            TopicNameTakenError: Si ya ve un tema con ese nombre.
        """
        draft = TopicDraft.validated(name, color)
        if shared and not user.is_superuser:
            raise _forbidden("Solo un superusuario crea temas del equipo.")
        await self._check_topic_name(draft.name, None)
        owner = None if shared else user.user_id
        topic = await self._store.add_topic(
            owner,
            user.user_id,
            draft,
            AuditEntry(
                Actor(user.username, ip),
                ACTION_TOPIC_CREATED,
                {"name": draft.name, "shared": shared},
            ),
        )
        await self._publish(user, topic.id, shared=shared)
        return topic

    async def update_topic(
        self, user: AuthUser, topic_id: int, name: str, color: str, ip: str | None
    ) -> Topic:
        """Cambia nombre y color de un tema que la persona puede cambiar.

        Raises:
            DictionaryNotFoundError: Si no existe o no lo ve.
            DictionaryForbiddenError: Si no lo puede cambiar.
            TopicNameTakenError: Si ya ve otro con ese nombre.
        """
        current = await self._own_topic(user, topic_id)
        draft = TopicDraft.validated(name, color)
        await self._check_topic_name(draft.name, topic_id)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_TOPIC_UPDATED,
            {
                "before": {"name": current.name, "color": current.color},
                "after": {"name": draft.name, "color": draft.color},
            },
        )
        topic = await self._store.update_topic(topic_id, draft, audit)
        if topic is None:
            raise _not_found()
        await self._publish(user, topic_id, shared=topic.shared)
        return topic

    async def delete_topic(self, user: AuthUser, topic_id: int, ip: str | None) -> None:
        """Borra un tema con todas sus palabras.

        Los audios ya analizados conservan sus hallazgos hasta que se vuelvan
        a analizar.

        Raises:
            DictionaryNotFoundError: Si no existe o no lo ve.
            DictionaryForbiddenError: Si no lo puede borrar.
        """
        current = await self._own_topic(user, topic_id)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_TOPIC_DELETED,
            {"name": current.name, "keywords": len(current.keywords)},
        )
        if not await self._store.delete_topic(topic_id, audit):
            raise _not_found()
        await self._publish(user, topic_id, shared=current.shared)

    async def add_keyword(  # noqa: PLR0913 - los campos de la palabra
        self,
        user: AuthUser,
        topic_id: int,
        term: str,
        meaning: str,
        kind: str,
        *,
        shared: bool,
        ip: str | None,
    ) -> Keyword:
        """Agrega una palabra, frase o clave a un tema.

        Raises:
            DictionaryNotFoundError: Si el tema no existe o no lo ve.
            DictionaryForbiddenError: Si pide una del equipo sin ser
                superusuario o agrega a un tema personal ajeno.
            DictionaryValidationError: Si la palabra no sirve.
            KeywordTakenError: Si ya está en ese tema.
        """
        topic = await self._store.topic(topic_id)
        if topic is None:
            raise _not_found()
        draft = KeywordDraft.validated(term, meaning, kind)
        if shared and not user.is_superuser:
            raise _forbidden("Solo un superusuario agrega palabras del equipo.")
        if not topic.shared and topic.owner_id != user.user_id:
            raise _forbidden("Ese tema es personal de otra persona.")
        if shared and not topic.shared:
            msg = "Un tema personal solo lleva palabras personales."
            raise DictionaryValidationError(msg, {"field": "shared"})
        _check_term(topic, draft, None)
        owner = None if shared else user.user_id
        keyword = await self._store.add_keyword(
            topic_id,
            owner,
            user.user_id,
            draft,
            AuditEntry(
                Actor(user.username, ip),
                ACTION_KEYWORD_ADDED,
                {
                    "topic": topic.name,
                    "term": draft.term,
                    "meaning": draft.meaning,
                    "shared": shared,
                },
            ),
        )
        await self._publish(user, topic_id, shared=shared)
        return keyword

    async def update_keyword(  # noqa: PLR0913 - los campos de la palabra
        self,
        user: AuthUser,
        keyword_id: int,
        term: str,
        meaning: str,
        kind: str,
        *,
        ip: str | None,
    ) -> Keyword:
        """Cambia una palabra que la persona puede cambiar.

        Raises:
            DictionaryNotFoundError: Si no existe o no la ve.
            DictionaryForbiddenError: Si no la puede cambiar.
            KeywordTakenError: Si ya hay otra igual en el tema.
        """
        current = await self._own_keyword(user, keyword_id)
        draft = KeywordDraft.validated(term, meaning, kind)
        topic = await self._store.topic(current.topic_id)
        if topic is None:
            raise _not_found()
        _check_term(topic, draft, keyword_id)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_KEYWORD_UPDATED,
            {
                "topic": topic.name,
                "before": {"term": current.term, "meaning": current.meaning},
                "after": {"term": draft.term, "meaning": draft.meaning},
            },
        )
        keyword = await self._store.update_keyword(keyword_id, draft, audit)
        if keyword is None:
            raise _not_found()
        await self._publish(user, current.topic_id, shared=keyword.shared)
        return keyword

    async def delete_keyword(self, user: AuthUser, keyword_id: int, ip: str | None) -> None:
        """Borra una palabra que la persona puede cambiar.

        Raises:
            DictionaryNotFoundError: Si no existe o no la ve.
            DictionaryForbiddenError: Si no la puede borrar.
        """
        current = await self._own_keyword(user, keyword_id)
        audit = AuditEntry(Actor(user.username, ip), ACTION_KEYWORD_DELETED, {"term": current.term})
        if not await self._store.delete_keyword(keyword_id, audit):
            raise _not_found()
        await self._publish(user, current.topic_id, shared=current.shared)

    async def share_keyword(self, user: AuthUser, keyword_id: int, ip: str | None) -> Keyword:
        """Pasa al equipo una palabra personal (solo superusuario).

        Raises:
            DictionaryNotFoundError: Si no existe o no la ve.
            DictionaryForbiddenError: Si no es superusuario.
            DictionaryValidationError: Si ya es del equipo o su tema es personal.
            KeywordTakenError: Si el equipo ya tiene una igual en ese tema.
        """
        if not user.is_superuser:
            raise _forbidden("Solo un superusuario pasa palabras al equipo.")
        current = await self._store.keyword(keyword_id)
        if current is None:
            raise _not_found()
        topic = await self._store.topic(current.topic_id)
        if topic is None:
            raise _not_found()
        if current.shared or not topic.shared:
            msg = "Solo se pasan al equipo las palabras personales de un tema del equipo."
            raise DictionaryValidationError(msg, {"field": "shared"})
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_KEYWORD_SHARED,
            {"topic": topic.name, "term": current.term, "owner_id": current.owner_id},
        )
        keyword = await self._store.share_keyword(keyword_id, audit)
        if keyword is None:
            raise _not_found()
        await self._publish(user, current.topic_id, shared=True)
        return keyword

    async def _own_topic(self, user: AuthUser, topic_id: int) -> Topic:
        topic = await self._store.topic(topic_id)
        if topic is None:
            raise _not_found()
        if topic.shared and not user.is_superuser:
            raise _forbidden("Los temas del equipo solo los cambia un superusuario.")
        if not topic.shared and topic.owner_id != user.user_id:
            raise _forbidden("Ese tema es personal de otra persona.")
        return topic

    async def _own_keyword(self, user: AuthUser, keyword_id: int) -> Keyword:
        keyword = await self._store.keyword(keyword_id)
        if keyword is None:
            raise _not_found()
        if keyword.shared and not user.is_superuser:
            raise _forbidden("Las palabras del equipo solo las cambia un superusuario.")
        if not keyword.shared and keyword.owner_id != user.user_id:
            raise _forbidden("Esa palabra es personal de otra persona.")
        return keyword

    async def _check_topic_name(self, name: str, topic_id: int | None) -> None:
        wanted = name.casefold()
        for topic in await self._store.topics():
            if topic.id != topic_id and topic.name.casefold() == wanted:
                msg = f"Ya hay un tema «{topic.name}»."
                raise TopicNameTakenError(msg, {"topic_id": topic.id})

    async def _publish(self, user: AuthUser, topic_id: int, *, shared: bool) -> None:
        await self._changes.publish(
            Change(ChangeKind.DICTIONARY, topic_id, user.user_id, shared=shared)
        )


def _check_term(topic: Topic, draft: KeywordDraft, keyword_id: int | None) -> None:
    for keyword in topic.keywords:
        if keyword.id != keyword_id and keyword.normalized == draft.normalized:
            msg = f"«{keyword.term}» ya está en «{topic.name}»."
            raise KeywordTakenError(msg, {"keyword_id": keyword.id})
