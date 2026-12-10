"""El reporte de un audio o de una carpeta en PDF o HTML (F5).

- ``GET /audios/{id}/report?format=pdf|html``: el de un audio que quien
  pide ve y que ya tiene texto (si no, 409 ``audio_not_ready``).
- ``GET /cases/{id}/report?format=pdf|html``: el de una carpeta que quien
  pide ve, con sus audios.

El archivo baja con un nombre neutro (``transcriptor-audio-12-20261209.pdf``)
y ``Cache-Control: no-store``: lleva el texto de una investigación. Cada
reporte queda en la bitácora (``report.audio_generated`` o
``report.case_generated``).

No hace: no arma el reporte (``GenerateReports``) ni lo guarda.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from app.api.auth import CurrentUser, client_ip
from app.api.errors import error_responses
from app.application.use_cases.reports import GenerateReports, ReportFile
from app.domain.reports import ReportFormat

router = APIRouter(
    tags=["reportes"],
    responses=error_responses(status.HTTP_401_UNAUTHORIZED, status.HTTP_404_NOT_FOUND),
)

AudioId = Annotated[int, Path(ge=1)]
CaseId = Annotated[int, Path(ge=1)]
# «format» en la dirección; en Python se llama fmt para no tapar format().
Format = Annotated[
    ReportFormat, Query(alias="format", description="pdf o html (un solo archivo, sin internet).")
]

_FILE_RESPONSES: dict[int | str, dict[str, object]] = {
    status.HTTP_200_OK: {
        "description": "El archivo del reporte.",
        "content": {"application/pdf": {}, "text/html": {}},
    }
}


def get_reports(request: Request) -> GenerateReports:
    """El caso de uso armado al arrancar (las pruebas lo reemplazan)."""
    reports: GenerateReports = request.app.state.reports
    return reports


Reports = Annotated[GenerateReports, Depends(get_reports)]


def _download(report: ReportFile) -> Response:
    return Response(
        content=report.content,
        media_type=report.media_type,
        headers={
            # El nombre solo trae letras, números y guiones (report_filename).
            "Content-Disposition": f'attachment; filename="{report.filename}"',
            # Lleva el texto de una investigación: que nadie en medio lo guarde.
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/audios/{audio_id}/report",
    summary="Reporte de un audio (PDF o HTML)",
    response_class=Response,
    responses={**_FILE_RESPONSES, **error_responses(status.HTTP_409_CONFLICT)},
)
async def audio_report(
    audio_id: AudioId, fmt: Format, request: Request, user: CurrentUser, reports: Reports
) -> Response:
    """Genera el reporte de un audio transcrito y lo deja en la bitácora."""
    report = await reports.audio(user, client_ip(request), audio_id, fmt)
    return _download(report)


@router.get(
    "/cases/{case_id}/report",
    summary="Reporte de una carpeta con sus audios (PDF o HTML)",
    response_class=Response,
    responses=_FILE_RESPONSES,
)
async def case_report(
    case_id: CaseId, fmt: Format, request: Request, user: CurrentUser, reports: Reports
) -> Response:
    """Genera el reporte de una carpeta y lo deja en la bitácora."""
    report = await reports.case(user, client_ip(request), case_id, fmt)
    return _download(report)
