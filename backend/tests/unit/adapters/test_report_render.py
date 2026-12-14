"""El reporte en PDF y en HTML (``app.adapters.reports``, F5), con datos inventados.

- el PDF sale, se lee (con la ñ y los acentos) y trae lo de la pantalla:
  nivel, temas, resumen, hallazgos y transcripción por hablante;
- las palabras detectadas van resaltadas con el color de su tema;
- el de una carpeta lista todos sus audios y solo dibuja los que tienen texto;
- el HTML no pide nada afuera: letras en ``data:`` y el script con su huella
  en la política de contenido;
- lo que escribió una persona (nombres, notas) entra escapado.
"""

import io
import re
from dataclasses import replace

import pytest
from pypdf import PdfReader

from app.adapters.reports.labels import (
    clock_text,
    engine_name,
    interest_text,
    language_name,
    mexico_datetime,
    size_text,
    summary_by_ai,
)
from app.adapters.reports.render import ReportRenderer, csp_hash, inline_safe
from app.adapters.reports.view import audio_view, case_topics, gauge_svg
from app.application.use_cases.analysis import FALLBACK_SUFFIX
from app.domain.analysis import InterestLabel
from tests.unit.report_data import (
    WHEN,
    audio_report,
    case_report,
    detail,
    without_analysis,
)


@pytest.fixture(scope="module")
def renderer() -> ReportRenderer:
    return ReportRenderer()


