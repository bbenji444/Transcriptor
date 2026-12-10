"""Endpoints ``/api/v1/audios``: subir, listar, ver, escuchar, mover, reintentar, analizar y borrar.

- ``GET    /audios/limits``: lo que se acepta (formatos, MB y minutos) y los
  días de guarda, para la zona de «Transcribir»;
- ``POST   /audios``: sube un audio. El cuerpo es el archivo tal cual
  (``Content-Type: audio/…``), no un formulario: así no hace falta otra
  biblioteca y se puede cortar en cuanto pasa del tope. El nombre va en el
  encabezado ``X-Audio-Name`` (codificado como URL), nunca en la dirección:
  las direcciones quedan en los registros de nginx y del gateway. La
  carpeta, si se eligió, va como ``?caseId=``;
- ``GET    /audios``: la lista, con filtros y cursor (``before``); cada audio
  trae su nivel de interés y sus temas (F4); ``?interest=high`` o
  ``?interest=none`` filtran por nivel;
- ``GET    /audios/{id}``: un audio con su transcripción y su análisis
  (hallazgos con sus letras y su segundo, temas, nivel y resumen);
- ``GET    /audios/{id}/file``: el archivo para el reproductor; acepta
  ``Range`` (el reproductor salta a un segundo pidiendo un pedazo) y solo
  el primer pedazo queda en la bitácora;
- ``PATCH  /audios/{id}``: cambiar el nombre o la carpeta;
- ``POST   /audios/{id}/retry``: volver a intentar uno que falló;
- ``POST   /audios/{id}/analyze``: volver a analizarlo con el diccionario de
  hoy (no se transcribe ni se cobra otra vez);
- ``POST   /audios/analyze``: lo mismo con todos los transcritos (los propios;
  al superusuario, los de todos);
- ``DELETE /audios/{id}``: borrar uno propio.

Los nombres van en camelCase, como espera ``frontend/src/services/audios.ts``.

No hace: no aplica las reglas (``ManageAudios``).
"""

import re
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.api.auth import CurrentUser, client_ip
from app.api.errors import error_responses
from app.application.ports.audios import AudioFilter
from app.application.use_cases.audios import MAX_PAGE, ManageAudios
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel, TopicResult
from app.domain.audios import (
    ACTIVE_STATUSES,
    AUDIO_TYPES,
    MAX_NAME_CHARS,
    Audio,
    AudioDetail,
    AudioStatus,
    AudioTooLargeError,
)

AudioId = Annotated[int, Path(ge=1)]
# Lo que se puede pedir en la lista: «en proceso» junta las tres etapas.
StatusFilter = Literal["active", "done", "failed"]
_STATUS_GROUPS: dict[str, frozenset[AudioStatus]] = {
    "active": frozenset(ACTIVE_STATUSES),
    "done": frozenset({AudioStatus.DONE}),
    "failed": frozenset({AudioStatus.FAILED}),
}
# Un pedazo del archivo: «bytes=inicio-fin» (RFC 9110 §14.1.2); solo uno.
_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
_MAX_QUERY_CHARS = 100
_MAX_ID = 2**63 - 1


def _no_store(response: Response) -> None:
    # Nombres, textos y audios de investigaciones: que nadie en medio los guarde.
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/audios",
    tags=["audios"],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED),
    dependencies=[Depends(_no_store)],
)


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class TopicOut(_CamelModel):
    """Un tema que salió en el audio (nombre y color copiados al analizar)."""

    topic_id: int | None
    name: str
    color: str
    hits: int
    distinct: int
    score: int

    @classmethod
    def of(cls, topic: TopicResult) -> "TopicOut":
        """Del dominio a la respuesta."""
        return cls(
            topic_id=topic.topic_id,
            name=topic.name,
            color=topic.color,
            hits=topic.hits,
            distinct=topic.distinct,
            score=topic.score,
        )


