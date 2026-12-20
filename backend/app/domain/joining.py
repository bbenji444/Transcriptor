"""Las reglas de unir dos renglones seguidos y separarlos (F8; ADR-0009).

La máquina a veces parte en dos la oración de una misma persona (y a veces
le pone cada mitad a una letra distinta). «Unir con el siguiente» deja los
dos renglones en uno; «Separar» los regresa como estaban.

Aquí vive lo que no depende de la base ni de HTTP:

- cómo queda el renglón unido (``join_segments``): el texto de los dos con
  un espacio, del inicio del primero al fin del segundo, con el hablante del
  primero, las palabras dudosas de los dos y lo que escribió la máquina a
  salvo (``Segment.joins`` guarda los dos renglones como estaban);
- cómo regresan al separar (``unjoin_segment``): tal como estaban antes de
  unirlos; lo que se haya corregido después en el renglón unido se pierde;
- cómo se recorre lo demás: los renglones de abajo cambian de número, así
  que los hallazgos y las citas del análisis se reacomodan
  (``findings_after_join``, ``insight_after_join`` y sus pares de separar)
  para seguir apuntando a su renglón mientras el análisis se rehace.

Las letras de los hablantes no se vuelven a nombrar (ADR-0008): si una letra
se queda sin renglones, deja de salir en la lista y las demás siguen igual.

No hace: no guarda ni anota en la bitácora (``CorrectTranscript``).
"""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime

from app.domain.analysis import FindingView
from app.domain.corrections import machine_speaker
from app.domain.errors import ConflictError, InvalidRequestError
from app.domain.insight import AiInsight, AiTopic, Evidence, Mention, SpeakerProfile
from app.domain.transcription import Doubt, Join, ManualEdit, Segment

# Lo que va entre los dos textos al unirlos.
JOINER = " "


class NoNextSegmentError(InvalidRequestError):
    """Se pidió unir el último renglón: no hay siguiente."""

    code = "no_next_segment"


class NotJoinedError(InvalidRequestError):
    """Se pidió separar un renglón que no está unido."""

    code = "segment_not_joined"


class SegmentsChangedError(ConflictError):
    """Alguien más cambió esos renglones mientras se unían o separaban.

    No se escribe nada; la pantalla vuelve a pedir el audio.
    """

    code = "segments_changed"


def _machine_text(segment: Segment) -> str:
    """Lo que escribió la máquina en un renglón (lo de hoy si nadie lo corrigió)."""
    return segment.edit.original_text if segment.edit else segment.text


def _joined_edit(head: Segment, absorbed: Segment, text: str) -> ManualEdit | None:
    """La corrección a mano del renglón unido, si alguna de sus partes la traía.

    El original del unido es el original de los dos, con el mismo espacio, y
    la letra que la máquina le puso al primero. Si con eso el renglón unido
    queda igual que su original (por ejemplo, al segundo solo se le había
    cambiado la letra), no cuenta como corregido: ya lleva «unido a mano».
    """
    edits = [edit for edit in (head.edit, absorbed.edit) if edit is not None]
    if not edits:
        return None
    original_text = _machine_text(head) + JOINER + _machine_text(absorbed)
    original_speaker = machine_speaker(head)
    if original_text == text and original_speaker == head.speaker:
        return None
    last = max(edits, key=lambda edit: edit.edited_at)
    return ManualEdit(
        last.editor_id, last.editor_name, last.edited_at, original_text, original_speaker
    )


def join_segments(head: Segment, absorbed: Segment, when: datetime) -> Segment:
    """Dos renglones seguidos vueltos uno.

    Args:
        head: El primero (se queda, con su hablante).
        absorbed: El siguiente (su texto pasa al primero).
        when: Cuándo se unen.

    Returns:
        El renglón unido: del inicio del primero al fin del segundo, con el
        texto de los dos separado por un espacio, las dudas de los dos y, en
        ``joins``, los dos renglones como estaban.

    Example:
        >>> a = Segment("A", 0.0, 1.0, "Te veo en")
        >>> b = Segment("B", 1.0, 2.0, "la bodega.")
        >>> joined = join_segments(a, b, datetime(2026, 12, 19))
        >>> (joined.speaker, joined.end, joined.text, len(joined.joins))
        ('A', 2.0, 'Te veo en la bodega.', 1)
    """
    text = head.text + JOINER + absorbed.text
    offset = len(head.text) + len(JOINER)
    moved = tuple(
        Doubt(doubt.start + offset, doubt.end + offset, doubt.probability)
        for doubt in absorbed.doubts
    )
    return Segment(
        speaker=head.speaker,
        start=head.start,
        end=max(head.end, absorbed.end),
        text=text,
        doubts=head.doubts + moved,
        edit=_joined_edit(head, absorbed, text),
        changed_at=when,
        joins=(*head.joins, Join(replace(head, joins=()), absorbed)),
    )


