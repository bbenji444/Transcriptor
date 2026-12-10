"""Reglas del reporte de un audio o de una carpeta (F5).

- ``ReportFormat`` y ``ReportKind``: en qué se entrega y de qué se hace;
- ``report_filename``: el nombre del archivo, neutro (sin el nombre del
  audio ni el de la carpeta, que son datos de la investigación y se quedan
  en la lista de descargas del navegador);
- ``transcript_pieces``: un renglón de la transcripción partido en texto
  normal y palabras detectadas, para resaltarlas con el color de su tema
  (el PDF, el HTML y la pantalla las marcan igual);
- ``MAX_CASE_REPORT_AUDIOS``: cuántos audios entran en el reporte de una
  carpeta.

No hace: no lee la base ni dibuja (``GenerateReports`` y ``adapters/reports``).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.domain.analysis import FindingView
from app.domain.errors import ConflictError

# Cuántos audios entran en el reporte de una carpeta. Son llamadas cortas
# (especificación §1); con 100 el PDF ronda las 200 hojas y WeasyPrint
# tarda menos de un minuto. Si la carpeta tiene más, el reporte lo dice.
MAX_CASE_REPORT_AUDIOS = 100


class ReportFormat(StrEnum):
    """En qué se entrega el reporte."""

    PDF = "pdf"
    HTML = "html"


class ReportKind(StrEnum):
    """De qué se hace el reporte."""

    AUDIO = "audio"
    CASE = "case"


# Cómo se llama cada tipo en el nombre del archivo.
_FILE_WORD = {ReportKind.AUDIO: "audio", ReportKind.CASE: "carpeta"}


class AudioNotReadyError(ConflictError):
    """El audio todavía no tiene texto (en cola, transcribiendo o falló)."""

    code = "audio_not_ready"


def report_filename(kind: ReportKind, entity_id: int, fmt: ReportFormat, day: date) -> str:
    """El nombre del archivo del reporte: «transcriptor-audio-12-20261209.pdf».

    Solo letras, números y guiones: va tal cual en ``Content-Disposition``.

    Args:
        kind: De qué es.
        entity_id: El audio o la carpeta.
        fmt: PDF o HTML.
        day: El día en que se generó (hora de la Ciudad de México).

    Returns:
        El nombre, sin datos de la investigación.
    """
    return f"transcriptor-{_FILE_WORD[kind]}-{entity_id}-{day:%Y%m%d}.{fmt.value}"


@dataclass(frozen=True, slots=True)
class Piece:
    """Un pedazo de un renglón: texto normal o una palabra detectada.

    Attributes:
        text: El texto tal como lo escribió el motor.
        finding: El hallazgo, si es una palabra detectada.
    """

    text: str
    finding: FindingView | None = None


def transcript_pieces(text: str, findings: Iterable[FindingView]) -> tuple[Piece, ...]:
    """Parte un renglón en texto normal y palabras detectadas.

    Los hallazgos traen dónde empiezan y terminan dentro del renglón. Si dos
    se enciman (no debería pasar: la búsqueda toma la frase más larga), se
    queda el que empieza antes; uno fuera del renglón se ignora.

    Args:
        text: El renglón.
        findings: Los hallazgos de ese renglón, en cualquier orden.

    Returns:
        Los pedazos en orden; juntos dan el renglón completo.
    """
    pieces: list[Piece] = []
    cursor = 0
    for finding in sorted(findings, key=lambda item: (item.start, -item.end)):
        if finding.start < cursor or finding.end > len(text) or finding.start >= finding.end:
            continue
        if finding.start > cursor:
            pieces.append(Piece(text[cursor : finding.start]))
        pieces.append(Piece(text[finding.start : finding.end], finding))
        cursor = finding.end
    if cursor < len(text):
        pieces.append(Piece(text[cursor:]))
    return tuple(pieces)