def _pdf_text(content: bytes) -> str:
    reader = PdfReader(io.BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_el_pdf_de_un_audio_trae_lo_de_la_pantalla(renderer: ReportRenderer) -> None:
    content = renderer.pdf(audio_report())

    text = _pdf_text(content)
    assert content.startswith(b"%PDF")
    for expected in ("llamada ñandú 01.wav", "Cocaína", "Mañana pagas la", "casa de seguridad"):
        assert expected in text
    assert "Página 1 de" in text


def test_el_pdf_resalta_cada_palabra_con_el_color_de_su_tema(renderer: ReportRenderer) -> None:
    markup = renderer.pdf_markup(audio_report())

    assert '<span class="mark t-violet">el pollo</span>' in markup
    assert '<span class="mark t-amber">cuota</span>' in markup
    assert '<span class="mark t-amber">casa de seguridad</span>' in markup
    assert "Hablante A" in markup
    assert "Hablante B" in markup
    # El resumen extractivo no lleva la nota de la IA.
    assert "Resumen hecho por IA" not in markup
    assert "Extractivo (sin IA)" in markup


def test_el_pdf_de_una_carpeta_lista_todos_y_dibuja_los_que_tienen_texto(
    renderer: ReportRenderer,
) -> None:
    markup = renderer.pdf_markup(case_report(total=5))

    assert "Reporte de carpeta" in markup
    assert "Robo «Polanco»" in markup
    assert "falló.ogg" in markup
    assert markup.count('<section class="audio">') == 1
    assert "Llamadas del 8 de diciembre." in markup
    assert "El reporte trae los primeros 2 de 5 audios" in markup
    assert _pdf_text(renderer.pdf(case_report())).count("Extorsión y secuestro") >= 1


def test_resumen_de_respaldo_no_dice_ia(renderer: ReportRenderer) -> None:
    # Si la IA no respondió, el resumen es el extractivo con la nota del
    # respaldo en su motor; antes se anunciaba como «hecho por IA» (A14-1).
    found = detail()
    assert found.analysis is not None
    fallback = replace(
        found, analysis=replace(found.analysis, summary_engine="extractivo" + FALLBACK_SUFFIX)
    )

    for page in (
        renderer.pdf_markup(audio_report(fallback)),
        renderer.html(audio_report(fallback)),
    ):
        assert "Resumen hecho por IA" not in page
        assert "sin IA: el motor no respondió" in page
    assert not summary_by_ai("extractivo" + FALLBACK_SUFFIX)


def test_un_audio_sin_analisis_lo_dice(renderer: ReportRenderer) -> None:
    markup = renderer.pdf_markup(audio_report(without_analysis()))

    assert "todavía no se analiza" in markup
    assert "Sin análisis" in markup


def test_lo_que_escribio_una_persona_entra_escapado(renderer: ReportRenderer) -> None:
    hostile = detail(name='<img src=x onerror="alert(1)">.wav')

    for page in (renderer.pdf_markup(audio_report(hostile)), renderer.html(audio_report(hostile))):
        assert "<img src=x" not in page
        assert "&lt;img src=x" in page


def test_el_html_no_pide_nada_afuera(renderer: ReportRenderer) -> None:
    page = renderer.html(case_report())

    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    script = re.search(r"<script>(.*)</script>", page, re.DOTALL)
    assert policy is not None
    assert script is not None
    assert "default-src 'none'" in policy.group(1)
    assert f"script-src '{csp_hash(script.group(1))}'" in policy.group(1)
    assert "data:font/woff2;base64," in page
    assert 'url("orbitron' not in page
    assert not re.search(r"""(src|href)=["']https?:""", page)
    assert not re.search(r"url\(['\"]?https?:", page)


def test_el_html_trae_la_transcripcion_resaltada_y_los_hallazgos(
    renderer: ReportRenderer,
) -> None:
    page = renderer.html(audio_report())

    assert 'data-clave="el pollo = Cocaína · Narcotráfico"' in page
    assert 'data-goto="audio-1-l1"' in page
    assert 'id="audio-1-l1"' in page
    assert '<div class="tr-level-name">Alto</div>' in page
    assert "Nivel de interés" in page
    assert page.count("<article") == 1


def test_el_script_no_puede_cerrar_su_etiqueta() -> None:
    assert inline_safe("let a = 1;") == "let a = 1;"
    with pytest.raises(ValueError, match="etiqueta"):
        inline_safe("x = '</script>'")


def test_el_medidor_del_nivel() -> None:
    empty = gauge_svg(0, "#ff3333", "#000000")
    full = gauge_svg(100, "#ff3333", "#000000")
    high = gauge_svg(82, "#ff3333", "#000000")
    low = gauge_svg(30, "#ff3333", "#000000")

    assert "<path" not in empty
    assert full.count("<circle") == 2
    assert " 0 1 1 " in high
    assert " 0 0 1 " in low
    assert gauge_svg(250, "#ff3333", "#000000") == full


def test_la_vista_del_audio() -> None:
    view = audio_view(detail())

    assert (view.level, view.level_text, view.level_color) == (82, "Alto · 82", "red")
    assert view.level_note == "2 temas · 3 hallazgos"
    assert [topic.name for topic in view.topics] == ["Extorsión y secuestro", "Narcotráfico"]
    assert [(row.time, row.speaker) for row in view.findings] == [
        ("00:01", "Hablante A"),
        ("00:01", "Hablante A"),
        ("00:05", "Hablante B"),
    ]
    assert [line.marked for line in view.lines] == [True, True]
    assert ("Motor", "Whisper local (large-v3)") in view.meta


def test_los_temas_de_la_carpeta() -> None:
    views = [audio_view(detail(1)), audio_view(detail(2)), audio_view(without_analysis())]

    topics = case_topics(views)

    assert [(t.name, t.audios, t.hits, t.top) for t in topics] == [
        ("Extorsión y secuestro", 2, 4, 70),
        ("Narcotráfico", 2, 2, 39),
    ]


def test_las_palabras_del_reporte() -> None:
    assert (clock_text(65), clock_text(3723), clock_text(-3)) == ("01:05", "1:02:03", "00:00")
    assert mexico_datetime(WHEN) == "09/12/2026 14:30"
    assert mexico_datetime(None) == "—"
    assert (size_text(2048), size_text(5 * 1024 * 1024)) == ("2 KB", "5.0 MB")
    assert interest_text(82, InterestLabel.HIGH) == "Alto · 82"
    assert interest_text(0, InterestLabel.NONE) == "Sin hallazgos"
    assert interest_text(None, None) == "Sin análisis"
    assert (language_name("es"), language_name("xx")) == ("Español", "xx")
    assert engine_name("claude/claude-sonnet-5-5") == "Claude (claude-sonnet-5-5)"
    assert (engine_name("extractivo"), engine_name("")) == ("Extractivo (sin IA)", "—")
    assert summary_by_ai("ollama/qwen2.5:3b")
    assert not summary_by_ai("extractivo")
