"""Los reportes no dicen cómo ni con qué se hizo algo (regla de Benji, 11-12/12/2026).

Ni el PDF (su texto) ni el HTML (su código entero, con la hoja y el script
que lleva adentro, también los nombres de sus clases) nombran la IA, un
proveedor, un modelo, el «motor», los tokens ni un costo en dinero. Se arma
un reporte inventado con todo lo que puede salir: lo que dijo la IA (tema,
valoración, papeles, temas para la fiscalía, una posible clave, un lugar),
una palabra dudosa, un renglón corregido a mano, una letra unida a mano
(«Letras unidas a mano: C → B»), un renglón que cambió
después del análisis, el resumen de respaldo (el extractivo cuando la IA no
respondió) y uno hecho por la IA; también el de una carpeta con un audio
que falló, el de un audio sin habla y el de un análisis que no supo de qué
trata la conversación ni dio temas para la fiscalía (los respaldos que
antes decían «El motor…» y «La IA…»). Las palabras salen de
``app/domain/technical_words.json``, la misma lista que revisan la pantalla
(``frontend/src/ui/texts.guard.test.tsx``) y ``shown_error``.
"""

import io
import json
import re
from dataclasses import replace
from datetime import timedelta

import pytest
from pypdf import PdfReader

from app.adapters.reports.render import ReportRenderer
from app.application.ports.reports import ReportData
from app.application.use_cases.analysis import FALLBACK_SUFFIX
from app.domain.audios import AudioDetail, AudioStatus
from app.domain.insight import ConversationSubject
from app.domain.reports import ReportKind
from app.domain.technical_words import TECHNICAL_WORDS_FILE
from app.domain.transcription import ManualEdit
from tests.unit.report_data import (
    WHEN,
    audio_report,
    case,
    detail,
    with_insight,
    without_analysis,
)

# Lo que no puede leerse: la lista que revisan también la pantalla y los
# errores (``technical_words.json``). Se lee aquí del archivo, no de la
# expresión del dominio, para que la guarda no dependa del código que revisa.
_WORDS = json.loads(TECHNICAL_WORDS_FILE.read_text(encoding="utf-8"))
FORBIDDEN = re.compile("|".join(_WORDS["patterns"]), re.IGNORECASE)
# Lo que el HTML lleva en base64 (letras, logo y la huella del script): no
# son palabras, y una combinación de letras podría parecer una.
_BASE64_DATA = re.compile(r"data:[a-z0-9.+/-]+;base64,[A-Za-z0-9+/=]+")
_CSP_HASH = re.compile(r"sha256-[A-Za-z0-9+/=]+")


@pytest.fixture(scope="module")
def renderer() -> ReportRenderer:
    return ReportRenderer()


def _everything() -> AudioDetail:
    """El audio con IA, un renglón corregido después del análisis y el resumen de respaldo.

    El segundo renglón, además, era de una letra «C» que se unió a mano con B.
    """
    found = with_insight()
    assert found.analysis is not None
    first, second = found.segments
    later = WHEN + timedelta(minutes=5)
    # El primero se corrigió antes del análisis; el segundo, después.
    before = ManualEdit(4, "Luis Gómez", WHEN, first.text, first.speaker)
    after = ManualEdit(4, "Luis Gómez", later, second.text, "C")
    corrected = replace(first, text="¿Ya llegó el pollo? Mañana me pagas la cuota.", edit=before)
    stale = replace(second, text="Sí, ya lo tenemos en la casa de seguridad.", edit=after)
    stale = replace(stale, changed_at=later)
    fallback = replace(found.analysis, summary_engine="extractivo" + FALLBACK_SUFFIX)
    return replace(found, segments=(corrected, stale), analysis=fallback)


def _silent() -> AudioDetail:
    """Un audio listo en el que no se encontró habla: sin renglones ni análisis."""
    return replace(without_analysis(), segments=())


def _no_subject() -> AudioDetail:
    """Un análisis que no supo de qué trata la conversación ni dio temas para la fiscalía."""
    found = with_insight()
    assert found.analysis is not None
    assert found.analysis.insight is not None
    insight = replace(found.analysis.insight, subject=ConversationSubject("", ""), topics=())
    return replace(found, analysis=replace(found.analysis, insight=insight))


