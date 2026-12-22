"""Endpoints ``/api/v1/audios``: subir, listar, ver, escuchar, mover, reintentar, analizar y borrar.

- ``GET    /audios/limits``: lo que se acepta (formatos, MB y minutos), los
  días de guarda y el motor de hoy (F7), para la zona de «Transcribir»;
- ``POST   /audios``: sube un audio. El cuerpo es el archivo tal cual
  (``Content-Type: audio/…``), no un formulario: así no hace falta otra
  biblioteca y se puede cortar en cuanto pasa del tope. El nombre va en el
  encabezado ``X-Audio-Name`` (codificado como URL), nunca en la dirección:
  las direcciones quedan en los registros de nginx y del gateway. La
  carpeta, si se eligió, va como ``?caseId=``;
- ``GET    /audios``: la lista, con filtros y cursor (``before``); cada audio
  trae su nivel de interés y sus temas (F4) y, desde la F7, el tema, la
  categoría y la valoración de la IA (``subject``, ``category``,
  ``aiLevel``); ``?interest=high`` o ``?interest=none`` filtran por el
  nivel del diccionario y ``?valuation=high`` (F9) por la valoración;
- ``GET    /audios/{id}``: un audio con su transcripción y su análisis
  (hallazgos con sus letras y su segundo, temas, nivel y resumen). Desde la
  F7, cada renglón trae sus palabras dudosas (``doubts``), el audio su tema,
  categoría y valoración de la IA (``subject``, ``category``, ``aiLevel``) y si espera volver a
  transcribirse (``redoPending``), y el análisis lo que dijo la IA
  (``insight``, ``null`` sin IA);
- ``GET    /audios/{id}/file``: el archivo para el reproductor; acepta
  ``Range`` (el reproductor salta a un segundo pidiendo un pedazo) y solo
  el primer pedazo queda en la bitácora. Un WAV de telefonía (GSM), AMR o
  3GP llega como MP3 (16/12/2026): el navegador no los toca;
- ``PATCH  /audios/{id}``: cambiar el nombre o la carpeta;
- ``POST   /audios/{id}/retry``: volver a intentar uno que falló;
- ``POST   /audios/{id}/analyze``: volver a analizarlo con el diccionario de
  hoy (no se transcribe ni se cobra otra vez);
- ``POST   /audios/analyze``: lo mismo con todos los transcritos (los propios;
  al superusuario, los de todos);
- ``POST   /audios/{id}/retranscribe``: volver a transcribirlo con el motor de
  hoy (F7): la dueña paga como uno nuevo; un superusuario, en uno ajeno, no;
- ``DELETE /audios/{id}``: borrar uno propio;
- ``PATCH  /audios/{id}/segments/{position}``: corregir a mano el texto o el
  hablante de un renglón (F7, parte 2; ``position`` empieza en 0, como el
  ``segment`` de los hallazgos). El cuerpo trae ``baseText``, el texto que
  la persona tenía en pantalla: si ya cambió, 409 ``segment_changed`` con lo
  que dice ahora en ``details``. 403 a quien lo ve sin poder cambiarlo, 409
  ``audio_busy`` si no está listo, 422 si el texto o el hablante no sirven;
- ``POST   /audios/{id}/segments/{position}/restore``: regresar ese renglón a
  lo que escribió la máquina (mismas respuestas). Las dos responden el
  renglón como quedó, con ``position`` y ``analysisPending``.
- ``POST   /audios/{id}/speakers/merge``: «Unir letras» (ADR-0008), con
  ``{"from": "C", "into": "A"}``: todos los renglones de ``from`` pasan a
  ``into`` como corrección a mano (mismos permisos y estados; 422
  ``invalid_speaker`` o ``same_speaker``; 409 ``speakers_changed`` si alguien
  movió renglones a la vez);
- ``POST   /audios/{id}/speakers/split``: «Separar», con ``{"letter": "C"}``:
  deshace la unión. Las dos responden ``lines``, ``positions`` y el
  ``detail`` del audio como quedó.
- ``POST   /audios/{id}/segments/{position}/join``: «Unir con el siguiente»
  (F8, ADR-0009), con ``{"baseText", "nextBaseText"}`` (lo que la persona
  tenía en pantalla en ese renglón y en el siguiente): los dos quedan en
  uno, con el hablante del primero, y los de abajo suben un lugar. 422
  ``no_next_segment`` si es el último; 409 ``segments_changed``;
- ``POST   /audios/{id}/segments/{position}/unjoin``: «Separar», con
  ``{"baseText"}``: deshace la última unión de ese renglón (422
  ``segment_not_joined`` si no estaba unido). Las dos responden
  ``position`` y el ``detail`` del audio como quedó.
- ``PUT    /audios/{id}/speakers/{letter}/name``: el nombre de un
  participante (16/12/2026), con ``{"name": "Juan Pérez"}``; vacío lo quita.
  Mismos permisos y estados; 422 ``invalid_speaker`` si la letra no habla o
  ``invalid_speaker_name``. Responde ``speakerNames`` como quedó; el detalle
  del audio también los trae.

Desde la F7 (parte 2), en el detalle cada renglón dice si se corrigió a mano
(``edited``, ``editedBy``, ``editedAt``, ``originalText``,
``originalSpeaker``) y cuándo cambió por última vez (``changedAt``: si es
posterior al análisis, lo de ese renglón no se marca), y el audio trae
``editedSegments`` (se pierden al volver a transcribir) y ``canEdit`` (dueña
o superusuario, y el audio listo).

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
from app.application.use_cases.corrections import (
    CorrectedSegment,
    CorrectTranscript,
    SegmentEdit,
    SegmentsJoined,
    SpeakersChanged,
)
from app.domain.access import AuthUser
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
from app.domain.corrections import MAX_SPEAKER_NAME_CHARS, SEGMENT_GROWTH_CHARS, can_edit
from app.domain.insight import (
    AiInsight,
    AiTopic,
    Confidence,
    CrimeCategory,
    Evidence,
    Mention,
    SpeakerProfile,
    SpeakerRole,
)
from app.domain.transcription import Doubt, Segment, shown_error

AudioId = Annotated[int, Path(ge=1)]
# transcript_segments.position es integer (0002).
SegmentPosition = Annotated[int, Path(ge=0, le=2**31 - 1)]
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
# Lo que puede traer el cuerpo antes de limpiarlo. El texto de la pantalla
# es el de un renglón de la máquina, que puede ser un monólogo entero:
# 240 minutos (el tope de AUDIO_MAX_MINUTES) a unas 1,200 letras por minuto
# de habla rápida caben en 300,000. El corregido puede crecer hasta
# max_segment_chars de ese renglón (su largo más SEGMENT_GROWTH_CHARS) y
# traer saltos de línea y espacios de sobra (por eso el doble); el tope
# exacto lo pone el dominio.
_MAX_BASE_CHARS = 300_000
_MAX_EDIT_CHARS = (_MAX_BASE_CHARS + SEGMENT_GROWTH_CHARS) * 2
# «A», «B»… y después de la Z, «A2»: ocho letras sobran.
_MAX_SPEAKER_CHARS = 8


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


def _category(code: str | None) -> CrimeCategory | None:
    # La base guarda el código que validó el CHECK; uno que esta versión no
    # conozca se muestra como «otro delito» en lugar de tumbar la lista.
    if code is None:
        return None
    try:
        return CrimeCategory(code)
    except ValueError:
        return CrimeCategory.OTHER_CRIME


def _ai_level(code: str | None) -> InterestLabel | None:
    # Una valoración que esta versión no conozca no se muestra: inventarle
    # una sería decir algo que el análisis no dijo.
    if code is None:
        return None
    try:
        return InterestLabel(code)
    except ValueError:
        return None


class AudioOut(_CamelModel):
    """Un audio de la lista.

    ``subject``, ``category`` y ``aiLevel`` son el tema, la categoría y la
    valoración que propuso la IA (vacío y ``null`` sin IA); ``redoPending``,
    si alguien pidió volver a transcribirlo y aún no termina (F7).
    """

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
    subject: str
    category: CrimeCategory | None
    ai_level: InterestLabel | None
    redo_pending: bool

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
            error=shown_error(audio.error),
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
            subject=audio.subject,
            category=_category(audio.category),
            ai_level=_ai_level(audio.ai_level),
            redo_pending=audio.redo_pending,
        )


class DoubtOut(_CamelModel):
    """Una palabra dudosa: sus letras en el texto del renglón y qué tan seguro estaba el motor."""

    start: int
    end: int
    probability: float

    @classmethod
    def of(cls, doubt: Doubt) -> "DoubtOut":
        """Del dominio a la respuesta."""
        return cls(start=doubt.start, end=doubt.end, probability=doubt.probability)


class SegmentOut(_CamelModel):
    """Lo que dijo un hablante, con sus palabras dudosas (F7; vacío si el motor no las da).

    ``text`` y ``speaker`` son lo vigente. Si alguien lo corrigió a mano (F7,
    parte 2), ``edited`` es ``true`` y trae quién (``editedBy``, su nombre),
    cuándo y lo que había escrito la máquina; si no, esos van en ``null``.
    ``changedAt`` es la última vez que una persona cambió su texto o su
    hablante, también al restaurar (``null`` si nunca): si es posterior al
    análisis, sus hallazgos son del texto de antes y no se marcan.
    ``joined`` (F8) dice cuántas uniones a mano lleva (0: ninguna); con una o
    más se puede separar.
    """

    speaker: str
    start: float
    end: float
    text: str
    doubts: list[DoubtOut]
    edited: bool
    edited_by: str | None
    edited_at: datetime | None
    original_text: str | None
    original_speaker: str | None
    changed_at: datetime | None
    joined: int

    @classmethod
    def of(cls, segment: Segment) -> "SegmentOut":
        """Del dominio a la respuesta."""
        edit = segment.edit
        return cls(
            speaker=segment.speaker,
            start=segment.start,
            end=segment.end,
            text=segment.text,
            doubts=[DoubtOut.of(d) for d in segment.doubts],
            edited=edit is not None,
            edited_by=edit.editor_name if edit else None,
            edited_at=edit.edited_at if edit else None,
            original_text=edit.original_text if edit else None,
            original_speaker=edit.original_speaker if edit else None,
            changed_at=segment.changed_at,
            joined=len(segment.joins),
        )


class CorrectedSegmentOut(SegmentOut):
    """Un renglón después de corregirlo o restaurarlo.

    ``position`` es su número (desde 0); ``analysisPending``, si el análisis
    quedó pedido para rehacerse con el texto nuevo.
    """

    position: int
    analysis_pending: bool

    @classmethod
    def of_result(cls, result: CorrectedSegment) -> "CorrectedSegmentOut":
        """Del caso de uso a la respuesta."""
        return cls(
            **SegmentOut.of(result.segment).model_dump(),
            position=result.position,
            analysis_pending=result.analysis_pending,
        )


class SegmentEditIn(_CamelModel):
    """Lo que se corrige de un renglón: el texto, el hablante o los dos.

    ``baseText`` y ``baseSpeaker`` son el texto y el hablante que la persona
    tenía en pantalla al empezar (el choque optimista revisa los dos).
    """

    text: str | None = Field(default=None, max_length=_MAX_EDIT_CHARS)
    speaker: str | None = Field(default=None, max_length=_MAX_SPEAKER_CHARS)
    base_text: str = Field(max_length=_MAX_BASE_CHARS)
    base_speaker: str = Field(max_length=_MAX_SPEAKER_CHARS)


class EvidenceOut(_CamelModel):
    """Una cita que sí está en la transcripción: su renglón (desde 0) y su segundo."""

    segment: int
    seconds: float
    quote: str

    @classmethod
    def of(cls, evidence: Evidence) -> "EvidenceOut":
        """Del dominio a la respuesta."""
        return cls(segment=evidence.segment, seconds=evidence.seconds, quote=evidence.quote)


class SubjectOut(_CamelModel):
    """El tema de la conversación (título vacío si la IA no lo dijo)."""

    title: str
    description: str


class SpeakerProfileOut(_CamelModel):
    """El papel de una voz según la IA (sin cita si la suya no estaba en el texto).

    ``sameAs`` es otra letra que posiblemente es la misma voz; ``null`` si no
    (y en los análisis de antes del 14/12/2026).
    """

    label: str
    role: SpeakerRole
    description: str
    alias: str | None
    alias_confidence: Confidence
    evidence: EvidenceOut | None
    same_as: str | None

    @classmethod
    def of(cls, profile: SpeakerProfile) -> "SpeakerProfileOut":
        """Del dominio a la respuesta."""
        return cls(
            label=profile.label,
            role=profile.role,
            description=profile.description,
            alias=profile.alias,
            alias_confidence=profile.alias_confidence,
            evidence=EvidenceOut.of(profile.evidence) if profile.evidence else None,
            same_as=profile.same_as,
        )


class AiTopicOut(_CamelModel):
    """Un tema para la fiscalía o una posible clave, con su cita."""

    category: CrimeCategory
    term: str
    meaning: str
    confidence: Confidence
    evidence: EvidenceOut

    @classmethod
    def of(cls, topic: AiTopic) -> "AiTopicOut":
        """Del dominio a la respuesta."""
        return cls(
            category=topic.category,
            term=topic.term,
            meaning=topic.meaning,
            confidence=topic.confidence,
            evidence=EvidenceOut.of(topic.evidence),
        )


class MentionOut(_CamelModel):
    """Un lugar o una hora que se dijeron, con su renglón (desde 0) y su segundo."""

    text: str
    segment: int
    seconds: float

    @classmethod
    def of(cls, mention: Mention) -> "MentionOut":
        """Del dominio a la respuesta."""
        return cls(text=mention.text, segment=mention.segment, seconds=mention.seconds)


class InsightOut(_CamelModel):
    """Lo que dijo la IA de la llamada, ya revisado contra el texto (F7).

    ``aiLevel`` es la valoración propia de la IA, aparte del nivel del
    diccionario; ``discarded``, cuántos datos de la IA no estaban en el texto.
    """

    subject: SubjectOut
    category: CrimeCategory
    ai_level: InterestLabel
    ai_level_reason: str
    speakers: list[SpeakerProfileOut]
    topics: list[AiTopicOut]
    code_suggestions: list[AiTopicOut]
    places: list[MentionOut]
    times: list[MentionOut]
    discarded: int

    @classmethod
    def of(cls, insight: AiInsight) -> "InsightOut":
        """Del dominio a la respuesta."""
        return cls(
            subject=SubjectOut(
                title=insight.subject.title, description=insight.subject.description
            ),
            category=insight.category,
            ai_level=insight.ai_level,
            ai_level_reason=insight.ai_level_reason,
            speakers=[SpeakerProfileOut.of(s) for s in insight.speakers],
            topics=[AiTopicOut.of(t) for t in insight.topics],
            code_suggestions=[AiTopicOut.of(t) for t in insight.code_suggestions],
            places=[MentionOut.of(m) for m in insight.places],
            times=[MentionOut.of(m) for m in insight.times],
            discarded=insight.discarded,
        )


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
    """El análisis de un audio (``insight``: lo de la IA, ``null`` sin IA)."""

    level: int
    label: InterestLabel
    summary: str
    summary_engine: str
    topics: list[TopicOut]
    findings: list[FindingOut]
    analyzed_at: datetime | None
    insight: InsightOut | None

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
            insight=InsightOut.of(analysis.insight) if analysis.insight else None,
        )


class AudioOfDetailOut(AudioOut):
    """El audio del detalle, con lo de la corrección a mano (F7, parte 2).

    ``editedSegments``: cuántos renglones se corrigieron (se pierden al volver
    a transcribir). ``canEdit``: si quien lo ve puede corregirlo ahora (es su
    dueña o un superusuario, y el audio está listo). ``joinedSegments`` (F8):
    cuántos renglones llevan una unión a mano (también se pierden).
    """

    edited_segments: int
    joined_segments: int
    can_edit: bool
    speaker_names: dict[str, str]


class AudioDetailOut(_CamelModel):
    """Un audio con su transcripción y su análisis (``null`` si aún no se analiza)."""

    audio: AudioOfDetailOut
    segments: list[SegmentOut]
    analysis: AnalysisOut | None

    @classmethod
    def of(cls, detail: AudioDetail, user: AuthUser) -> "AudioDetailOut":
        """Del dominio a la respuesta."""
        audio = AudioOut.of(detail.audio, user.user_id)
        return cls(
            audio=AudioOfDetailOut(
                **audio.model_dump(),
                edited_segments=detail.edited_segments,
                joined_segments=detail.joined_segments,
                can_edit=can_edit(detail.audio, user),
                speaker_names=dict(detail.audio.speaker_names),
            ),
            segments=[SegmentOut.of(s) for s in detail.segments],
            analysis=AnalysisOut.of(detail.analysis) if detail.analysis else None,
        )


class SegmentJoinIn(_CamelModel):
    """«Unir con el siguiente»: lo que la persona tenía en pantalla en los dos renglones."""

    base_text: str = Field(max_length=_MAX_BASE_CHARS)
    next_base_text: str = Field(max_length=_MAX_BASE_CHARS)


class SegmentUnjoinIn(_CamelModel):
    """«Separar»: lo que la persona tenía en pantalla en el renglón unido."""

    base_text: str = Field(max_length=_MAX_BASE_CHARS * 2)


class SegmentsJoinedOut(_CamelModel):
    """El audio después de unir dos renglones o de separarlos.

    ``position``: el renglón que quedó unido o el primero de los dos que
    regresaron; ``detail``: el audio como quedó, igual que ``GET /audios/{id}``.
    """

    position: int
    detail: AudioDetailOut

    @classmethod
    def of(cls, result: SegmentsJoined, user: AuthUser) -> "SegmentsJoinedOut":
        """Del caso de uso a la respuesta."""
        return cls(position=result.position, detail=AudioDetailOut.of(result.detail, user))


class SpeakerMergeIn(_CamelModel):
    """«Unir letras»: todos los renglones de ``from`` pasan a ``into``."""

    from_: str = Field(alias="from", max_length=_MAX_SPEAKER_CHARS)
    into: str = Field(max_length=_MAX_SPEAKER_CHARS)


class SpeakerSplitIn(_CamelModel):
    """«Separar»: los renglones que eran de ``letter`` regresan a ella."""

    letter: str = Field(max_length=_MAX_SPEAKER_CHARS)


class SpeakerNameIn(_CamelModel):
    """El nombre de un participante; vacío se lo quita.

    El tope de aquí solo corta un cuerpo enorme; el de verdad
    (``MAX_SPEAKER_NAME_CHARS``) lo revisa el dominio, con su mensaje.
    """

    name: str = Field(max_length=MAX_SPEAKER_NAME_CHARS * 4)


class SpeakerNamesOut(_CamelModel):
    """Los nombres de los participantes como quedaron («A» → «Juan Pérez»)."""

    speaker_names: dict[str, str]


class SpeakersChangedOut(_CamelModel):
    """El audio después de unir o separar letras.

    ``lines``: cuántos renglones cambiaron de letra (0: nada que hacer);
    ``positions``: cuáles; ``detail``: el audio como quedó, igual que
    ``GET /audios/{id}`` (la pantalla lo pone tal cual, sin volver a pedirlo).
    """

    lines: int
    positions: list[int]
    detail: AudioDetailOut

    @classmethod
    def of(cls, result: SpeakersChanged, user: AuthUser) -> "SpeakersChangedOut":
        """Del caso de uso a la respuesta."""
        return cls(
            lines=result.lines,
            positions=list(result.positions),
            detail=AudioDetailOut.of(result.detail, user),
        )


class AudioPageOut(_CamelModel):
    """Una página de la lista."""

    items: list[AudioOut]
    next_before: int | None = Field(description="Para pedir la siguiente página (before=…).")


class AnalyzeAllOut(_CamelModel):
    """Cuántos audios quedaron pedidos para volver a analizar."""

    count: int


class AudioLimitsOut(_CamelModel):
    """Lo que se acepta al subir y el motor de hoy (F7; solo con sesión, no en ``/app-config``)."""

    max_mb: int
    max_minutes: int
    retention_days: int
    extensions: list[str]
    engine: str
    separates_speakers: bool = Field(
        description="Si el motor de hoy separa hablantes (Whisper y el de prueba no)."
    )


class AudioUpdateIn(_CamelModel):
    """Lo que se cambia de un audio (lo que no venga se queda igual)."""

    name: str | None = Field(default=None, max_length=MAX_NAME_CHARS * 2)
    case_id: int | None = Field(default=None, ge=1, le=_MAX_ID)


def get_audios(request: Request) -> ManageAudios:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    manage: ManageAudios = request.app.state.audios
    return manage


Manage = Annotated[ManageAudios, Depends(get_audios)]


def get_corrections(request: Request) -> CorrectTranscript:
    """La corrección a mano armada al arrancar (las pruebas la reemplazan)."""
    correct: CorrectTranscript = request.app.state.corrections
    return correct


Correct = Annotated[CorrectTranscript, Depends(get_corrections)]


@router.get("/limits", response_model=AudioLimitsOut, summary="Lo que se acepta al subir")
async def audio_limits(user: CurrentUser, manage: Manage) -> AudioLimitsOut:
    """Formatos, megabytes y minutos máximos, días que se guarda el archivo y el motor."""
    del user
    limits = manage.settings.limits
    return AudioLimitsOut(
        max_mb=limits.max_bytes // (1024 * 1024),
        max_minutes=int(limits.max_seconds // 60),
        retention_days=manage.settings.retention_days,
        extensions=sorted(AUDIO_TYPES),
        engine=manage.settings.engine,
        separates_speakers=manage.settings.separates_speakers,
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
    valuation: Annotated[list[InterestLabel] | None, Query()] = None,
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
        valuation=frozenset(valuation or ()),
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
    return AudioDetailOut.of(await manage.get(user, audio_id), user)


@router.get(
    "/{audio_id}/file",
    summary="Escuchar el audio",
    response_class=Response,
    responses={
        **error_responses(status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT),
        200: {"content": {"audio/*": {}}, "description": "El audio (MP3 si su códec no se toca)"},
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
    """El audio para el reproductor (409 si ya se borró por antigüedad); acepta ``Range``.

    Un WAV de telefonía (GSM), AMR o 3GP llega como MP3: el navegador no los toca.
    """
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


@router.post(
    "/{audio_id}/retranscribe",
    response_model=AudioOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Volver a transcribir un audio con el motor de hoy",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def retranscribe_audio(
    audio_id: AudioId, request: Request, user: CurrentUser, manage: Manage
) -> AudioOut:
    """La dueña (cobra como uno nuevo) o un superusuario (sin cobro en uno ajeno).

    409 si no está listo, si ya se borró su archivo o si no alcanzan los créditos.
    """
    audio = await manage.retranscribe(user, audio_id, client_ip(request))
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


@router.patch(
    "/{audio_id}/segments/{position}",
    response_model=CorrectedSegmentOut,
    summary="Corregir a mano un renglón",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def edit_segment(  # noqa: PLR0913 - la ruta, el cuerpo y las dependencias
    *,
    audio_id: AudioId,
    position: SegmentPosition,
    body: SegmentEditIn,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> CorrectedSegmentOut:
    """El texto o el hablante; el original de la máquina se conserva y el análisis se rehace.

    409 ``segment_changed`` si alguien más lo cambió (``details`` trae
    ``current_text`` y ``current_speaker``) o ``audio_busy`` si no está listo.
    """
    wanted = SegmentEdit(
        text=body.text,
        speaker=body.speaker,
        base_text=body.base_text,
        base_speaker=body.base_speaker,
    )
    result = await correct.edit(user, audio_id, position, wanted, client_ip(request))
    return CorrectedSegmentOut.of_result(result)


@router.post(
    "/{audio_id}/segments/{position}/restore",
    response_model=CorrectedSegmentOut,
    summary="Restaurar el original de un renglón",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def restore_segment(
    audio_id: AudioId,
    position: SegmentPosition,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> CorrectedSegmentOut:
    """Regresa el texto y el hablante de la máquina (si no estaba corregido, no cambia nada)."""
    result = await correct.restore(user, audio_id, position, client_ip(request))
    return CorrectedSegmentOut.of_result(result)


@router.post(
    "/{audio_id}/segments/{position}/join",
    response_model=SegmentsJoinedOut,
    summary="Unir un renglón con el siguiente",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def join_segments(  # noqa: PLR0913 - la ruta, el cuerpo y las dependencias
    *,
    audio_id: AudioId,
    position: SegmentPosition,
    body: SegmentJoinIn,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> SegmentsJoinedOut:
    """El renglón y el que le sigue quedan en uno, con el hablante del primero.

    Lo de antes de unir se conserva y se puede separar; el análisis se
    rehace. 422 ``no_next_segment`` si es el último renglón; 409
    ``segments_changed`` si alguno ya no dice lo que había en pantalla o
    ``audio_busy`` si no está listo.
    """
    base = (body.base_text, body.next_base_text)
    result = await correct.join(user, audio_id, position, base, client_ip(request))
    return SegmentsJoinedOut.of(result, user)


@router.post(
    "/{audio_id}/segments/{position}/unjoin",
    response_model=SegmentsJoinedOut,
    summary="Separar un renglón unido",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def unjoin_segment(  # noqa: PLR0913 - la ruta, el cuerpo y las dependencias
    *,
    audio_id: AudioId,
    position: SegmentPosition,
    body: SegmentUnjoinIn,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> SegmentsJoinedOut:
    """Deshace la última unión: los dos renglones regresan como estaban.

    Lo que se corrigió después en el renglón unido se pierde. 422
    ``segment_not_joined`` si no estaba unido; 409 ``segments_changed`` o
    ``audio_busy``.
    """
    result = await correct.unjoin(user, audio_id, position, body.base_text, client_ip(request))
    return SegmentsJoinedOut.of(result, user)


@router.post(
    "/{audio_id}/speakers/merge",
    response_model=SpeakersChangedOut,
    summary="Unir dos letras de hablante",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def merge_speakers(
    audio_id: AudioId,
    body: SpeakerMergeIn,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> SpeakersChangedOut:
    """Todos los renglones de ``from`` pasan a ``into`` como corrección a mano.

    Cada renglón conserva lo de la máquina y se puede restaurar; las letras no
    se vuelven a nombrar. 422 ``invalid_speaker`` si una letra no tiene
    renglones o ``same_speaker`` si son la misma; 409 ``audio_busy`` o
    ``speakers_changed`` (alguien más movió renglones de esas letras a la vez).
    """
    result = await correct.merge(user, audio_id, body.from_, body.into, client_ip(request))
    return SpeakersChangedOut.of(result, user)


@router.post(
    "/{audio_id}/speakers/split",
    response_model=SpeakersChangedOut,
    summary="Separar una letra unida",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def split_speaker(
    audio_id: AudioId,
    body: SpeakerSplitIn,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> SpeakersChangedOut:
    """Deshace «Unir letras»: regresa a ``letter`` los renglones que eran suyos.

    Solo cambia el hablante (una corrección del texto se queda). Si no hay
    nada que regresar, responde ``lines: 0`` sin cambiar nada. 422
    ``invalid_speaker`` si esa letra no es de este audio.
    """
    result = await correct.split(user, audio_id, body.letter, client_ip(request))
    return SpeakersChangedOut.of(result, user)


@router.put(
    "/{audio_id}/speakers/{letter}/name",
    response_model=SpeakerNamesOut,
    summary="Ponerle nombre a un participante",
    responses=error_responses(
        status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND, status.HTTP_409_CONFLICT
    ),
)
async def name_speaker(  # noqa: PLR0913 - la ruta, el cuerpo y las dependencias
    *,
    audio_id: AudioId,
    letter: Annotated[str, Path(max_length=_MAX_SPEAKER_CHARS)],
    body: SpeakerNameIn,
    request: Request,
    user: CurrentUser,
    correct: Correct,
) -> SpeakerNamesOut:
    """Le pone a una letra el nombre del participante («Juan Pérez»), o se lo quita.

    No cambia renglones ni rehace el análisis. 422 ``invalid_speaker`` si la
    letra no habla en el audio o ``invalid_speaker_name`` si el nombre es muy
    largo o trae caracteres invisibles; 409 ``audio_busy`` si no está listo.
    """
    audio = await correct.name_speaker(user, audio_id, letter, body.name, client_ip(request))
    return SpeakerNamesOut(speaker_names=dict(audio.speaker_names))
