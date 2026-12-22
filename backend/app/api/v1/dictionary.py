"""Endpoints ``/api/v1/dictionary``: temas y claves (F4, ADR-0003).

- ``GET    /dictionary``: los temas con sus palabras (del equipo y mías; al
  superusuario, también las de los demás) y los colores que se pueden usar;
- ``POST   /dictionary/topics``: crear un tema (``shared``: del equipo, solo
  superusuario);
- ``PATCH  /dictionary/topics/{id}``: cambiar nombre y color;
- ``DELETE /dictionary/topics/{id}``: borrarlo con sus palabras;
- ``POST   /dictionary/topics/{id}/keywords``: agregar una palabra, frase o clave;
- ``PATCH  /dictionary/keywords/{id}``: cambiarla;
- ``DELETE /dictionary/keywords/{id}``: borrarla;
- ``POST   /dictionary/keywords/{id}/share``: pasar al equipo una palabra
  personal (solo superusuario);
- ``GET    /dictionary/insights`` (F9): en cuántos de mis audios salió cada
  palabra y las claves sugeridas que no he agregado ni descartado;
- ``POST   /dictionary/suggestions/dismiss`` (F9): descartar una sugerida
  (solo para mí).

Cada elemento dice si quien pide lo puede cambiar (``canEdit``), para que la
pantalla no muestre botones que la API va a rechazar. Los nombres van en
camelCase, como espera ``frontend/src/services/dictionary.ts``.

Cambiar el diccionario no vuelve a analizar los audios: eso se pide con
``POST /audios/analyze``.

No hace: no aplica las reglas (``ManageDictionary``).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.api.auth import CurrentUser, client_ip
from app.api.errors import error_responses
from app.application.use_cases.dictionary import ManageDictionary
from app.application.use_cases.dictionary_insights import DictionaryInsightsView
from app.domain.access import AuthUser
from app.domain.dictionary import (
    DEFAULT_TOPIC_COLOR,
    MAX_MEANING_CHARS,
    MAX_TERM_CHARS,
    MAX_TOPIC_NAME_CHARS,
    TOPIC_COLORS,
    Keyword,
    KeywordKind,
    Topic,
)
from app.domain.dictionary_insights import KeywordUsage, Suggestion

# El tope de la tabla ``dismissed_suggestions`` (migración 0009).
MAX_SUGGESTION_CHARS = 400

TopicId = Annotated[int, Path(ge=1)]
KeywordId = Annotated[int, Path(ge=1)]


def _no_store(response: Response) -> None:
    # Las claves del equipo son parte de las investigaciones: que nadie en medio las guarde.
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/dictionary",
    tags=["diccionario"],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED),
    dependencies=[Depends(_no_store)],
)


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


def _can_edit(user: AuthUser, owner_id: int | None) -> bool:
    # La misma regla que ManageDictionary: lo del equipo, el superusuario; lo personal, su dueño.
    return user.is_superuser if owner_id is None else owner_id == user.user_id


class KeywordOut(_CamelModel):
    """Una palabra, frase o clave."""

    id: int
    topic_id: int
    term: str
    meaning: str
    kind: KeywordKind
    shared: bool
    mine: bool
    can_edit: bool
    can_share: bool
    created_by_name: str
    created_at: datetime

    @classmethod
    def of(cls, keyword: Keyword, user: AuthUser, *, topic_shared: bool) -> "KeywordOut":
        """Del dominio a la respuesta."""
        return cls(
            id=keyword.id,
            topic_id=keyword.topic_id,
            term=keyword.term,
            meaning=keyword.meaning,
            kind=keyword.kind,
            shared=keyword.shared,
            mine=keyword.owner_id == user.user_id,
            can_edit=_can_edit(user, keyword.owner_id),
            can_share=user.is_superuser and not keyword.shared and topic_shared,
            created_by_name=keyword.created_by_name,
            created_at=keyword.created_at,
        )


class TopicOut(_CamelModel):
    """Un tema con las palabras que veo."""

    id: int
    name: str
    color: str
    shared: bool
    mine: bool
    owner_name: str
    can_edit: bool
    keywords: list[KeywordOut]

    @classmethod
    def of(cls, topic: Topic, user: AuthUser) -> "TopicOut":
        """Del dominio a la respuesta."""
        return cls(
            id=topic.id,
            name=topic.name,
            color=topic.color,
            shared=topic.shared,
            mine=topic.owner_id == user.user_id,
            owner_name=topic.owner_name,
            can_edit=_can_edit(user, topic.owner_id),
            keywords=[KeywordOut.of(k, user, topic_shared=topic.shared) for k in topic.keywords],
        )


class DictionaryOut(_CamelModel):
    """El diccionario que veo."""

    items: list[TopicOut]
    colors: list[str]
    can_edit_shared: bool


# Topes de entrada holgados: el dominio limpia y da el mensaje en español.
class KeywordUsageOut(_CamelModel):
    """En cuántos audios salió una palabra de un tema."""

    topic_id: int
    term: str
    audios: int

    @classmethod
    def of(cls, usage: KeywordUsage) -> "KeywordUsageOut":
        """Del dominio a la respuesta."""
        return cls(topic_id=usage.topic_id, term=usage.term, audios=usage.audios)


class SuggestionOut(_CamelModel):
    """Una clave sugerida por los audios ya analizados."""

    term: str
    meaning: str
    audios: int
    audio_id: int

    @classmethod
    def of(cls, suggestion: Suggestion) -> "SuggestionOut":
        """Del dominio a la respuesta."""
        return cls(
            term=suggestion.term,
            meaning=suggestion.meaning,
            audios=suggestion.audios,
            audio_id=suggestion.audio_id,
        )


class InsightsOut(_CamelModel):
    """Lo que el diccionario aprende de mis audios."""

    usage: list[KeywordUsageOut]
    suggestions: list[SuggestionOut]


class DismissIn(_CamelModel):
    """La sugerencia que se descarta, como se mostró."""

    # Holgado: una sugerencia puede ser más larga que una clave del diccionario.
    term: str = Field(min_length=1, max_length=MAX_SUGGESTION_CHARS)


class TopicUpdateIn(_CamelModel):
    """Nombre y color de un tema."""

    name: str = Field(max_length=MAX_TOPIC_NAME_CHARS * 4)
    color: str = Field(default=DEFAULT_TOPIC_COLOR, max_length=20)


class TopicIn(TopicUpdateIn):
    """Un tema nuevo."""

    shared: bool = False


class KeywordUpdateIn(_CamelModel):
    """Los datos de una palabra, completos."""

    term: str = Field(max_length=MAX_TERM_CHARS * 4)
    meaning: str = Field(default="", max_length=MAX_MEANING_CHARS * 4)
    kind: str = Field(default=KeywordKind.CODE.value, max_length=20)


class KeywordIn(KeywordUpdateIn):
    """Una palabra nueva."""

    shared: bool = False


def get_dictionary(request: Request) -> ManageDictionary:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    manage: ManageDictionary = request.app.state.dictionary
    return manage


Manage = Annotated[ManageDictionary, Depends(get_dictionary)]


def get_dictionary_insights(request: Request) -> DictionaryInsightsView:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    view: DictionaryInsightsView = request.app.state.dictionary_insights
    return view


Insights = Annotated[DictionaryInsightsView, Depends(get_dictionary_insights)]
_WRITE_ERRORS = error_responses(
    status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
)


@router.get("", response_model=DictionaryOut, summary="El diccionario")
async def view_dictionary(user: CurrentUser, manage: Manage) -> DictionaryOut:
    """Los temas del equipo y los míos, cada uno con sus palabras."""
    topics = await manage.view(user)
    return DictionaryOut(
        items=[TopicOut.of(topic, user) for topic in topics],
        colors=list(TOPIC_COLORS),
        can_edit_shared=user.is_superuser,
    )


@router.get("/insights", response_model=InsightsOut, summary="Uso y claves sugeridas")
async def view_insights(user: CurrentUser, insights: Insights) -> InsightsOut:
    """En cuántos de mis audios salió cada palabra y qué claves faltan por decidir."""
    found = await insights.view(user)
    return InsightsOut(
        usage=[KeywordUsageOut.of(u) for u in found.usage],
        suggestions=[SuggestionOut.of(s) for s in found.suggestions],
    )


@router.post(
    "/suggestions/dismiss",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Descartar una clave sugerida",
)
async def dismiss_suggestion(
    body: DismissIn, request: Request, user: CurrentUser, insights: Insights
) -> None:
    """Deja de sugerírmela (a los demás les sigue saliendo)."""
    await insights.dismiss(user, body.term, client_ip(request))


@router.post(
    "/topics",
    response_model=TopicOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear un tema",
    responses=_WRITE_ERRORS,
)
async def create_topic(
    body: TopicIn, request: Request, user: CurrentUser, manage: Manage
) -> TopicOut:
    """Personal, o del equipo si lo pide un superusuario (queda en la bitácora)."""
    topic = await manage.create_topic(
        user, body.name, body.color, shared=body.shared, ip=client_ip(request)
    )
    return TopicOut.of(topic, user)


@router.patch(
    "/topics/{topic_id}",
    response_model=TopicOut,
    summary="Cambiar un tema",
    responses=_WRITE_ERRORS,
)
async def update_topic(
    topic_id: TopicId, body: TopicUpdateIn, request: Request, user: CurrentUser, manage: Manage
) -> TopicOut:
    """Nombre y color (los audios ya analizados cambian al volver a analizarlos)."""
    topic = await manage.update_topic(user, topic_id, body.name, body.color, client_ip(request))
    return TopicOut.of(topic, user)


@router.delete(
    "/topics/{topic_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar un tema",
    responses=_WRITE_ERRORS,
)
async def delete_topic(
    topic_id: TopicId, request: Request, user: CurrentUser, manage: Manage
) -> Response:
    """Con todas sus palabras. Los audios ya analizados conservan lo que se encontró."""
    await manage.delete_topic(user, topic_id, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/topics/{topic_id}/keywords",
    response_model=KeywordOut,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una palabra",
    responses=_WRITE_ERRORS,
)
async def add_keyword(
    topic_id: TopicId, body: KeywordIn, request: Request, user: CurrentUser, manage: Manage
) -> KeywordOut:
    """Personal, o del equipo si la agrega un superusuario."""
    keyword = await manage.add_keyword(
        user,
        topic_id,
        body.term,
        body.meaning,
        body.kind,
        shared=body.shared,
        ip=client_ip(request),
    )
    return KeywordOut.of(keyword, user, topic_shared=await _topic_shared(manage, user, topic_id))


@router.patch(
    "/keywords/{keyword_id}",
    response_model=KeywordOut,
    summary="Cambiar una palabra",
    responses=_WRITE_ERRORS,
)
async def update_keyword(
    keyword_id: KeywordId,
    body: KeywordUpdateIn,
    request: Request,
    user: CurrentUser,
    manage: Manage,
) -> KeywordOut:
    """Palabra, significado y tipo."""
    keyword = await manage.update_keyword(
        user, keyword_id, body.term, body.meaning, body.kind, ip=client_ip(request)
    )
    shared = await _topic_shared(manage, user, keyword.topic_id)
    return KeywordOut.of(keyword, user, topic_shared=shared)


@router.delete(
    "/keywords/{keyword_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una palabra",
    responses=_WRITE_ERRORS,
)
async def delete_keyword(
    keyword_id: KeywordId, request: Request, user: CurrentUser, manage: Manage
) -> Response:
    """Deja de buscarse en los audios nuevos y al volver a analizar."""
    await manage.delete_keyword(user, keyword_id, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/keywords/{keyword_id}/share",
    response_model=KeywordOut,
    summary="Pasar una palabra al equipo",
    responses=_WRITE_ERRORS,
)
async def share_keyword(
    keyword_id: KeywordId, request: Request, user: CurrentUser, manage: Manage
) -> KeywordOut:
    """Solo superusuario: la palabra personal de alguien pasa a ser del equipo."""
    keyword = await manage.share_keyword(user, keyword_id, client_ip(request))
    return KeywordOut.of(keyword, user, topic_shared=True)


async def _topic_shared(manage: ManageDictionary, user: AuthUser, topic_id: int) -> bool:
    return (await manage.topic(user, topic_id)).shared