def _reports() -> dict[str, ReportData]:
    failed = detail(3, name="falló.ogg", status=AudioStatus.FAILED, minutes_later=5)
    folder = ReportData(
        kind=ReportKind.CASE,
        title=case().name,
        case=case(audio_count=3),
        audios=(_everything(), with_insight(), failed),
        total_audios=3,
        generated_at=WHEN,
        generated_by="Ana Pérez",
    )
    return {
        "respaldo": audio_report(_everything()),
        "resumen de la IA": audio_report(with_insight()),
        "carpeta": folder,
        "sin habla": audio_report(_silent()),
        "sin tema": audio_report(_no_subject()),
    }


# Lo que cada reporte tiene que traer: si dejara de traerlo, la revisión de
# abajo no lo estaría revisando. Los tres respaldos («sin habla» y «sin
# tema») son los que antes decían «El motor no encontró habla…», «La IA no
# encontró nada…» y «La IA no pudo decir…» (revisión del 14/12/2026).
_SHOWS: dict[str, tuple[str, ...]] = {
    "respaldo": (
        "Tema de la conversación",
        "Resumen breve: las frases con más hallazgos.",
        "Letras unidas a mano: C → B.",
    ),
    "resumen de la IA": ("Tema de la conversación", "Revísalo contra el audio."),
    "carpeta": ("Tema de la conversación", "Resumen breve: las frases con más hallazgos."),
    "sin habla": ("No se encontró habla en este audio.",),
    "sin tema": (
        "No se pudo decir de qué trata esta conversación.",
        "No se encontró nada de interés para la fiscalía.",
    ),
}


def _pdf_text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _readable(html: str) -> str:
    """El HTML sin lo que va en base64."""
    return _CSP_HASH.sub("", _BASE64_DATA.sub("", html))


def _one_line(text: str) -> str:
    """El texto en un solo renglón: el PDF corta las frases largas."""
    return " ".join(text.split())


def test_la_expresion_atrapa_lo_que_no_se_dice() -> None:
    for said in (
        *_WORDS["caught"],
        "Análisis hecho por IA",
        "Motor del resumen: Extractivo",
        # El nombre de una clase en el código del HTML entregado.
        '<ul class="tr-ai-temas tr-finds">',
    ):
        assert FORBIDDEN.search(said), said
    for fine in _WORDS["allowed"]:
        assert FORBIDDEN.search(fine) is None, fine


def test_el_reporte_inventado_trae_todo_lo_que_puede_salir(renderer: ReportRenderer) -> None:
    # Si el reporte de prueba dejara de traer algo, la revisión de abajo no
    # lo estaría revisando.
    page = renderer.html(_reports()["respaldo"])

    for expected in (
        "Tema de la conversación",
        "Valoración: Alta",
        "Temas para la fiscalía",
        "Posibles claves",
        "Palabra dudosa",
        "corregido a mano",
        "renglón cambió después del último análisis",
        "Resumen breve: las frases con más hallazgos.",
    ):
        assert expected in page, expected
    assert "Revísalo contra el audio." in renderer.html(_reports()["resumen de la IA"])


@pytest.mark.parametrize("name", list(_SHOWS))
def test_el_pdf_no_dice_como_se_hizo(renderer: ReportRenderer, name: str) -> None:
    report = _reports()[name]

    text = _pdf_text(renderer.pdf(report))
    markup = renderer.pdf_markup(report)

    for shown in _SHOWS[name]:
        # Los rótulos del PDF van en mayúsculas (text-transform).
        assert shown.upper() in _one_line(text).upper(), shown
    assert FORBIDDEN.findall(text) == []
    # El marcado también (los títulos y rótulos que el texto no muestra).
    assert FORBIDDEN.findall(_readable(markup)) == []


@pytest.mark.parametrize("name", list(_SHOWS))
def test_el_html_no_dice_como_se_hizo(renderer: ReportRenderer, name: str) -> None:
    page = renderer.html(_reports()[name])

    for shown in _SHOWS[name]:
        assert shown in page, shown
    # Todo el archivo: el texto, los atributos y la hoja y el script que
    # lleva adentro (sin sus comentarios).
    assert FORBIDDEN.findall(_readable(page)) == []
    assert "/*" not in page
