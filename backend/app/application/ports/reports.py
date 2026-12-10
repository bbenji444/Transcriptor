"""Puertos del reporte de un audio o de una carpeta (F5).

- ``ReportData``: lo que lleva el reporte, ya leído con los permisos de
  quien lo pide;
- ``ReportDocumentsPort``: quien lo dibuja en PDF o HTML
  (``adapters/reports/render.py``);
- ``ReportLogPort``: dónde queda en la bitácora que se generó.

No hace: no decide qué entra (``GenerateReports``) ni cómo se ve.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.application.audit import AuditEntry
from app.domain.audios import AudioDetail
from app.domain.cases import Case
from app.domain.reports import ReportKind


@dataclass(frozen=True, slots=True)
class ReportData:
    """Lo que lleva un reporte.

    Attributes:
        kind: De un audio o de una carpeta.
        title: El nombre del audio o de la carpeta.
        case: La carpeta (la del reporte, o la del audio si la ve quien pide).
        audios: Los audios, del más viejo al más nuevo, con su texto y su
            análisis (los que no terminaron van sin segmentos).
        total_audios: Cuántos tiene la carpeta (más que ``audios`` si pasó
            del tope ``MAX_CASE_REPORT_AUDIOS``).
        generated_at: Cuándo se generó (UTC).
        generated_by: Quién lo generó (su nombre).
    """

    kind: ReportKind
    title: str
    case: Case | None
    audios: tuple[AudioDetail, ...]
    total_audios: int
    generated_at: datetime
    generated_by: str


class ReportDocumentsPort(Protocol):
    """Quien dibuja el reporte. Tarda: se llama desde un hilo aparte."""

    def pdf(self, data: ReportData) -> bytes:
        """El reporte en PDF (hoja carta).

        Args:
            data: Lo que lleva.

        Returns:
            Los bytes del PDF.
        """
        ...

    def html(self, data: ReportData) -> str:
        """El reporte como un solo archivo HTML que se abre sin internet.

        Args:
            data: Lo que lleva.

        Returns:
            La página completa.
        """
        ...


class ReportLogPort(Protocol):
    """Dónde queda en la bitácora cada reporte."""

    async def log(self, kind: ReportKind, entity_id: int, audit: AuditEntry) -> None:
        """Anota el reporte en la bitácora.

        Args:
            kind: De un audio o de una carpeta (la entidad del registro).
            entity_id: El audio o la carpeta.
            audit: Quién, desde dónde, qué y con qué datos.
        """
        ...