class AudioOut(_CamelModel):
    """Un audio de la lista."""

    id: int
    user_id: int
    owner_name: str
    mine: bool
    case_id: int | None
    name: str
    mime_type: str
    size_bytes: int
    duration_seconds: float
    status: AudioStatus
    cost: int
    engine: str
    language: str
    speakers: int
    error: str
    attempts: int
    created_at: datetime
    finished_at: datetime | None
    purge_at: datetime
    playable: bool
    interest_level: int | None
    interest_label: InterestLabel | None
    topics: list[TopicOut]
    finding_count: int
    analysis_requested: bool

    @classmethod
    def of(cls, audio: Audio, user_id: int) -> "AudioOut":
        """Del dominio a la respuesta."""
        return cls(
            id=audio.id,
            user_id=audio.user_id,
            owner_name=audio.owner_name,
            mine=audio.user_id == user_id,
            case_id=audio.case_id,
            name=audio.name,
            mime_type=audio.mime_type,
            size_bytes=audio.size_bytes,
            duration_seconds=audio.duration_seconds,
            status=audio.status,
            cost=audio.cost,
            engine=audio.engine,
            language=audio.language,
            speakers=audio.speakers,
            error=audio.error,
            attempts=audio.attempts,
            created_at=audio.created_at,
            finished_at=audio.finished_at,
            purge_at=audio.purge_at,
            playable=audio.playable,
            interest_level=audio.interest_level,
            interest_label=audio.interest_label,
            topics=[TopicOut.of(t) for t in audio.topics],
            finding_count=audio.finding_count,
            analysis_requested=audio.analysis_requested,
        )


class SegmentOut(_CamelModel):
    """Lo que dijo un hablante."""

    speaker: str
    start: float
    end: float
    text: str


class FindingOut(_CamelModel):
    """Una palabra del diccionario dicha en el audio.

    ``start`` y ``end`` son letras del texto de su segmento (para
    resaltarla); ``seconds``, el segundo en que empieza el segmento.
    """

    segment: int
    start: int
    end: int
    seconds: float
    term: str
    meaning: str
    topic_id: int | None
    topic_name: str
    color: str

    @classmethod
    def of(cls, finding: FindingView) -> "FindingOut":
        """Del dominio a la respuesta."""
        return cls(
            segment=finding.segment,
            start=finding.start,
            end=finding.end,
            seconds=finding.seconds,
            term=finding.term,
            meaning=finding.meaning,
            topic_id=finding.topic_id,
            topic_name=finding.topic_name,
            color=finding.color,
        )


class AnalysisOut(_CamelModel):
    """El análisis de un audio."""

    level: int
    label: InterestLabel
    summary: str
    summary_engine: str
    topics: list[TopicOut]
    findings: list[FindingOut]
    analyzed_at: datetime | None

    @classmethod
    def of(cls, analysis: AudioAnalysis) -> "AnalysisOut":
        """Del dominio a la respuesta."""
        return cls(
            level=analysis.level,
            label=analysis.label,
            summary=analysis.summary,
            summary_engine=analysis.summary_engine,
            topics=[TopicOut.of(t) for t in analysis.topics],
            findings=[FindingOut.of(f) for f in analysis.findings],
            analyzed_at=analysis.analyzed_at,
        )


class AudioDetailOut(_CamelModel):
    """Un audio con su transcripción y su análisis (``null`` si aún no se analiza)."""

    audio: AudioOut
    segments: list[SegmentOut]
    analysis: AnalysisOut | None

    @classmethod
    def of(cls, detail: AudioDetail, user_id: int) -> "AudioDetailOut":
        """Del dominio a la respuesta."""
        return cls(
            audio=AudioOut.of(detail.audio, user_id),
            segments=[
                SegmentOut(speaker=s.speaker, start=s.start, end=s.end, text=s.text)
                for s in detail.segments
            ],
            analysis=AnalysisOut.of(detail.analysis) if detail.analysis else None,
        )


class AudioPageOut(_CamelModel):
    """Una página de la lista."""

    items: list[AudioOut]
    next_before: int | None = Field(description="Para pedir la siguiente página (before=…).")


class AnalyzeAllOut(_CamelModel):
    """Cuántos audios quedaron pedidos para volver a analizar."""

    count: int


class AudioLimitsOut(_CamelModel):
    """Lo que se acepta al subir."""

    max_mb: int
    max_minutes: int
    retention_days: int
    extensions: list[str]


