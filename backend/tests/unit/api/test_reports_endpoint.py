"""``GET /audios/{id}/report`` y ``GET /cases/{id}/report`` con datos en memoria (F5).

Sin ``lifespan`` (sin PostgreSQL): el caso de uso se arma con los dobles de
audios y carpetas y un dibujante de mentira. Que el PDF y el HTML salgan
bien lo revisa ``tests/unit/adapters/test_report_render.py``.
"""

from collections.abc import AsyncIterator

import httpx2
import pytest

from app.api.auth import get_current_user
from app.api.v1.reports import get_reports
from app.application.use_cases.reports import GenerateReports
from app.core.config import Settings
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioStatus
from app.main import create_app
from tests.unit.application.test_reports_use_case import FakeDocuments, FakeLog
from tests.unit.fake_audios import FakeAudios, FakeCases
from tests.unit.report_data import ANALYSIS, SEGMENTS, WHEN, audio, case

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana Pérez", Role.USER)


@pytest.fixture
async def http() -> AsyncIterator[httpx2.AsyncClient]:
    audios = FakeAudios(cases={7: ANA.user_id})
    audios.audios[1] = audio(1)
    audios.segments[1] = SEGMENTS
    audios.analyses[1] = ANALYSIS
    audios.audios[2] = audio(2, status=AudioStatus.TRANSCRIBING)
    cases = FakeCases()
    cases.cases[7] = case()
    audios.viewer = cases.viewer = ANA.user_id
    reports = GenerateReports(
        audios=audios,
        cases=cases,
        documents=FakeDocuments(),
        log=FakeLog(),
        clock=lambda: WHEN,
    )
    application = create_app(Settings(auth_mode="dev"))
    application.dependency_overrides[get_reports] = lambda: reports
    application.dependency_overrides[get_current_user] = lambda: ANA
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=application), base_url="http://localhost"
    ) as client:
        yield client


async def test_baja_el_reporte_de_un_audio(http: httpx2.AsyncClient) -> None:
    response = await http.get("/api/v1/audios/1/report", params={"format": "pdf"})

    assert response.status_code == 200
    assert response.content == b"%PDF-falso"
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == (
        'attachment; filename="transcriptor-audio-1-20261209.pdf"'
    )
    assert response.headers["cache-control"] == "no-store"
    # «nosniff» lo pone nginx a todo (encabezados-seguridad.conf); aquí no se repite.
    assert "x-content-type-options" not in response.headers


async def test_baja_el_reporte_de_una_carpeta_en_html(http: httpx2.AsyncClient) -> None:
    response = await http.get("/api/v1/cases/7/report", params={"format": "html"})

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["content-disposition"].endswith('carpeta-7-20261209.html"')
    assert response.text == "<p>señal</p>"


async def test_los_errores_del_reporte(http: httpx2.AsyncClient) -> None:
    not_ready = await http.get("/api/v1/audios/2/report", params={"format": "pdf"})
    missing = await http.get("/api/v1/audios/99/report", params={"format": "pdf"})
    no_case = await http.get("/api/v1/cases/8/report", params={"format": "pdf"})
    bad_format = await http.get("/api/v1/audios/1/report", params={"format": "docx"})
    no_format = await http.get("/api/v1/audios/1/report")

    assert (not_ready.status_code, not_ready.json()["error"]["code"]) == (409, "audio_not_ready")
    assert missing.status_code == 404
    assert no_case.status_code == 404
    assert (bad_format.status_code, no_format.status_code) == (422, 422)
