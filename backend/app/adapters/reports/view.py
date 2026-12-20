"""Lo que dibujan las plantillas del reporte, ya acomodado (F5).

- ``PALETTE``: el color de cada tema en la pantalla (el HTML, oscuro) y en
  papel (el PDF): los mismos tonos de la paleta de Oráculo, más oscuros en
  papel para que se lean sobre blanco;
- ``audio_view``: un audio con sus renglones partidos en texto, palabras
  detectadas y palabras dudosas, sus hallazgos con el hablante, sus temas y
  su medidor; y, si la IA lo analizó (F7), el tema de la conversación, el
  papel de cada hablante, los temas para la fiscalía, las posibles claves y
  los lugares y horas que se mencionan; y los renglones corregidos a mano
  (F7, parte 2) con quién y cuándo, y la nota del encabezado;
- ``case_topics``: los temas de toda la carpeta (en cuántos audios salió
  cada uno);
- ``gauge_svg``: el medidor circular del nivel de interés, como el de la
  pantalla, dibujado aquí con cifras (WeasyPrint no anima ni sabe de
  ``pathLength``).

No hace: no lee la base ni escribe HTML fuera del SVG del medidor.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from app.adapters.reports.labels import (
    AI_LEVEL_NAMES,
    CATEGORY_COLORS,
    CONFIDENCE_NAMES,
    ROLE_NAMES,
    category_name,
    clock_text,
    count_text,
    edited_by_text,
    edited_note,
    interest_text,
    joined_note,
    language_name,
    merged_note,
    mexico_datetime,
    percent_text,
    same_voice_text,
    share_title,
    size_text,
    speaker_color,
    speaker_title,
    speakers_text,
    stale_note,
    status_name,
    summary_note,
)
from app.domain.alignment import speaking_shares
from app.domain.analysis import FindingView, InterestLabel, TopicResult
from app.domain.audios import AudioDetail
from app.domain.corrections import changed_after_analysis, merged_speakers
from app.domain.dictionary import DEFAULT_TOPIC_COLOR
from app.domain.insight import AiInsight, AiTopic, Confidence, Mention, SpeakerProfile
from app.domain.reports import Piece, transcript_pieces
from app.domain.transcription import Segment


@dataclass(frozen=True, slots=True)
class TopicColor:
    """Un color de tema en los dos reportes.

    Attributes:
        screen: El de la pantalla (``--hud-*`` de ``hud.css``), para el HTML.
        paper: El mismo tono, más oscuro, para el PDF en hoja blanca.
    """

    screen: str
    paper: str


# La paleta de estados de Oráculo (maqueta: --hud-violet, --hud-amber,
# --hud-rose, --hud-green, --hud-cyan, --hud-muted). En papel se oscurecen
# hasta leerse sobre blanco (contraste de al menos 4.5:1).
PALETTE = {
    "violet": TopicColor("#9b8cff", "#5b4bc4"),
    "amber": TopicColor("#ffb020", "#a05f00"),
    "red": TopicColor("#ff3333", "#c62828"),
    "green": TopicColor("#00ff9d", "#00754e"),
    "cyan": TopicColor("#00d2ff", "#007ea6"),
    "slate": TopicColor("#809699", "#56636a"),
}

# El color del nivel de interés: el de los chips de la lista de «Audios».
LEVEL_COLORS = {
    InterestLabel.HIGH: "red",
    InterestLabel.MEDIUM: "amber",
    InterestLabel.LOW: "cyan",
    InterestLabel.NONE: "slate",
}

# El medidor: un círculo de 36 unidades con radio 15.9 (circunferencia
# ~100), el mismo de la maqueta; empieza arriba y avanza con el reloj.
_GAUGE_BOX = 36
_GAUGE_CENTER = 18.0
_GAUGE_RADIUS = 15.9
_GAUGE_STROKE = 3
_FULL = 100
_HALF = 50


def topic_color(color: str) -> str:
    """El color conocido o, si la base trajo otro, el de los temas propios."""
    return color if color in PALETTE else DEFAULT_TOPIC_COLOR


def gauge_svg(level: int, color: str, track: str) -> str:
    """El medidor circular del nivel de interés.

    Args:
        level: De 0 a 100.
        color: El color del arco (``#rrggbb``).
        track: El color del fondo del círculo.

    Returns:
        Un ``<svg>`` con solo cifras y esos dos colores.
    """
    value = min(max(level, 0), _FULL)
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_GAUGE_BOX} {_GAUGE_BOX}" '
        'aria-hidden="true">'
        f'<circle cx="{_GAUGE_CENTER}" cy="{_GAUGE_CENTER}" r="{_GAUGE_RADIUS}" fill="none" '
        f'stroke="{track}" stroke-width="{_GAUGE_STROKE}"/>'
    )
    if value == 0:
        return f"{head}</svg>"
    if value == _FULL:
        arc = (
            f'<circle cx="{_GAUGE_CENTER}" cy="{_GAUGE_CENTER}" r="{_GAUGE_RADIUS}" fill="none" '
            f'stroke="{color}" stroke-width="{_GAUGE_STROKE}"/>'
        )
        return f"{head}{arc}</svg>"
    angle = 2 * math.pi * value / _FULL - math.pi / 2
    end_x = _GAUGE_CENTER + _GAUGE_RADIUS * math.cos(angle)
    end_y = _GAUGE_CENTER + _GAUGE_RADIUS * math.sin(angle)
    large = 1 if value > _HALF else 0
    start_y = _GAUGE_CENTER - _GAUGE_RADIUS
    arc = (
        f'<path d="M {_GAUGE_CENTER} {start_y:.2f} A {_GAUGE_RADIUS} {_GAUGE_RADIUS} 0 '
        f'{large} 1 {end_x:.3f} {end_y:.3f}" fill="none" stroke="{color}" '
        f'stroke-width="{_GAUGE_STROKE}"/>'
    )
    return f"{head}{arc}</svg>"


@dataclass(frozen=True, slots=True)
class LineView:
    """Un renglón de la transcripción.

    Attributes:
        index: Su lugar (el de los hallazgos).
        time: Cuándo empieza («01:05»).
        speaker: «A · Quien llama» si la IA dijo su papel; si no, «Hablante A».
        letter: La letra del hablante.
        color: El color del hablante (``#rrggbb``, igual que la pantalla).
        pieces: El texto partido en normal, palabras detectadas y dudosas.
        marked: Si trae alguna palabra detectada.
        doubtful: Si trae alguna palabra dudosa.
        edited: Si una persona lo corrigió a mano (F7, parte 2).
        edited_by: «Por Ana el 14/12/2026 13:05», o vacío si no se corrigió.
        joined: Si lleva una unión a mano con el renglón que le seguía (F8).
    """

    index: int
    time: str
    speaker: str
    letter: str
    color: str
    pieces: tuple[Piece, ...]
    marked: bool
    doubtful: bool
    edited: bool = False
    edited_by: str = ""
    joined: bool = False


@dataclass(frozen=True, slots=True)
class FindingRow:
    """Un hallazgo como renglón de la tabla.

    Attributes:
        time: El segundo del audio («00:12»).
        speaker: Quién lo dijo.
        line: El renglón donde está (para saltar a él en el HTML).
        finding: El hallazgo (palabra, significado, tema y color).
    """

    time: str
    speaker: str
    line: int
    finding: FindingView


@dataclass(frozen=True, slots=True)
class SpeakerView:
    """Un hablante de la transcripción, con lo que dijo la IA de él (F7).

    Attributes:
        letter: Su letra.
        title: «A · Quien llama» o «Hablante A».
        role: Su papel en palabras («Quien llama»), o vacío si no se sabe.
        alias: El nombre o apodo con que lo llaman, o vacío.
        alias_doubtful: Si la IA no está segura del apodo (puede ser un error
            de la transcripción).
        description: Qué hace en la llamada, o vacío.
        share: Qué parte del tiempo habla («58 %», o «<1 %» si habla muy poco).
        share_title: Lo mismo en una frase, para el ``title`` del HTML.
        ratio: Esa parte de 0 a 1 (el largo de su barra en el HTML).
        color: Su color (``#rrggbb``).
        same_as: «posiblemente la misma voz que A» si la IA cree que el motor
            partió una voz en dos letras; vacío si no.
    """

    letter: str
    title: str
    role: str
    alias: str
    alias_doubtful: bool
    description: str
    share: str
    ratio: float
    color: str
    same_as: str = ""
    share_title: str = ""


@dataclass(frozen=True, slots=True)
class AiTopicRow:
    """Un tema para la fiscalía o una posible clave de la IA, como renglón (F7).

    Attributes:
        time: El segundo de su cita («00:11»).
        line: El renglón de la cita (para saltar a él en el HTML).
        speaker: Quién lo dijo.
        term: Lo que se dijo.
        meaning: Su significado probable.
        category: La categoría en palabras.
        color: El color de la categoría (clave de ``PALETTE``).
        confidence: La confianza de la IA en palabras («Alta»).
        level: La confianza como código (``high``…), para sus rayitas.
        quote: La cita, tal como está en el texto.
    """

    time: str
    line: int
    speaker: str
    term: str
    meaning: str
    category: str
    color: str
    confidence: str
    level: str
    quote: str


@dataclass(frozen=True, slots=True)
class MentionView:
    """Un lugar o una hora que se dijeron (F7).

    Attributes:
        text: «la bodega (00:06)».
        line: Su renglón, para saltar a él en el HTML.
    """

    text: str
    line: int


@dataclass(frozen=True, slots=True)
class AudioView:
    """Un audio listo para la plantilla.

    Attributes:
        detail: El audio, su texto y su análisis.
        anchor: El ancla del HTML («audio-12»).
        meta: Los datos de cabecera, como en la pantalla («Duración», «01:12»).
        lines: Los renglones.
        findings: Los hallazgos en orden.
        topics: Los temas, del de más nivel al de menos.
        level: El nivel de interés (``None`` sin análisis).
        label: El nivel en palabras.
        level_text: «Alto · 82».
        level_color: El color del nivel (clave de ``PALETTE``).
        level_note: «2 temas · 5 hallazgos».
        gauge_paper: El medidor para el PDF.
        gauge_screen: El medidor para el HTML.
        summary_note: La nota del resumen («Revísalo contra el audio.» o
            «Resumen breve: …»), sin decir con qué se hizo; vacía sin
            análisis.
        status: La etapa en palabras («Listo»).
        speakers: Todos los hablantes de la transcripción, con o sin papel (F7).
        has_insight: Si la IA analizó la llamada (F7; sin IA, lo que sigue
            queda vacío y sus bloques no se dibujan).
        subject_title: El tema de la conversación, o vacío.
        subject_description: Su explicación, o vacío.
        category_name: La categoría de la IA en palabras.
        category_color: Su color (clave de ``PALETTE``).
        ai_level_text: La valoración de la IA («Valoración: Alta»).
        ai_level_reason: Por qué.
        ai_level_color: El color de esa valoración (como el del nivel).
        ai_topics: Los temas para la fiscalía.
        suggestions: Las posibles claves que no están en el diccionario.
        places: Los lugares mencionados («la bodega (00:06)»).
        times: Las fechas y horas mencionadas.
        edited_note: «2 renglones corregidos a mano; …», o vacío si ninguno
            (F7, parte 2).
        stale_note: «1 renglón cambió después del último análisis; …», o
            vacío si ninguno: sus hallazgos y sus citas no se
            marcan porque son del texto de antes.
        merged_note: «Letras unidas a mano: C → A.», o vacío si no se unió
            ninguna (ADR-0008); las letras no se vuelven a nombrar.
        joined_note: «1 renglón unido a mano; …», o vacío si ninguno (F8,
            ADR-0009).
    """

    detail: AudioDetail
    anchor: str
    meta: tuple[tuple[str, str], ...]
    lines: tuple[LineView, ...]
    findings: tuple[FindingRow, ...]
    topics: tuple[TopicResult, ...]
    level: int | None
    label: InterestLabel | None
    level_text: str
    level_color: str
    level_note: str
    gauge_paper: str
    gauge_screen: str
    summary_note: str
    status: str
    speakers: tuple[SpeakerView, ...] = ()
    has_insight: bool = False
    subject_title: str = ""
    subject_description: str = ""
    category_name: str = ""
    category_color: str = "slate"
    ai_level_text: str = ""
    ai_level_reason: str = ""
    ai_level_color: str = "slate"
    ai_topics: tuple[AiTopicRow, ...] = ()
    suggestions: tuple[AiTopicRow, ...] = ()
    places: tuple[MentionView, ...] = ()
    times: tuple[MentionView, ...] = ()
    edited_note: str = ""
    stale_note: str = ""
    merged_note: str = ""
    joined_note: str = ""


# El fondo del medidor: la línea tenue de la pantalla y un gris claro en papel.
_TRACK_SCREEN = "#0b2a33"
_TRACK_PAPER = "#e3e6eb"


def _meta(detail: AudioDetail) -> tuple[tuple[str, str], ...]:
    audio = detail.audio
    rows = [
        ("Subido", mexico_datetime(audio.created_at)),
        ("Por", audio.owner_name or "—"),
        ("Duración", clock_text(audio.duration_seconds)),
        ("Hablantes", speakers_text(audio.speakers) if audio.speakers else "—"),
        ("Idioma", language_name(audio.language)),
        ("Archivo", size_text(audio.size_bytes)),
    ]
    if audio.file_deleted_at is not None:
        rows.append(("Audio borrado", mexico_datetime(audio.file_deleted_at)))
    return tuple(rows)


def _line(index: int, segment: Segment, findings: Sequence[FindingView], title: str) -> LineView:
    pieces = transcript_pieces(segment.text, findings, segment.doubts)
    edit = segment.edit
    return LineView(
        index=index,
        time=clock_text(segment.start),
        speaker=title,
        letter=segment.speaker,
        color=speaker_color(segment.speaker),
        pieces=pieces,
        marked=any(piece.finding for piece in pieces),
        doubtful=any(piece.doubt for piece in pieces),
        edited=edit is not None,
        edited_by=edited_by_text(edit.editor_name, edit.edited_at) if edit else "",
        joined=bool(segment.joins),
    )


class _Speakers:
    """El título de cada hablante y de cada renglón, con su nombre o los papeles de la IA."""

    def __init__(
        self,
        segments: Sequence[Segment],
        insight: AiInsight | None,
        names: Mapping[str, str] | None = None,
    ) -> None:
        self._segments = segments
        self._names = dict(names or {})
        self._profiles: dict[str, SpeakerProfile] = (
            {profile.label: profile for profile in insight.speakers} if insight else {}
        )

    def title(self, letter: str) -> str:
        return speaker_title(letter, self._profiles.get(letter), self._names.get(letter, ""))

    def of_line(self, line: int) -> str:
        if 0 <= line < len(self._segments):
            return self.title(self._segments[line].speaker)
        return "—"

    def views(self) -> tuple[SpeakerView, ...]:
        shares = speaking_shares(self._segments)
        # En orden de aparición; uno sin tiempo (renglón vacío) también cuenta.
        letters = dict.fromkeys(segment.speaker for segment in self._segments)
        return tuple(self._view(letter, shares.get(letter, 0.0)) for letter in letters)

    def _view(self, letter: str, share: float) -> SpeakerView:
        profile = self._profiles.get(letter)
        alias = (profile.alias or "") if profile else ""
        return SpeakerView(
            letter=letter,
            title=self.title(letter),
            role=ROLE_NAMES[profile.role] if profile else "",
            alias=alias,
            alias_doubtful=bool(alias and profile and profile.alias_confidence is Confidence.LOW),
            description=profile.description if profile else "",
            share=percent_text(share),
            share_title=share_title(self.title(letter), share),
            ratio=min(max(share, 0.0), 1.0),
            color=speaker_color(letter),
            same_as=same_voice_text(profile.same_as) if profile and profile.same_as else "",
        )


def _topic_row(topic: AiTopic, speakers: _Speakers) -> AiTopicRow:
    evidence = topic.evidence
    return AiTopicRow(
        time=clock_text(evidence.seconds),
        line=evidence.segment,
        speaker=speakers.of_line(evidence.segment),
        term=topic.term,
        meaning=topic.meaning,
        category=category_name(topic.category),
        color=CATEGORY_COLORS[topic.category],
        confidence=CONFIDENCE_NAMES[topic.confidence],
        level=str(topic.confidence),
        quote=evidence.quote,
    )


def _mentions(items: Sequence[Mention]) -> tuple[MentionView, ...]:
    return tuple(
        MentionView(f"{item.text} ({clock_text(item.seconds)})", item.segment) for item in items
    )


def _same_voices(segments: Sequence[Segment], stale: frozenset[int]) -> frozenset[str]:
    """Las letras que siguen siendo la voz que describió la IA en el último análisis.

    Una letra lo es si tiene hoy un renglón que no cambió después del
    análisis, o que cambió pero sigue con el hablante que puso la máquina
    (una corrección solo del texto, o una restauración). Una letra cuyos
    renglones de hoy llegaron todos de otra letra después del análisis es
    otra persona: por ejemplo, la letra que una corrección dejó sin
    renglones y que «Otra persona» vuelve a ofrecer (es la primera libre).

    Args:
        segments: Los renglones como están ahora.
        stale: Los que cambiaron después del análisis.

    Returns:
        Las letras cuyo papel, apodo y «misma voz» de la IA siguen valiendo.
    """
    return frozenset(
        segment.speaker
        for position, segment in enumerate(segments)
        if position not in stale
        or segment.edit is None
        or segment.edit.original_speaker == segment.speaker
    )


def _without_lines(insight: AiInsight, stale: frozenset[int], letters: frozenset[str]) -> AiInsight:
    """Lo de la IA sin las citas de renglones que cambiaron después del análisis.

    Un hablante pierde la cita de un renglón que cambió, pero no su
    ``same_as``, que no es una cita. Como una corrección puede cambiar quién
    habla, también se quitan el papel (con su apodo) de una letra que ya no
    es la voz que describió la IA y el ``same_as`` que señala a una: la que
    ya no habla (el aterrizaje del análisis rehecho hace lo mismo) y la que
    quedó libre y se volvió a usar para otra persona (``_same_voices``).

    Args:
        insight: Lo que dijo la IA en el último análisis.
        stale: Los renglones que cambiaron después de ese análisis.
        letters: Las letras que siguen siendo la voz que describió la IA
            (``_same_voices``).

    Returns:
        El mismo análisis si no cambió ningún renglón; si no, uno nuevo sin lo de ellos.
    """
    if not stale:
        return insight
    return replace(
        insight,
        speakers=tuple(
            _without_stale_speaker(profile, stale, letters)
            for profile in insight.speakers
            if profile.label in letters
        ),
        topics=tuple(t for t in insight.topics if t.evidence.segment not in stale),
        code_suggestions=tuple(
            t for t in insight.code_suggestions if t.evidence.segment not in stale
        ),
        places=tuple(m for m in insight.places if m.segment not in stale),
        times=tuple(m for m in insight.times if m.segment not in stale),
    )


def _without_stale_speaker(
    profile: SpeakerProfile, stale: frozenset[int], letters: frozenset[str]
) -> SpeakerProfile:
    """El papel de una voz sin la cita de un renglón viejo ni una «misma voz» que ya es otra."""
    evidence = profile.evidence
    if evidence is not None and evidence.segment in stale:
        evidence = None
    same_as = profile.same_as if profile.same_as in letters else None
    return replace(profile, evidence=evidence, same_as=same_as)


def _with_insight(view: AudioView, insight: AiInsight | None, speakers: _Speakers) -> AudioView:
    """Agrega lo de la IA a la vista (sin IA la deja igual: sus bloques no se dibujan)."""
    if insight is None:
        return view
    return replace(
        view,
        has_insight=True,
        subject_title=insight.subject.title,
        subject_description=insight.subject.description,
        category_name=category_name(insight.category),
        category_color=CATEGORY_COLORS[insight.category],
        ai_level_text=f"Valoración: {AI_LEVEL_NAMES[insight.ai_level]}",
        ai_level_reason=insight.ai_level_reason,
        ai_level_color=LEVEL_COLORS[insight.ai_level],
        ai_topics=tuple(_topic_row(topic, speakers) for topic in insight.topics),
        suggestions=tuple(_topic_row(topic, speakers) for topic in insight.code_suggestions),
        places=_mentions(insight.places),
        times=_mentions(insight.times),
    )


def audio_view(detail: AudioDetail) -> AudioView:
    """Acomoda un audio para el reporte.

    Args:
        detail: El audio con su texto y su análisis.

    Returns:
        Lo que dibujan las plantillas.
    """
    analysis = detail.analysis
    # Lo que cambió después del análisis (una corrección, una restauración)
    # tiene hallazgos y citas del texto de antes: no se marcan, como en la
    # pantalla. Pasa mientras el análisis se rehace o si el rehecho falló.
    stale = (
        changed_after_analysis(detail.segments, analysis.analyzed_at) if analysis else frozenset()
    )
    voices = _same_voices(detail.segments, stale)
    insight = (
        _without_lines(analysis.insight, stale, voices) if analysis and analysis.insight else None
    )
    speakers = _Speakers(detail.segments, insight, detail.audio.speaker_names)
    findings = tuple(f for f in analysis.findings if f.segment not in stale) if analysis else ()
    by_line: dict[int, list[FindingView]] = {}
    for finding in findings:
        by_line.setdefault(finding.segment, []).append(finding)
    lines = tuple(
        _line(index, segment, by_line.get(index, ()), speakers.title(segment.speaker))
        for index, segment in enumerate(detail.segments)
    )
    rows = tuple(
        FindingRow(
            time=clock_text(finding.seconds),
            speaker=speakers.of_line(finding.segment),
            line=finding.segment,
            finding=finding,
        )
        for finding in sorted(findings, key=lambda item: (item.seconds, item.segment, item.start))
    )
    label = analysis.label if analysis else None
    level = analysis.level if analysis else None
    level_color = LEVEL_COLORS[label] if label else "slate"
    topics = tuple(sorted(analysis.topics, key=lambda t: -t.score)) if analysis else ()
    note = (
        f"{count_text(len(topics), 'tema', 'temas')} · "
        f"{count_text(len(findings), 'hallazgo', 'hallazgos')}"
        if analysis
        else "Todavía no se analiza."
    )
    palette = PALETTE[level_color]
    view = AudioView(
        detail=detail,
        anchor=f"audio-{detail.audio.id}",
        meta=_meta(detail),
        lines=lines,
        findings=rows,
        topics=topics,
        level=level,
        label=label,
        level_text=interest_text(level, label),
        level_color=level_color,
        level_note=note,
        gauge_paper=gauge_svg(level or 0, palette.paper, _TRACK_PAPER),
        gauge_screen=gauge_svg(level or 0, palette.screen, _TRACK_SCREEN),
        summary_note=summary_note(analysis.summary_engine) if analysis else "",
        status=status_name(detail.audio.status),
        speakers=speakers.views(),
        edited_note=edited_note(detail.edited_segments) if detail.edited_segments else "",
        stale_note=stale_note(len(stale)) if stale else "",
        merged_note=merged_note(merged_speakers(detail.segments)),
        joined_note=joined_note(detail.joined_segments) if detail.joined_segments else "",
    )
    return _with_insight(view, insight, speakers)


@dataclass(frozen=True, slots=True)
class CaseTopic:
    """Un tema en toda la carpeta.

    Attributes:
        name: El tema.
        color: Su color.
        audios: En cuántos audios salió.
        hits: Cuántas veces en total.
        top: El nivel más alto que alcanzó en un audio.
    """

    name: str
    color: str
    audios: int
    hits: int
    top: int


def case_topics(views: Sequence[AudioView]) -> tuple[CaseTopic, ...]:
    """Los temas de toda la carpeta, del que salió en más audios al que menos.

    Se juntan por nombre: un tema borrado sigue con su nombre en los audios
    que ya lo tenían.

    Args:
        views: Los audios de la carpeta.

    Returns:
        Los temas con sus cuentas.
    """
    found: dict[str, CaseTopic] = {}
    for view in views:
        for topic in view.topics:
            seen = found.get(topic.name)
            found[topic.name] = CaseTopic(
                name=topic.name,
                color=topic_color(topic.color),
                audios=(seen.audios if seen else 0) + 1,
                hits=(seen.hits if seen else 0) + topic.hits,
                top=max(seen.top if seen else 0, topic.score),
            )
    return tuple(sorted(found.values(), key=lambda t: (-t.audios, -t.hits, t.name)))
