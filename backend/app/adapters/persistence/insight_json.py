"""El análisis de la IA y las palabras dudosas como JSONB (F7, migración 0004).

- ``analyses.insight``: el ``AiInsight`` en snake_case con ``version: 1``
  (la forma de la especificación F7, B.5; la base revisa su forma con un CHECK).
  ``same_as`` va dentro de cada hablante (el CHECK no mira adentro de las
  listas, así que no hizo falta migración); un análisis de antes no lo trae y
  se lee como ``None``. ``clock_echoes`` y ``discarded_by_list`` no se
  guardan: solo van al log.
- ``transcript_segments.doubts``: ``[{"start", "end", "probability"}]``.
- ``transcript_segments.joined_parts`` (F8, migración 0007): por cada unión a
  mano, los dos renglones como estaban (``{"head", "absorbed"}``, cada uno
  con su texto, hablante, tiempos, dudas, corrección y uniones propias).

Leer es tolerante: un elemento mal formado se salta, un valor desconocido se
vuelve el más prudente (otro delito, papel desconocido, confianza baja) y
nunca lanza. Así un análisis viejo o tocado a mano no tumba el detalle del
audio.

Lo usa ``audios_repository.py``. No hace: no lee ni escribe la base.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from app.domain.analysis import InterestLabel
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
from app.domain.transcription import Doubt, Join, ManualEdit, Segment


def _evidence(evidence: Evidence) -> dict[str, Any]:
    return {"segment": evidence.segment, "seconds": evidence.seconds, "quote": evidence.quote}


def _topic(topic: AiTopic) -> dict[str, Any]:
    return {
        "category": str(topic.category),
        "term": topic.term,
        "meaning": topic.meaning,
        "confidence": str(topic.confidence),
        "evidence": _evidence(topic.evidence),
    }


def _mention(mention: Mention) -> dict[str, Any]:
    return {"text": mention.text, "segment": mention.segment, "seconds": mention.seconds}


def insight_to_json(insight: AiInsight | None) -> str | None:
    """El análisis de la IA como JSON para ``analyses.insight``.

    Args:
        insight: El análisis revisado, o ``None``.

    Returns:
        El JSON (con acentos tal cual), o ``None`` si no hay análisis.
    """
    if insight is None:
        return None
    data = {
        "version": insight.version,
        "subject": {"title": insight.subject.title, "description": insight.subject.description},
        "category": str(insight.category),
        "ai_level": str(insight.ai_level),
        "ai_level_reason": insight.ai_level_reason,
        "speakers": [
            {
                "label": s.label,
                "role": str(s.role),
                "description": s.description,
                "alias": s.alias,
                "alias_confidence": str(s.alias_confidence),
                "evidence": _evidence(s.evidence) if s.evidence else None,
                "same_as": s.same_as,
            }
            for s in insight.speakers
        ],
        "topics": [_topic(t) for t in insight.topics],
        "code_suggestions": [_topic(t) for t in insight.code_suggestions],
        "places": [_mention(m) for m in insight.places],
        "times": [_mention(m) for m in insight.times],
        "discarded": insight.discarded,
    }
    return json.dumps(data, ensure_ascii=False)


class _MalformedError(Exception):
    """Un elemento que no tiene la forma esperada (se salta)."""


def _text(raw: Mapping[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str):
        raise _MalformedError
    return value


def _int(raw: Mapping[str, Any], key: str) -> int:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise _MalformedError
    return value


def _float(raw: Mapping[str, Any], key: str) -> float:
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _MalformedError
    return float(value)


def _enum[E: CrimeCategory | SpeakerRole | Confidence | InterestLabel](
    kind: type[E], value: object, default: E
) -> E:
    try:
        return kind(str(value))
    except ValueError:
        return default


def _read_evidence(raw: object) -> Evidence:
    if not isinstance(raw, dict):
        raise _MalformedError
    return Evidence(_int(raw, "segment"), _float(raw, "seconds"), _text(raw, "quote"))


def _read_speaker(raw: Mapping[str, Any]) -> SpeakerProfile:
    alias = raw.get("alias")
    evidence = raw.get("evidence")
    same_as = raw.get("same_as")
    return SpeakerProfile(
        label=_text(raw, "label"),
        role=_enum(SpeakerRole, raw.get("role"), SpeakerRole.UNKNOWN),
        description=_text(raw, "description"),
        alias=alias if isinstance(alias, str) else None,
        alias_confidence=_enum(Confidence, raw.get("alias_confidence"), Confidence.LOW),
        evidence=None if evidence is None else _read_evidence(evidence),
        same_as=same_as if isinstance(same_as, str) and same_as else None,
    )


def _read_topic(raw: Mapping[str, Any]) -> AiTopic:
    return AiTopic(
        category=_enum(CrimeCategory, raw.get("category"), CrimeCategory.OTHER_CRIME),
        term=_text(raw, "term"),
        meaning=_text(raw, "meaning"),
        confidence=_enum(Confidence, raw.get("confidence"), Confidence.LOW),
        evidence=_read_evidence(raw.get("evidence")),
    )


def _read_mention(raw: Mapping[str, Any]) -> Mention:
    return Mention(_text(raw, "text"), _int(raw, "segment"), _float(raw, "seconds"))


def _items[T](raw: object, read: Callable[[Mapping[str, Any]], T]) -> tuple[T, ...]:
    if not isinstance(raw, list):
        return ()
    items: list[T] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            items.append(read(item))
        except _MalformedError:
            continue
    return tuple(items)


def _loaded(raw: object) -> object:
    # psycopg entrega el jsonb ya leído; un texto también se acepta.
    if isinstance(raw, str | bytes):
        try:
            return json.loads(raw)
        except ValueError:
            return None
    return raw


def insight_from_json(raw: object) -> AiInsight | None:
    """El análisis de la IA guardado, leído con tolerancia.

    Args:
        raw: El valor de ``analyses.insight`` (diccionario o texto JSON).

    Returns:
        El análisis, o ``None`` si no hay o no es de la versión 1. Nunca lanza.
    """
    data = _loaded(raw)
    if not isinstance(data, dict) or data.get("version") != INSIGHT_VERSION:
        return None
    subject = data.get("subject")
    subject = subject if isinstance(subject, dict) else {}
    title, description = subject.get("title"), subject.get("description")
    discarded = data.get("discarded")
    reason = data.get("ai_level_reason")
    return AiInsight(
        version=INSIGHT_VERSION,
        subject=ConversationSubject(
            title if isinstance(title, str) else "",
            description if isinstance(description, str) else "",
        ),
        category=_enum(CrimeCategory, data.get("category"), CrimeCategory.OTHER_CRIME),
        ai_level=_enum(InterestLabel, data.get("ai_level"), InterestLabel.NONE),
        ai_level_reason=reason if isinstance(reason, str) else "",
        speakers=_items(data.get("speakers"), _read_speaker),
        topics=_items(data.get("topics"), _read_topic),
        code_suggestions=_items(data.get("code_suggestions"), _read_topic),
        places=_items(data.get("places"), _read_mention),
        times=_items(data.get("times"), _read_mention),
        discarded=discarded if isinstance(discarded, int) and discarded >= 0 else 0,
    )


def doubts_to_json(doubts: Iterable[Doubt]) -> str:
    """Las palabras dudosas de un renglón como JSON para ``transcript_segments.doubts``.

    Args:
        doubts: Las dudas del renglón.

    Returns:
        Una lista JSON (vacía si no hay dudas).
    """
    return json.dumps(
        [{"start": d.start, "end": d.end, "probability": d.probability} for d in doubts]
    )


def _read_doubt(raw: Mapping[str, Any]) -> Doubt:
    start, end, probability = _int(raw, "start"), _int(raw, "end"), _float(raw, "probability")
    if not 0 <= start < end or not 0.0 <= probability <= 1.0:
        raise _MalformedError
    return Doubt(start, end, probability)


def doubts_from_json(raw: object) -> tuple[Doubt, ...]:
    """Las palabras dudosas guardadas, leídas con tolerancia.

    Args:
        raw: El valor de ``transcript_segments.doubts``.

    Returns:
        Las dudas bien formadas; nunca lanza.
    """
    return _items(_loaded(raw), _read_doubt)


# --- uniones a mano (F8, ADR-0009) ------------------------------------------------------


def _segment_state(segment: Segment) -> dict[str, Any]:
    """Un renglón como estaba antes de unirlo, para ``joined_parts``."""
    edit = segment.edit
    return {
        "speaker": segment.speaker,
        "start": segment.start,
        "end": segment.end,
        "text": segment.text,
        "doubts": [
            {"start": d.start, "end": d.end, "probability": d.probability} for d in segment.doubts
        ],
        "edit": None
        if edit is None
        else {
            "by": edit.editor_id,
            "at": edit.edited_at.isoformat(),
            "text": edit.original_text,
            "speaker": edit.original_speaker,
        },
        "changed_at": segment.changed_at.isoformat() if segment.changed_at else None,
        "joins": [_join_state(join) for join in segment.joins],
    }


def _join_state(join: Join) -> dict[str, Any]:
    return {"head": _segment_state(join.head), "absorbed": _segment_state(join.absorbed)}


def joins_to_json(joins: Iterable[Join]) -> str:
    """Las uniones de un renglón como JSON para ``transcript_segments.joined_parts``.

    Args:
        joins: Sus uniones, de la primera a la última.

    Returns:
        Una lista JSON (vacía si el renglón no está unido). Lleva los textos
        de antes de unir: nunca va a un log.
    """
    return json.dumps([_join_state(join) for join in joins], ensure_ascii=False)


def _moment(raw: object) -> datetime:
    if not isinstance(raw, str):
        raise _MalformedError
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        raise _MalformedError from None


def _read_edit(raw: object) -> ManualEdit | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _MalformedError
    return ManualEdit(
        editor_id=_int(raw, "by"),
        editor_name="",
        edited_at=_moment(raw.get("at")),
        original_text=_text(raw, "text"),
        original_speaker=_text(raw, "speaker"),
    )


def _read_segment_state(raw: object) -> Segment:
    if not isinstance(raw, dict):
        raise _MalformedError
    changed_at = raw.get("changed_at")
    return Segment(
        speaker=_text(raw, "speaker"),
        start=_float(raw, "start"),
        end=_float(raw, "end"),
        text=_text(raw, "text"),
        doubts=_items(raw.get("doubts"), _read_doubt),
        edit=_read_edit(raw.get("edit")),
        changed_at=None if changed_at is None else _moment(changed_at),
        joins=_items(raw.get("joins"), _read_join),
    )


def _read_join(raw: Mapping[str, Any]) -> Join:
    return Join(_read_segment_state(raw.get("head")), _read_segment_state(raw.get("absorbed")))


def joins_from_json(raw: object) -> tuple[Join, ...]:
    """Las uniones guardadas de un renglón, leídas con tolerancia.

    Args:
        raw: El valor de ``transcript_segments.joined_parts``.

    Returns:
        Las uniones bien formadas, de la primera a la última; nunca lanza.
    """
    return _items(_loaded(raw), _read_join)
