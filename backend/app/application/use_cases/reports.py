"""Generar el reporte de un audio o de una carpeta, en PDF o HTML (F5).

Los pasos:

1. Se leen los datos **con los permisos de quien pide** (la seguridad por
   filas ya está en los repositorios): el audio si lo ve, o la carpeta y
   sus audios (los propios y, si se la compartieron, los de la carpeta).
2. Un audio sin texto (en cola, transcribiendo o con error) no tiene
   reporte; en el de una carpeta sale en la lista con su etapa.
3. Se dibuja en un hilo aparte (WeasyPrint tarda).
4. Queda en la bitácora quién lo generó, de qué y en qué formato.

No hace: no transcribe ni analiza, no guarda el archivo ni sabe de HTTP.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from app.application.audit import Actor, AuditEntry
from app.application.clock import MEXICO_CITY
from app.application.ports.audios import AudioFilter, AudioStore
from app.application.ports.cases import CaseStore
from app.application.ports.reports import ReportData, ReportDocumentsPort, ReportLogPort
from app.domain.access import AuthUser
from app.domain.audios import AudioDetail, AudioNotFoundError, AudioStatus
from app.domain.errors import CaseNotFoundError
from app.domain.reports import (
    MAX_CASE_REPORT_AUDIOS,
    AudioNotReadyError,
    ReportFormat,
    ReportKind,
    report_filename,
)

ACTION_AUDIO_REPORT = "report.audio_generated"
ACTION_CASE_REPORT = "report.case_generated"
_MEDIA_TYPE = {
    ReportFormat.PDF: "application/pdf",
    ReportFormat.HTML: "text/html; charset=utf-8",
}
_AUDIO_NOT_FOUND = "Ese audio no existe o no lo puedes ver."
_CASE_NOT_FOUND = "Esa carpeta no existe o no la puedes ver."
_NOT_READY = "El reporte sale cuando el audio termina de transcribirse."


@dataclass(frozen=True, slots=True)
class ReportFile:
    """El archivo listo para bajar.

    Attributes:
        content: Los bytes.
        media_type: Su tipo (``application/pdf`` o ``text/html``).
        filename: El nombre neutro (``report_filename``).
    """

    content: bytes
    media_type: str
    filename: str


class GenerateReports:
    """El reporte de un audio o de una carpeta.

    Args:
        audios: Los audios (con la seguridad por filas de quien pide).
        cases: Las carpetas.
        documents: Quien dibuja el PDF o el HTML.
        log: La bitácora.
        clock: La hora actual (UTC).
    """

    def __init__(
        self,
        *,
        audios: AudioStore,
        cases: CaseStore,
        documents: ReportDocumentsPort,
        log: ReportLogPort,
        clock: Callable[[], datetime],
    ) -> None:
        self._audios = audios
        self._cases = cases
        self._documents = documents
        self._log = log
        self._clock = clock

    async def audio(
        self, user: AuthUser, ip: str | None, audio_id: int, fmt: ReportFormat
    ) -> ReportFile:
        """El reporte de un audio transcrito.

        Args:
            user: Quién lo pide.
            ip: IP de la petición.
            audio_id: El audio.
            fmt: PDF o HTML.

        Returns:
            El archivo.

        Raises:
            AudioNotFoundError: Si no existe o no lo ve.
            AudioNotReadyError: Si todavía no tiene texto.
        """
        detail = await self._audios.get(audio_id)
        if detail is None:
            raise AudioNotFoundError(_AUDIO_NOT_FOUND)
        if detail.audio.status is not AudioStatus.DONE:
            raise AudioNotReadyError(_NOT_READY, {"status": str(detail.audio.status)})
        case = None
        if detail.audio.case_id is not None:
            case = await self._cases.get(detail.audio.case_id)
        data = ReportData(
            kind=ReportKind.AUDIO,
            title=detail.audio.name,
            case=case,
            audios=(detail,),
            total_audios=1,
            generated_at=self._clock(),
            generated_by=user.display_name,
        )
        report = await self._render(data, audio_id, fmt)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_AUDIO_REPORT,
            {"format": fmt.value, "name": detail.audio.name},
        )
        await self._log.log(ReportKind.AUDIO, audio_id, audit)
        return report

    async def case(
        self, user: AuthUser, ip: str | None, case_id: int, fmt: ReportFormat
    ) -> ReportFile:
        """El reporte de una carpeta con sus audios.

        Args:
            user: Quién lo pide.
            ip: IP de la petición.
            case_id: La carpeta.
            fmt: PDF o HTML.

        Returns:
            El archivo.

        Raises:
            CaseNotFoundError: Si no existe o no la ve.
        """
        case = await self._cases.get(case_id)
        if case is None:
            raise CaseNotFoundError(_CASE_NOT_FOUND)
        listed = await self._audios.find(
            user.user_id, AudioFilter(case_id=case_id, limit=MAX_CASE_REPORT_AUDIOS)
        )
        details: list[AudioDetail] = []
        # La lista viene del más nuevo al más viejo; el reporte va en orden.
        for audio in sorted(listed, key=lambda item: (item.created_at, item.id)):
            if audio.status is AudioStatus.DONE:
                found = await self._audios.get(audio.id)
                if found is not None:
                    details.append(found)
                    continue
            details.append(AudioDetail(audio=audio, segments=()))
        data = ReportData(
            kind=ReportKind.CASE,
            title=case.name,
            case=case,
            audios=tuple(details),
            total_audios=max(case.audio_count, len(details)),
            generated_at=self._clock(),
            generated_by=user.display_name,
        )
        report = await self._render(data, case_id, fmt)
        audit = AuditEntry(
            Actor(user.username, ip),
            ACTION_CASE_REPORT,
            {"format": fmt.value, "name": case.name, "audios": len(details)},
        )
        await self._log.log(ReportKind.CASE, case_id, audit)
        return report

    async def _render(self, data: ReportData, entity_id: int, fmt: ReportFormat) -> ReportFile:
        if fmt is ReportFormat.PDF:
            content = await asyncio.to_thread(self._documents.pdf, data)
        else:
            page = await asyncio.to_thread(self._documents.html, data)
            content = page.encode("utf-8")
        day = data.generated_at.astimezone(MEXICO_CITY).date()
        return ReportFile(
            content=content,
            media_type=_MEDIA_TYPE[fmt],
            filename=report_filename(data.kind, entity_id, fmt, day),
        )
