"""``GenerateReports`` con audios y carpetas en memoria (F5).

- el de un audio: solo si se ve y ya tiene texto; lleva su carpeta;
- el de una carpeta: todos sus audios en orden, los que no terminaron sin
  texto, y cuántos tiene en total;
- nombre neutro, tipo del archivo y registro en la bitácora.
"""

from dataclasses import dataclass, field, replace

import pytest

from app.application.audit import AuditEntry
from app.application.ports.reports import ReportData
from app.application.use_cases.reports import (
    ACTION_AUDIO_REPORT,
    ACTION_CASE_REPORT,
    GenerateReports,
)
from app.domain.access import AuthUser, Role
from app.domain.audios import AudioNotFoundError, AudioStatus
from app.domain.errors import CaseNotFoundError
from app.domain.reports import AudioNotReadyError, ReportFormat, ReportKind
from tests.unit.fake_audios import FakeAudios, FakeCases
from tests.unit.report_data import ANALYSIS, SEGMENTS, WHEN, audio, case

pytestmark = pytest.mark.anyio

ANA = AuthUser(2, "ana", "Ana Pérez", Role.USER)
PEPE = AuthUser(3, "pepe", "Pepe López", Role.USER)


class FakeDocuments:
    """Quien dibuja: guarda lo que le pidieron y regresa un archivo de mentira."""

    def __init__(self) -> None:
        self.seen: list[ReportData] = []

    def pdf(self, data: ReportData) -> bytes:
        self.seen.append(data)
        return b"%PDF-falso"

    def html(self, data: ReportData) -> str:
        self.seen.append(data)
        return "<p>señal</p>"


@dataclass
class FakeLog:
    entries: list[tuple[ReportKind, int, AuditEntry]] = field(default_factory=list)

    async def log(self, kind: ReportKind, entity_id: int, audit: AuditEntry) -> None:
        self.entries.append((kind, entity_id, audit))


class World:
    def __init__(self) -> None:
        self.audios = FakeAudios(cases={7: ANA.user_id})
        self.cases = FakeCases()
        self.cases.cases[7] = case()
        self.documents = FakeDocuments()
        self.log = FakeLog()
        self.reports = GenerateReports(
            audios=self.audios,
            cases=self.cases,
            documents=self.documents,
            log=self.log,
            clock=lambda: WHEN,
        )
        # Del más nuevo al más viejo en ids, pero subidos en otro orden.
        self.audios.audios[1] = audio(1, minutes_later=10)
        self.audios.segments[1] = SEGMENTS
        self.audios.analyses[1] = ANALYSIS
        self.audios.audios[2] = audio(2, name="en cola.mp3", status=AudioStatus.QUEUED)
        self.audios.audios[3] = audio(3, name="otra.wav", case_id=None)
        self.audios.segments[3] = SEGMENTS

    def as_user(self, user: AuthUser) -> None:
        self.audios.viewer = user.user_id
        self.cases.viewer = user.user_id


@pytest.fixture
def world() -> World:
    found = World()
    found.as_user(ANA)
    return found


async def test_el_reporte_de_un_audio(world: World) -> None:
    report = await world.reports.audio(ANA, "198.51.100.7", 1, ReportFormat.PDF)

    data = world.documents.seen[0]
    assert (report.content, report.media_type) == (b"%PDF-falso", "application/pdf")
    assert report.filename == "transcriptor-audio-1-20261209.pdf"
    assert (data.kind, data.title, data.total_audios) == (ReportKind.AUDIO, audio(1).name, 1)
    assert data.case is not None
    assert data.case.name == "Robo «Polanco»"
    assert data.audios[0].analysis == ANALYSIS
    assert (data.generated_at, data.generated_by) == (WHEN, "Ana Pérez")
    kind, entity_id, entry = world.log.entries[0]
    assert (kind, entity_id, entry.action) == (ReportKind.AUDIO, 1, ACTION_AUDIO_REPORT)
    assert dict(entry.payload) == {"format": "pdf", "name": audio(1).name}
    assert (entry.actor.user_id, entry.actor.ip) == ("ana", "198.51.100.7")


async def test_el_html_baja_en_utf8_y_sin_carpeta(world: World) -> None:
    report = await world.reports.audio(ANA, None, 3, ReportFormat.HTML)

    assert report.content == "<p>señal</p>".encode()
    assert report.media_type == "text/html; charset=utf-8"
    assert report.filename.endswith(".html")
    assert world.documents.seen[0].case is None


async def test_un_audio_que_no_se_ve_o_sin_texto_no_tiene_reporte(world: World) -> None:
    with pytest.raises(AudioNotReadyError) as not_ready:
        await world.reports.audio(ANA, None, 2, ReportFormat.PDF)
    world.as_user(PEPE)
    with pytest.raises(AudioNotFoundError):
        await world.reports.audio(PEPE, None, 1, ReportFormat.PDF)

    assert not_ready.value.details == {"status": "queued"}
    assert world.log.entries == []


async def test_el_reporte_de_una_carpeta(world: World) -> None:
    report = await world.reports.case(ANA, None, 7, ReportFormat.PDF)

    data = world.documents.seen[0]
    assert report.filename == "transcriptor-carpeta-7-20261209.pdf"
    assert (data.kind, data.title, data.total_audios) == (ReportKind.CASE, "Robo «Polanco»", 2)
    # En el orden en que se subieron; el que no terminó va sin texto.
    assert [(d.audio.id, len(d.segments)) for d in data.audios] == [(2, 0), (1, 2)]
    kind, entity_id, entry = world.log.entries[0]
    assert (kind, entity_id, entry.action) == (ReportKind.CASE, 7, ACTION_CASE_REPORT)
    assert dict(entry.payload) == {"format": "pdf", "name": "Robo «Polanco»", "audios": 2}


async def test_la_carpeta_dice_cuantos_tiene_aunque_pase_del_tope(world: World) -> None:
    world.cases.cases[7] = replace(case(), audio_count=250)

    await world.reports.case(ANA, None, 7, ReportFormat.HTML)

    assert world.documents.seen[0].total_audios == 250


async def test_una_carpeta_que_no_se_ve(world: World) -> None:
    world.as_user(PEPE)

    with pytest.raises(CaseNotFoundError):
        await world.reports.case(PEPE, None, 7, ReportFormat.PDF)