def unjoin_segment(joined: Segment, when: datetime) -> tuple[Segment, Segment]:
    """Deshace la última unión de un renglón.

    Args:
        joined: El renglón unido.
        when: Cuándo se separa.

    Returns:
        Los dos renglones como estaban antes de unirlos (el primero conserva
        las uniones anteriores, si las había). Lo que se corrigió después en
        el renglón unido no pasa a ninguno.

    Raises:
        NotJoinedError: Si el renglón no está unido.
    """
    if not joined.joins:
        msg = "Ese renglón no está unido."
        raise NotJoinedError(msg)
    last = joined.joins[-1]
    head = replace(last.head, joins=joined.joins[:-1], changed_at=when)
    return head, replace(last.absorbed, changed_at=when)


def joined_segments(segments: Sequence[Segment]) -> int:
    """Cuántos renglones llevan al menos una unión a mano.

    Args:
        segments: Los renglones del audio.

    Returns:
        La cuenta (lo que dicen la pantalla y los reportes).
    """
    return sum(1 for segment in segments if segment.joins)


def _after_join(position: int) -> Callable[[int], int]:
    """A qué renglón apunta ahora lo que apuntaba a ``segment`` antes de unir."""

    def moved(segment: int) -> int:
        return segment - 1 if segment > position else segment

    return moved


def _after_unjoin(position: int) -> Callable[[int], int]:
    """A qué renglón apunta ahora lo que apuntaba a ``segment`` antes de separar."""

    def moved(segment: int) -> int:
        return segment + 1 if segment > position else segment

    return moved


def findings_after_join(
    findings: Sequence[FindingView], position: int, offset: int
) -> tuple[FindingView, ...]:
    """Los hallazgos reacomodados después de unir ``position`` con el siguiente.

    Args:
        findings: Los hallazgos como estaban.
        position: El renglón que se quedó (desde 0).
        offset: Cuántas letras se recorre el texto del absorbido (el largo
            del primero más el espacio).

    Returns:
        Los del renglón absorbido pasan al unido con sus letras recorridas;
        los de abajo suben un renglón.
    """
    moved = _after_join(position)
    return tuple(
        replace(f, segment=position, start=f.start + offset, end=f.end + offset)
        if f.segment == position + 1
        else replace(f, segment=moved(f.segment))
        for f in findings
    )


def findings_after_unjoin(
    findings: Sequence[FindingView], position: int
) -> tuple[FindingView, ...]:
    """Los hallazgos reacomodados después de separar el renglón ``position``.

    Los de abajo bajan un renglón. Los del renglón separado se quedan en el
    primero: sus dos mitades cambiaron y no se marcan hasta rehacer el análisis.

    Args:
        findings: Los hallazgos como estaban.
        position: El renglón que se separó (desde 0).

    Returns:
        Los hallazgos con su renglón nuevo.
    """
    moved = _after_unjoin(position)
    return tuple(replace(f, segment=moved(f.segment)) for f in findings)


def _moved_insight(insight: AiInsight, moved: Callable[[int], int]) -> AiInsight:
    def evidence(item: Evidence) -> Evidence:
        return replace(item, segment=moved(item.segment))

    def topic(item: AiTopic) -> AiTopic:
        return replace(item, evidence=evidence(item.evidence))

    def speaker(item: SpeakerProfile) -> SpeakerProfile:
        if item.evidence is None:
            return item
        return replace(item, evidence=evidence(item.evidence))

    def mention(item: Mention) -> Mention:
        return replace(item, segment=moved(item.segment))

    return replace(
        insight,
        speakers=tuple(speaker(item) for item in insight.speakers),
        topics=tuple(topic(item) for item in insight.topics),
        code_suggestions=tuple(topic(item) for item in insight.code_suggestions),
        places=tuple(mention(item) for item in insight.places),
        times=tuple(mention(item) for item in insight.times),
    )


def insight_after_join(insight: AiInsight, position: int) -> AiInsight:
    """Las citas del análisis reacomodadas después de unir ``position`` con el siguiente.

    Args:
        insight: El análisis como estaba.
        position: El renglón que se quedó (desde 0).

    Returns:
        El análisis con sus citas en el renglón que les toca ahora (las del
        absorbido, en el unido).
    """
    return _moved_insight(insight, _after_join(position))


def insight_after_unjoin(insight: AiInsight, position: int) -> AiInsight:
    """Las citas del análisis reacomodadas después de separar el renglón ``position``.

    Args:
        insight: El análisis como estaba.
        position: El renglón que se separó (desde 0).

    Returns:
        El análisis con las citas de abajo un renglón más abajo.
    """
    return _moved_insight(insight, _after_unjoin(position))
