"""Audios y carpetas inventados para las pruebas de los reportes (F5).

Un audio con dos renglones, tres hallazgos de dos temas y su resumen; uno
que falló (sin texto) y una carpeta con notas. Los textos llevan ñ,
acentos y comillas para revisar que el PDF y el HTML los escriban bien.
Desde la F7, ``with_insight()`` le agrega lo que diría la IA (tema, papeles,
temas, una posible clave, un lugar) y una palabra dudosa del motor.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from app.application.ports.reports import ReportData
from app.domain.analysis import AudioAnalysis, FindingView, InterestLabel, TopicResult
from app.domain.audios import Audio, AudioDetail, AudioStatus
from app.domain.cases import Case, CaseStatus
from app.domain.insight import (
    INSIGHT_VERSION,
    AiInsight,
    AiTopic,
    Confidence,
    ConversationSubject,
    CrimeCategory,
    Evidence,
    Mention,
    SpeakerProfile,
    SpeakerRole,
)
from app.domain.reports import ReportKind
from app.domain.transcription import Doubt, Segment

WHEN = datetime(2026, 12, 9, 20, 30, tzinfo=UTC)
FIRST = "¿Ya llegó el pollo? Mañana pagas la cuota."
SECOND = "Sí, lo tenemos en la casa de seguridad."
SUMMARY = "Hablan de una entrega («el pollo») y de cobrar la cuota."


def _finding(segment: int, text: str, term: str, meaning: str, topic: TopicResult) -> FindingView:
    start = text.index(term)
    return FindingView(
        segment=segment,
        start=start,
        end=start + len(term),
        seconds=1.5 + segment * 4,
        term=term,
        meaning=meaning,
        topic_id=topic.topic_id,
        topic_name=topic.name,
        color=topic.color,
    )


NARCO = TopicResult(1, "Narcotráfico", "violet", 1, 1, 39)
EXTORSION = TopicResult(2, "Extorsión y secuestro", "amber", 2, 2, 70)
ANALYSIS = AudioAnalysis(
    level=82,
    label=InterestLabel.HIGH,
    summary=SUMMARY,
    summary_engine="extractivo",
    topics=(NARCO, EXTORSION),
    findings=(
        _finding(0, FIRST, "el pollo", "Cocaína", NARCO),
        _finding(0, FIRST, "cuota", "Pago por dejar trabajar", EXTORSION),
        _finding(1, SECOND, "casa de seguridad", "Donde tienen a alguien", EXTORSION),
    ),
    analyzed_at=WHEN,
)
SEGMENTS = (Segment("A", 0.0, 3.2, FIRST), Segment("B", 4.0, 7.5, SECOND))


def audio(
    audio_id: int = 1,
    *,
    name: str = "llamada ñandú 01.wav",
    status: AudioStatus = AudioStatus.DONE,
    case_id: int | None = 7,
    user_id: int = 2,
    minutes_later: int = 0,
) -> Audio:
    """Un audio de Ana, ya transcrito si no se pide otra etapa."""
    done = status is AudioStatus.DONE
    return Audio(
        id=audio_id,
        user_id=user_id,
        owner_name="Ana Pérez",
        case_id=case_id,
        name=name,
        mime_type="audio/wav",
        size_bytes=812_000,
        duration_seconds=72,
        status=status,
        cost=2,
        engine="whisper/large-v3" if done else "",
        language="es" if done else "",
        speakers=2 if done else 0,
        error="" if done else "El motor no pudo con el audio.",
        attempts=1,
        created_at=WHEN + timedelta(minutes=minutes_later),
        finished_at=WHEN if done else None,
        purge_at=WHEN + timedelta(days=90),
        file_deleted_at=None,
        interest_level=82 if done else None,
        interest_label=InterestLabel.HIGH if done else None,
        topics=(NARCO, EXTORSION) if done else (),
        finding_count=3 if done else 0,
    )


def detail(
    audio_id: int = 1,
    *,
    analysis: bool = True,
    name: str = "llamada ñandú 01.wav",
    status: AudioStatus = AudioStatus.DONE,
    minutes_later: int = 0,
) -> AudioDetail:
    """Un audio con su texto y, si se pide, su análisis."""
    found = audio(audio_id, name=name, status=status, minutes_later=minutes_later)
    if found.status is not AudioStatus.DONE:
        return AudioDetail(found, ())
    return AudioDetail(found, SEGMENTS, ANALYSIS if analysis else None)


def case(case_id: int = 7, *, audio_count: int = 2) -> Case:
    """La carpeta de Ana, con notas de dos párrafos."""
    return Case(
        id=case_id,
        user_id=2,
        owner_name="Ana Pérez",
        name="Robo «Polanco»",
        notes="Llamadas del 8 de diciembre.\n\nFalta pedir el resto.",
        status=CaseStatus.OPEN,
        audio_count=audio_count,
        shared_with=(),
        created_at=WHEN,
        updated_at=WHEN,
    )


def audio_report(found: AudioDetail | None = None) -> ReportData:
    """El reporte de un audio (el de ``detail()`` si no se da otro)."""
    shown = found or detail()
    return ReportData(
        kind=ReportKind.AUDIO,
        title=shown.audio.name,
        case=case(),
        audios=(shown,),
        total_audios=1,
        generated_at=WHEN,
        generated_by="Ana Pérez",
    )


def case_report(total: int = 2) -> ReportData:
    """El reporte de la carpeta: un audio listo y uno que falló."""
    failed = detail(2, name="falló.ogg", status=AudioStatus.FAILED, minutes_later=5)
    return ReportData(
        kind=ReportKind.CASE,
        title=case().name,
        case=case(audio_count=total),
        audios=(detail(), failed),
        total_audios=total,
        generated_at=WHEN,
        generated_by="Ana Pérez",
    )


def without_analysis() -> AudioDetail:
    """Un audio listo al que todavía no le toca el análisis."""
    found = detail(analysis=False)
    return replace(found, audio=replace(found.audio, interest_level=None, interest_label=None))


INSIGHT = AiInsight(
    version=INSIGHT_VERSION,
    subject=ConversationSubject(
        "Cobro de cuota por una entrega", "Uno pregunta por «el pollo» y exige la cuota."
    ),
    category=CrimeCategory.EXTORTION_KIDNAPPING,
    ai_level=InterestLabel.HIGH,
    ai_level_reason="Habla de cobrar una cuota.",
    speakers=(
        SpeakerProfile("A", SpeakerRole.CALLER, "Cobra la cuota.", "Chuy", Confidence.LOW, None),
    ),
    topics=(
        AiTopic(
            CrimeCategory.EXTORTION_KIDNAPPING,
            "la cuota",
            "Pago por dejar trabajar",
            Confidence.HIGH,
            Evidence(0, 0.0, "Mañana pagas la cuota."),
        ),
    ),
    code_suggestions=(
        AiTopic(
            CrimeCategory.DRUG_TRAFFICKING,
            "el pollo",
            "Droga",
            Confidence.MEDIUM,
            Evidence(0, 0.0, "¿Ya llegó el pollo?"),
        ),
    ),
    places=(Mention("la casa de seguridad", 1, 4.0),),
    times=(),
    discarded=2,
)


def with_insight() -> AudioDetail:
    """El audio de ``detail()`` con lo que dijo la IA y una palabra dudosa («Sí»)."""
    found = detail()
    assert found.analysis is not None
    second = replace(SEGMENTS[1], doubts=(Doubt(0, 2, 0.31),))
    return replace(
        found,
        segments=(SEGMENTS[0], second),
        analysis=replace(found.analysis, insight=INSIGHT, summary_engine="openai/gpt-6-luna"),
    )
