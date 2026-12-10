"""Lo que dibujan las plantillas del reporte, ya acomodado (F5).

- ``PALETTE``: el color de cada tema en la pantalla (el HTML, oscuro) y en
  papel (el PDF): los mismos tonos de la paleta de Oráculo, más oscuros en
  papel para que se lean sobre blanco;
- ``audio_view``: un audio con sus renglones partidos en texto y palabras
  detectadas, sus hallazgos con el hablante, sus temas y su medidor;
- ``case_topics``: los temas de toda la carpeta (en cuántos audios salió
  cada uno);
- ``gauge_svg``: el medidor circular del nivel de interés, como el de la
  pantalla, dibujado aquí con cifras (WeasyPrint no anima ni sabe de
  ``pathLength``).

No hace: no lee la base ni escribe HTML fuera del SVG del medidor.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.adapters.reports.labels import (
    clock_text,
    count_text,
    engine_name,
    interest_text,
    language_name,
    mexico_datetime,
    size_text,
    speaker_name,
    speakers_text,
    status_name,
    summary_by_ai,
)
from app.domain.analysis import FindingView, InterestLabel, TopicResult
from app.domain.audios import AudioDetail
from app.domain.dictionary import DEFAULT_TOPIC_COLOR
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
        speaker: «Hablante A».
        letter: La letra del hablante (para su color).
        pieces: El texto partido en normal y palabras detectadas.
        marked: Si trae alguna palabra detectada.
    """

    index: int
    time: str
    speaker: str
    letter: str
    pieces: tuple[Piece, ...]
    marked: bool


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
        summary_ai: Si el resumen lo hizo una IA (lleva la nota de revisarlo).
        summary_engine: El motor del resumen, como se lee.
        status: La etapa en palabras («Listo»).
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
    summary_ai: bool
    summary_engine: str
    status: str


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
        ("Motor", engine_name(audio.engine)),
        ("Archivo", size_text(audio.size_bytes)),
    ]
    if audio.file_deleted_at is not None:
        rows.append(("Audio borrado", mexico_datetime(audio.file_deleted_at)))
    return tuple(rows)


def _line(index: int, segment: Segment, findings: Sequence[FindingView]) -> LineView:
    pieces = transcript_pieces(segment.text, findings)
    return LineView(
        index=index,
        time=clock_text(segment.start),
        speaker=speaker_name(segment.speaker),
        letter=segment.speaker,
        pieces=pieces,
        marked=any(piece.finding for piece in pieces),
    )


def audio_view(detail: AudioDetail) -> AudioView:
    """Acomoda un audio para el reporte.

    Args:
        detail: El audio con su texto y su análisis.

    Returns:
        Lo que dibujan las plantillas.
    """
    analysis = detail.analysis
    findings = analysis.findings if analysis else ()
    by_line: dict[int, list[FindingView]] = {}
    for finding in findings:
        by_line.setdefault(finding.segment, []).append(finding)
    lines = tuple(
        _line(index, segment, by_line.get(index, ()))
        for index, segment in enumerate(detail.segments)
    )
    rows = tuple(
        FindingRow(
            time=clock_text(finding.seconds),
            speaker=(
                speaker_name(detail.segments[finding.segment].speaker)
                if 0 <= finding.segment < len(detail.segments)
                else "—"
            ),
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
    return AudioView(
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
        summary_ai=bool(analysis and summary_by_ai(analysis.summary_engine)),
        summary_engine=engine_name(analysis.summary_engine) if analysis else "—",
        status=status_name(detail.audio.status),
    )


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