class AudioUpdateIn(_CamelModel):
    """Lo que se cambia de un audio (lo que no venga se queda igual)."""

    name: str | None = Field(default=None, max_length=MAX_NAME_CHARS * 2)
    case_id: int | None = Field(default=None, ge=1, le=_MAX_ID)


def get_audios(request: Request) -> ManageAudios:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    manage: ManageAudios = request.app.state.audios
    return manage


Manage = Annotated[ManageAudios, Depends(get_audios)]


@router.get("/limits", response_model=AudioLimitsOut, summary="Lo que se acepta al subir")
async def audio_limits(user: CurrentUser, manage: Manage) -> AudioLimitsOut:
    """Formatos, megabytes y minutos máximos, y días que se guarda el archivo."""
    del user
    limits = manage.settings.limits
    return AudioLimitsOut(
        max_mb=limits.max_bytes // (1024 * 1024),
        max_minutes=int(limits.max_seconds // 60),
        retention_days=manage.settings.retention_days,
        extensions=sorted(AUDIO_TYPES),
    )


async def _read_body(request: Request, max_bytes: int) -> bytes:
    """El archivo, cortando en cuanto pasa del tope (sin esperar a que llegue todo)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise _too_large(max_bytes)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise _too_large(max_bytes)
        chunks.append(chunk)
    return b"".join(chunks)


def _too_large(max_bytes: int) -> AudioTooLargeError:
    max_mb = max_bytes // (1024 * 1024)
    msg = f"El audio pesa más de {max_mb} MB. Recórtalo o conviértelo a MP3 u OPUS."
    return AudioTooLargeError(msg, {"max_mb": max_mb})


@router.post(
    "",
    response_model=AudioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Subir un audio",
    responses=error_responses(status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload_audio(
    request: Request,
    user: CurrentUser,
    manage: Manage,
    x_audio_name: Annotated[str, Header(max_length=MAX_NAME_CHARS * 6)],
    case_id: Annotated[int | None, Query(alias="caseId", ge=1, le=_MAX_ID)] = None,
) -> AudioOut:
    """Revisa el audio, lo guarda cifrado y lo pone en la cola (409 si no alcanzan los créditos)."""
    content = await _read_body(request, manage.settings.limits.max_bytes)
    audio = await manage.upload(user, unquote(x_audio_name), content, case_id, client_ip(request))
    return AudioOut.of(audio, user.user_id)


@router.get("", response_model=AudioPageOut, summary="Mis audios (y los que puedo ver)")
async def list_audios(  # noqa: PLR0913 - filtros de la lista
    *,
    user: CurrentUser,
    manage: Manage,
    status_filter: Annotated[StatusFilter | None, Query(alias="status")] = None,
    case_id: Annotated[int | None, Query(alias="caseId", ge=1, le=_MAX_ID)] = None,
    mine: bool = False,
    q: Annotated[str, Query(max_length=_MAX_QUERY_CHARS)] = "",
    interest: Annotated[list[InterestLabel] | None, Query()] = None,
    before: Annotated[int | None, Query(ge=1, le=_MAX_ID)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 50,
) -> AudioPageOut:
    """Del más nuevo al más viejo: propios, de carpetas compartidas y (superusuario) todos."""
    wanted = AudioFilter(
        statuses=_STATUS_GROUPS[status_filter] if status_filter else frozenset(),
        case_id=case_id,
        mine=mine,
        text=q,
        interest=frozenset(interest or ()),
        before_id=before,
        limit=limit,
    )
    audios = await manage.find(user, wanted)
    return AudioPageOut(
        items=[AudioOut.of(audio, user.user_id) for audio in audios],
        next_before=audios[-1].id if len(audios) == limit else None,
    )


@router.get(
    "/{audio_id}",
    response_model=AudioDetailOut,
    summary="Un audio con su transcripción",
    responses=error_responses(status.HTTP_404_NOT_FOUND),
)
async def get_audio(audio_id: AudioId, user: CurrentUser, manage: Manage) -> AudioDetailOut:
    """El audio y lo que dijo cada hablante, en orden."""
    return AudioDetailOut.of(await manage.get(user, audio_id), user.user_id)


@router.get(
    "/{audio_id}/file",
    summary="Escuchar el audio",
    response_class=Response,
    responses={
        **error_responses(status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT),
        200: {"content": {"audio/*": {}}, "description": "El archivo original"},
        206: {"content": {"audio/*": {}}, "description": "Un pedazo del archivo"},
    },
)
async def play_audio(
    audio_id: AudioId,
    request: Request,
    user: CurrentUser,
    manage: Manage,
    range_header: Annotated[str | None, Header(alias="Range", max_length=100)] = None,
) -> Response:
    """El archivo original (409 si ya se borró por antigüedad); acepta ``Range``."""
    wanted = _RANGE.match(range_header.strip()) if range_header else None
    # Solo el primer pedazo («bytes=0-…») cuenta como «lo escuchó»; los saltos
    # y el final («bytes=-500») son el mismo reproductor pidiendo más.
    first_piece = wanted is None or wanted.group(1) == "0"
    playback = await manage.play(user, audio_id, client_ip(request), log=first_piece)
    content = playback.content
    total = len(content)
    headers = {"Accept-Ranges": "bytes", "Content-Disposition": "inline"}
    if wanted is None:
        return Response(content, media_type=playback.mime_type, headers=headers)
    start_text, end_text = wanted.groups()
    if start_text:
        start = int(start_text)
        end = min(int(end_text), total - 1) if end_text else total - 1
    elif end_text:
        # «bytes=-500»: los últimos 500.
        start, end = max(0, total - int(end_text)), total - 1
    else:
        start, end = 0, total - 1
    if start >= total or start > end:
        return Response(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            headers={**headers, "Content-Range": f"bytes */{total}"},
        )
    return Response(
        content[start : end + 1],
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=playback.mime_type,
        headers={**headers, "Content-Range": f"bytes {start}-{end}/{total}"},
    )


@router.patch(
    "/{audio_id}",
    response_model=AudioOut,
    summary="Cambiar el nombre o la carpeta",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
)
async def update_audio(
    audio_id: AudioId, body: AudioUpdateIn, request: Request, user: CurrentUser, manage: Manage
) -> AudioOut:
    """Solo quien lo subió. ``caseId: null`` lo saca de su carpeta."""
    changes = body.model_dump(exclude_unset=True)
    audio = await manage.update(user, audio_id, changes, client_ip(request))
    return AudioOut.of(audio, user.user_id)


@router.post(
    "/{audio_id}/retry",
    response_model=AudioOut,
    summary="Volver a intentar un audio que falló",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def retry_audio(
    audio_id: AudioId, request: Request, user: CurrentUser, manage: Manage
) -> AudioOut:
    """Lo regresa a la cola (409 si no falló o si ya no alcanzan los créditos)."""
    return AudioOut.of(await manage.retry(user, audio_id, client_ip(request)), user.user_id)


@router.post(
    "/analyze",
    response_model=AnalyzeAllOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Volver a analizar todos los audios",
)
async def analyze_all(request: Request, user: CurrentUser, manage: Manage) -> AnalyzeAllOut:
    """Los transcritos propios (superusuario: los de todos) con el diccionario de hoy."""
    return AnalyzeAllOut(count=await manage.request_analysis_all(user, client_ip(request)))


@router.post(
    "/{audio_id}/analyze",
    response_model=AudioOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Volver a analizar un audio",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def analyze_audio(
    audio_id: AudioId, request: Request, user: CurrentUser, manage: Manage
) -> AudioOut:
    """Con el diccionario de hoy, sin transcribir ni cobrar (409 si aún no está transcrito)."""
    audio = await manage.request_analysis(user, audio_id, client_ip(request))
    return AudioOut.of(audio, user.user_id)


@router.delete(
    "/{audio_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar un audio",
    responses=error_responses(status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND),
)
async def delete_audio(
    audio_id: AudioId, request: Request, user: CurrentUser, manage: Manage
) -> Response:
    """Borra el archivo, el texto y el audio (queda en la bitácora)."""
    await manage.delete(user, audio_id, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
