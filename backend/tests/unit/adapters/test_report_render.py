"""El reporte en PDF y en HTML (``app.adapters.reports``, F5), con datos inventados.

- el PDF sale, se lee (con la ñ y los acentos) y trae lo de la pantalla:
  nivel, temas, resumen, hallazgos y transcripción por hablante;
- las palabras detectadas van resaltadas con el color de su tema;
- el de una carpeta lista todos sus audios y solo dibuja los que tienen texto;
- el HTML no pide nada afuera: letras en ``data:`` y el script con su huella
  en la política de contenido;
- lo que escribió una persona (nombres, notas) entra escapado;
- F7: con la IA, el tema, los hablantes con su papel, los temas para la
  fiscalía, las posibles claves y las palabras dudosas; sin la IA, ninguno
  de sus bloques;
- la voz que la IA cree que es la misma que otra letra lo dice en los dos,
  como en la pantalla («posiblemente la misma voz que A», 14/12/2026);
- F7, parte 2: el renglón corregido a mano lleva su marca (con quién y
  cuándo) y el encabezado del audio dice cuántos se corrigieron; con
  «misma voz», las dos marcas conviven, y un renglón que cambió después
  del análisis le quita la cita al hablante pero no su «misma voz», salvo
  que la otra letra ya no hable o ya sea otra persona (la letra libre que
  se volvió a usar no hereda el papel, el apodo ni la «misma voz»).
"""

import io
import re
from dataclasses import replace
from datetime import timedelta

import pytest
from pypdf import PdfReader

from app.adapters.reports.labels import (
    SPEAKER_COLORS,
    category_name,
    clock_text,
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
    stale_note,
    summary_note,
)
from app.adapters.reports.render import (
    WEB_SCRIPT,
    WEB_STYLESHEET,
    ReportRenderer,
    csp_hash,
    inline_safe,
    strip_comments,
)
from app.adapters.reports.view import audio_view, case_topics, gauge_svg
from app.application.use_cases.analysis import FALLBACK_SUFFIX
from app.domain.analysis import InterestLabel
from app.domain.audios import AudioDetail
from app.domain.corrections import MergedSpeaker
from app.domain.insight import Confidence, CrimeCategory, Evidence, SpeakerProfile, SpeakerRole
from app.domain.joining import join_segments
from app.domain.transcription import ManualEdit, Segment
from tests.unit.report_data import (
    INSIGHT,
    WHEN,
    audio_report,
    case_report,
    detail,
    with_insight,
    without_analysis,
)


@pytest.fixture(scope="module")
def renderer() -> ReportRenderer:
    return ReportRenderer()


def _body(markup: str) -> str:
    """Lo que va después de la hoja de estilo (sus reglas nombran los bloques)."""
    return markup.split("</style>", 1)[1]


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
    # El resumen breve lo dice, sin decir con qué se hizo.
    assert "Resumen breve: las frases con más hallazgos." in markup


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


def test_la_tabla_de_la_carpeta_lleva_la_valoracion(renderer: ReportRenderer) -> None:
    # Como la tabla de «Audios»: bajo el nivel, la valoración con el color de
    # su categoría; en el PDF, sin «title», también el nombre de la categoría.
    # Un audio sin análisis de la IA no lleva nada.
    folder = replace(
        case_report(), audios=(with_insight(), detail(2, name="sin-ia.ogg")), total_audios=2
    )

    page = renderer.html(folder)
    pdf = renderer.pdf_markup(folder)

    assert (
        '<small class="tr-tabla-valoracion" title="Extorsión y secuestro · Valoración: Alta">'
        '<span class="color-3d t-amber" aria-hidden="true"></span>Valoración: Alta'
        '<span class="sr-only"> · Extorsión y secuestro</span></small>'
    ) in page
    assert page.count('class="tr-tabla-valoracion"') == 1
    assert (
        '<small class="valoracion t-amber"><span class="swatch"></span>'
        "Valoración: Alta<br>Extorsión y secuestro</small>"
    ) in pdf
    assert pdf.count('class="valoracion ') == 1


def test_resumen_de_respaldo_no_dice_con_que_se_hizo(renderer: ReportRenderer) -> None:
    # Si la IA no respondió, el resumen es el extractivo con la nota del
    # respaldo en su motor; antes se anunciaba como «hecho por IA» (A14-1)
    # y después decía su motor. Ahora es el resumen breve, sin «IA» ni motor
    # (regla de Benji, 11-12/12/2026).
    found = detail()
    assert found.analysis is not None
    fallback = replace(
        found, analysis=replace(found.analysis, summary_engine="extractivo" + FALLBACK_SUFFIX)
    )

    for page in (
        renderer.pdf_markup(audio_report(fallback)),
        renderer.html(audio_report(fallback)),
    ):
        assert "Resumen breve: las frases con más hallazgos." in page
        assert "sin IA" not in page
        assert "no respondió" not in page
    assert summary_note("extractivo" + FALLBACK_SUFFIX) == summary_note("extractivo")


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


def test_el_html_va_sin_los_comentarios_de_su_hoja_y_su_script(renderer: ReportRenderer) -> None:
    # Los comentarios son para quien programa y pueden decir cómo se hizo
    # algo (regla de Benji, 11-12/12/2026).
    code = "/* bloque\n   de dos */\n.a { color: red; }\n  // renglón\nlet b = 1; // se queda\n"
    assert strip_comments(code) == "\n.a { color: red; }\nlet b = 1; // se queda\n"
    assert "/*" in WEB_STYLESHEET.read_text(encoding="utf-8")
    assert "// " in WEB_SCRIPT.read_text(encoding="utf-8")

    page = renderer.html(audio_report())
    style = page.split("<style>", 1)[1].split("</style>", 1)[0]
    script = page.split("<script>", 1)[1].split("</script>", 1)[0]
    assert "/*" not in style
    assert "/*" not in script
    assert not re.search(r"^\s*//", script, re.MULTILINE)
    # El script sigue entero: la huella de la política es la del que va.
    assert "(function () {" in script
    assert f"script-src '{csp_hash(script)}'" in page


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
    # Sin el motor: no dice con qué se transcribió.
    assert [label for label, _ in view.meta] == [
        "Subido",
        "Por",
        "Duración",
        "Hablantes",
        "Idioma",
        "Archivo",
    ]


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
    assert summary_note("claude/claude-sonnet-5-5") == "Revísalo contra el audio."
    assert summary_note("extractivo") == "Resumen breve: las frases con más hallazgos."
    assert summary_note("") == ""


def test_pdf_lleva_tema_hablantes_temas_ia_y_claves(renderer: ReportRenderer) -> None:
    markup = renderer.pdf_markup(audio_report(with_insight()))

    assert '<div class="keep tema t-amber">' in markup
    assert "Cobro de cuota por una entrega" in markup
    assert "<b>Valoración: Alta</b>. Habla de cobrar una cuota." in markup
    assert '<p class="summary-note">Revísalo contra el audio.</p>' in markup
    assert "descart" not in _body(markup)
    assert "<b>Lugares:</b> la casa de seguridad (00:04)" in markup
    assert "Nivel calculado con el diccionario" in markup
    # Hablantes: A con su papel y apodo dudoso; B sin perfil.
    assert "A · Quien llama" in markup
    assert '«Chuy» <span class="muted">(dudoso)</span>' in markup
    assert f'<span class="voz" style="background: {SPEAKER_COLORS[1]}"></span>B' in markup
    assert '<h2 class="block-title">Temas para la fiscalía</h2>' in markup
    assert 'class="cita">«Mañana pagas la cuota.»</td>' in markup
    assert '<h2 class="block-title">Posibles claves</h2>' in markup
    assert '<td class="suggestion">el pollo</td>' in markup
    assert '<span class="duda">Sí</span>' in markup
    assert "Subrayado punteado: palabra dudosa; revísala en el audio." in markup
    text = _pdf_text(renderer.pdf(audio_report(with_insight())))
    assert "Cobro de cuota por una entrega" in text
    assert "TEMAS PARA LA FISCALÍA" in text.upper()


def test_html_lleva_banda_de_tema_y_leyenda(renderer: ReportRenderer) -> None:
    page = renderer.html(audio_report(with_insight()))

    assert '<section class="tr-tema t-amber"' in page
    assert '<span class="hud-chip t-amber">Extorsión y secuestro</span>' in page
    assert '<span class="hud-chip t-red" title="Habla de cobrar una cuota.' in page
    assert 'class="tr-mencion" data-goto="audio-1-l1">la casa de seguridad (00:04)' in page
    assert '<ul class="tr-voces" aria-label="Hablantes">' in page
    assert f'style="--hab: {SPEAKER_COLORS[0]}"' in page
    assert 'class="tr-voz-alias tr-voz-alias--duda"' in page
    assert '<span class="tr-duda" title="Palabra dudosa">Sí</span>' in page
    assert 'class="tr-find tr-fiscalia-tema t-amber" data-goto="audio-1-l0"' in page
    assert '<span class="tr-conf" data-level="high"' in page
    assert '<q class="tr-cita">Mañana pagas la cuota.</q>' in page
    assert '<li class="tr-sugerencia">' in page
    assert "descart" not in _body(page)
    assert '<p class="tr-tema-pie">Revísalo contra el audio.</p>' in page
    assert '<p class="tr-tema-pie">Motivo de la valoración: Habla de cobrar una cuota.' in page
    assert 'aria-label="Temas para la fiscalía (toca uno para ir a ese momento)"' in page
    # La carpeta muestra el tema en su tabla de audios.
    found = with_insight()
    folder = replace(case_report(), audios=(found,), total_audios=1)
    assert "<td>Cobro de cuota por una entrega</td>" in renderer.html(folder)
    assert "<td>Cobro de cuota por una entrega</td>" in renderer.pdf_markup(folder)


def test_sin_insight_no_dibuja_bloques_de_ia(renderer: ReportRenderer) -> None:
    pdf = _body(renderer.pdf_markup(audio_report()))
    page = _body(renderer.html(audio_report()))

    for markup in (pdf, page):
        assert "Tema de la conversación" not in markup
        assert "Temas para la fiscalía" not in markup
        assert "Posibles claves" not in markup
        assert "Subrayado punteado" not in markup
    assert '<section class="tr-tema' not in page
    assert 'class="tr-ia"' not in page
    # Los hablantes sí salen, con su letra y su color.
    assert '<h2 class="block-title">Hablantes</h2>' in pdf
    assert '<ul class="tr-voces" aria-label="Hablantes">' in page


def test_la_vista_con_la_ia() -> None:
    view = audio_view(with_insight())

    assert view.has_insight
    assert (view.category_name, view.category_color) == ("Extorsión y secuestro", "amber")
    assert (view.ai_level_text, view.ai_level_color) == ("Valoración: Alta", "red")
    assert [(s.title, s.role, s.alias, s.alias_doubtful) for s in view.speakers] == [
        ("A · Quien llama", "Quien llama", "Chuy", True),
        ("Hablante B", "", "", False),
    ]
    assert [row.speaker for row in view.findings] == ["A · Quien llama"] * 2 + ["Hablante B"]
    assert [(r.time, r.speaker, r.confidence, r.level) for r in view.ai_topics] == [
        ("00:00", "A · Quien llama", "Alta", "high")
    ]
    assert [m.text for m in view.places] == ["la casa de seguridad (00:04)"]
    assert [line.doubtful for line in view.lines] == [False, True]
    assert view.summary_note == "Revísalo contra el audio."


def _same_voice() -> AudioDetail:
    """El audio con IA, y B sin papel ni apodo pero que la IA cree que es A."""
    found = with_insight()
    assert found.analysis is not None
    echo = SpeakerProfile("B", SpeakerRole.UNKNOWN, "", None, Confidence.HIGH, None, same_as="A")
    insight = replace(INSIGHT, speakers=(*INSIGHT.speakers, echo))
    return replace(found, analysis=replace(found.analysis, insight=insight))


def test_la_vista_dice_si_una_voz_es_la_misma_que_otra() -> None:
    view = audio_view(_same_voice())

    assert [(s.letter, s.same_as) for s in view.speakers] == [
        ("A", ""),
        ("B", "posiblemente la misma voz que A"),
    ]
    # Sin la IA (o en un análisis de antes) no dice nada.
    assert [s.same_as for s in audio_view(with_insight()).speakers] == ["", ""]


def test_pdf_y_html_dicen_si_una_voz_es_la_misma_que_otra(renderer: ReportRenderer) -> None:
    report = audio_report(_same_voice())
    pdf = _body(renderer.pdf_markup(report))
    page = _body(renderer.html(report))

    # PDF: una nota mate junto a lo que hace, en la tabla de hablantes.
    assert '<span class="muted">posiblemente la misma voz que A</span>' in pdf
    # HTML: en la banda del tema (B entra aunque no tenga papel ni apodo) y
    # en la leyenda del texto, con la clase de la pantalla.
    voices = page.split('<ul class="tr-tema-voces">', 1)[1].split("</ul>", 1)[0]
    assert "Hablante B" in voices
    assert '<span class="tr-voz-misma">posiblemente la misma voz que A</span>' in voices
    legend = page.split('<ul class="tr-voces" aria-label="Hablantes">', 1)[1].split("</ul>", 1)[0]
    assert legend.count('<span class="tr-voz-misma">posiblemente la misma voz que A</span>') == 1
    # La hoja del HTML trae su estilo, como transcriptor.css.
    css = renderer.html(report).split("</style>", 1)[0]
    assert re.search(r"\.tr-voz \{[^}]*flex-wrap: wrap;", css)
    assert re.search(r"\.tr-voz-misma \{[^}]*color: var\(--hud-muted\);", css)
    # Sin nadie así, ni la nota ni B en la banda.
    plain = _body(renderer.html(audio_report(with_insight())))
    assert "misma voz" not in plain
    assert "misma voz" not in _body(renderer.pdf_markup(audio_report(with_insight())))


def test_las_palabras_de_la_ia() -> None:
    caller = SpeakerProfile("A", SpeakerRole.CALLER, "", None, Confidence.HIGH, None)
    unknown = SpeakerProfile("B", SpeakerRole.UNKNOWN, "", None, Confidence.HIGH, None)
    assert speaker_title("A", caller) == "A · Quien llama"
    assert speaker_title("B", unknown) == "Hablante B"
    assert speaker_title("C", None) == "Hablante C"
    assert (speaker_color("A"), speaker_color(" b ")) == SPEAKER_COLORS[:2]
    # Fuera de la A-F: la suma de sus códigos, como charCodeAt en la pantalla.
    assert speaker_color("G") == SPEAKER_COLORS[ord("G") % len(SPEAKER_COLORS)]
    assert speaker_color("AB") == SPEAKER_COLORS[(ord("A") + ord("B")) % len(SPEAKER_COLORS)]
    assert category_name(CrimeCategory.NONE) == "Sin relación con delitos"
    # El valor guardado no cambia; el nombre cubre también a los migrantes.
    assert category_name(CrimeCategory.HUMAN_TRAFFICKING) == "Trata o tráfico de personas"
    # Math.round sube los medios: 0.125 da 13 %, no 12 %.
    assert (percent_text(0.125), percent_text(1.7), percent_text(-1)) == ("13 %", "100 %", "0 %")
    # Quien habla, aunque sea muy poco, no habla «0 %» (como sharePercent).
    assert (percent_text(0.004), percent_text(0.005), percent_text(0)) == ("<1 %", "1 %", "0 %")
    assert share_title("Hablante B", 0.004) == "Hablante B habla menos del 1 % del tiempo"
    assert share_title("A · Quien llama", 0.58) == "A · Quien llama habla el 58 % del tiempo"
    # Como INSIGHT_TEXTS.sameAs de la pantalla.
    assert same_voice_text("A") == "posiblemente la misma voz que A"


def _corrected() -> AudioDetail:
    """El audio de siempre con el segundo renglón corregido a mano por Luis."""
    found = detail()
    first, second = found.segments
    edit = ManualEdit(4, "Luis Gómez", WHEN, "Sí, lo tenemos en la casa.", "A")
    return replace(found, segments=(first, replace(second, edit=edit)))


def test_la_vista_marca_el_renglon_corregido() -> None:
    view = audio_view(_corrected())

    assert [(line.edited, line.edited_by) for line in view.lines] == [
        (False, ""),
        (True, "Por Luis Gómez el 09/12/2026 14:30"),
    ]
    assert view.edited_note == (
        "1 renglón corregido a mano; el texto original se conserva en el sistema."
    )
    assert audio_view(detail()).edited_note == ""


def test_el_pdf_marca_el_renglon_corregido_y_lo_dice_arriba(renderer: ReportRenderer) -> None:
    report = audio_report(_corrected())

    markup = renderer.pdf_markup(report)
    text = " ".join(_pdf_text(renderer.pdf(report)).split())

    body = _body(markup)
    assert body.count('<span class="corregido">corregido a mano</span>') == 1
    assert '<span class="corregido-por">Por Luis Gómez el 09/12/2026 14:30</span>' in body
    assert '<p class="nota-corregidos">1 renglón corregido a mano;' in body
    # La nota va en el encabezado del audio, antes de la transcripción.
    assert body.index("nota-corregidos") < body.index("Transcripción por hablante")
    assert "casa de seguridad" in text
    assert "corregido a mano" in text
    assert "Por Luis Gómez el 09/12/2026 14:30" in text
    # El texto de la máquina no sale en el reporte: se conserva en el sistema.
    assert "lo tenemos en la casa." not in text


def test_el_html_marca_el_renglon_corregido_con_su_tooltip(renderer: ReportRenderer) -> None:
    page = _body(renderer.html(audio_report(_corrected())))

    assert page.count('class="tr-corregido"') == 1
    assert (
        '<span class="tr-corregido" tabindex="0" title="Por Luis Gómez el 09/12/2026 14:30">'
        "corregido a mano"
    ) in page
    assert '<p class="tr-corregidos">1 renglón corregido a mano;' in page
    # La marca va junto al tiempo del segundo renglón, no en el primero.
    second = page.index('id="audio-1-l1"')
    assert page.index("tr-corregido", page.index('id="audio-1-l0"')) > second


def test_la_marca_del_html_no_baja_de_10_5_px() -> None:
    # La regla D6 de la pantalla: ningún rótulo se lee de 9 px. En 0.58rem
    # la marca medía 9.3 px.
    stylesheet = WEB_STYLESHEET.read_text(encoding="utf-8")
    rule = re.search(r"^\.tr-corregido \{(.*?)^\}", stylesheet, re.M | re.S)

    assert rule is not None
    assert "max(0.6rem, 10.5px)" in rule.group(1)


def test_sin_correcciones_no_hay_marca_ni_nota(renderer: ReportRenderer) -> None:
    pdf = _body(renderer.pdf_markup(audio_report()))
    page = _body(renderer.html(audio_report()))

    assert 'class="corregido"' not in pdf
    assert "nota-corregidos" not in pdf
    assert 'class="tr-corregido"' not in page
    assert "tr-corregidos" not in page


def test_las_palabras_de_la_correccion() -> None:
    assert edited_by_text("Ana", WHEN) == "Por Ana el 09/12/2026 14:30"
    assert edited_by_text("", WHEN) == "Por — el 09/12/2026 14:30"
    assert edited_note(1).startswith("1 renglón corregido a mano; ")
    assert edited_note(3) == (
        "3 renglones corregidos a mano; el texto original se conserva en el sistema."
    )


def _merged() -> AudioDetail:
    """El audio de siempre con una tercera letra «C» que se unió a mano con «A».

    La máquina partió a quien habla primero en «A» y «C»; Luis unió C con A
    (sus dos renglones quedan corregidos a mano, sin cambiar el texto).
    """
    found = detail()
    first, second = found.segments
    joined = (
        first,
        second,
        Segment("A", 8.0, 9.5, "Va.", edit=ManualEdit(4, "Luis Gómez", WHEN, "Va.", "C")),
        Segment("A", 10.0, 11.0, "Sale.", edit=ManualEdit(4, "Luis Gómez", WHEN, "Sale.", "C")),
    )
    return replace(found, segments=joined)


def test_la_nota_de_letras_unidas() -> None:
    view = audio_view(_merged())

    assert view.merged_note == "Letras unidas a mano: C → A."
    # Los renglones unidos salen como «corregido a mano» y con la letra de hoy.
    assert [(line.letter, line.edited) for line in view.lines] == [
        ("A", False),
        ("B", False),
        ("A", True),
        ("A", True),
    ]
    # Sin volver a nombrar ni dejar huecos raros: los hablantes de hoy.
    assert [speaker.letter for speaker in view.speakers] == ["A", "B"]
    assert audio_view(detail()).merged_note == ""
    assert audio_view(_corrected()).merged_note == ""


def test_la_nota_de_letras_unidas_en_las_palabras_del_reporte() -> None:
    assert merged_note((MergedSpeaker("C", ("A",), 2),)) == "Letras unidas a mano: C → A."
    assert merged_note((MergedSpeaker("C", ("A",), 2), MergedSpeaker("D", ("B",), 1))) == (
        "Letras unidas a mano: C → A; D → B."
    )
    # Una letra repartida entre dos (después se movió un renglón con el lápiz).
    assert merged_note((MergedSpeaker("C", ("A", "B"), 2),)) == ("Letras unidas a mano: C → A y B.")
    assert merged_note((MergedSpeaker("C", ("A", "B", "D"), 3),)) == (
        "Letras unidas a mano: C → A, B y D."
    )


def test_el_pdf_y_el_html_dicen_las_letras_unidas_arriba(renderer: ReportRenderer) -> None:
    report = audio_report(_merged())

    pdf = _body(renderer.pdf_markup(report))
    text = " ".join(_pdf_text(renderer.pdf(report)).split())
    page = _body(renderer.html(report))

    assert '<p class="nota-corregidos">Letras unidas a mano: C → A.</p>' in pdf
    assert pdf.index("Letras unidas") < pdf.index("Transcripción por hablante")
    assert "Letras unidas a mano: C → A." in text
    assert pdf.count('<span class="corregido">corregido a mano</span>') == 2
    assert '<p class="tr-corregidos">Letras unidas a mano: C → A.</p>' in page
    assert page.count('class="tr-corregido"') == 2
    # Sin una nota vacía cuando no hay letras unidas.
    assert "Letras unidas" not in _body(renderer.html(audio_report(_corrected())))


def _changed_after_analysis() -> AudioDetail:
    """El audio con la IA, con el primer renglón corregido después del análisis.

    El análisis (hallazgos y citas de la IA) es del texto de antes: sus letras
    ya no cuadran con el texto nuevo.
    """
    found = with_insight()
    first, second = found.segments
    later = WHEN + timedelta(minutes=5)
    edit = ManualEdit(4, "Luis Gómez", later, first.text, first.speaker)
    corrected = replace(
        first, text="Oye, ¿ya llegó el pollo o no? Mañana me pagas.", edit=edit, changed_at=later
    )
    return replace(found, segments=(corrected, second))


def test_la_vista_no_marca_lo_viejo_de_un_renglon_que_cambio_despues_del_analisis() -> None:
    view = audio_view(_changed_after_analysis())

    # Sin hallazgos ni citas de la IA en el renglón 0; el renglón 1 sigue igual.
    assert [line.marked for line in view.lines] == [False, True]
    assert all(piece.finding is None for piece in view.lines[0].pieces)
    assert [row.line for row in view.findings] == [1]
    assert view.level_note.endswith("1 hallazgo")
    assert (view.ai_topics, view.suggestions) == ((), ())
    assert [place.line for place in view.places] == [1]
    assert view.stale_note == (
        "1 renglón cambió después del último análisis; sus hallazgos y sus citas "
        "no se marcan hasta que el análisis se rehaga."
    )


def test_un_renglon_que_cambio_antes_del_analisis_se_marca_normal() -> None:
    found = _changed_after_analysis()
    assert found.analysis is not None
    redone = replace(
        found, analysis=replace(found.analysis, analyzed_at=WHEN + timedelta(minutes=6))
    )

    view = audio_view(redone)

    assert view.stale_note == ""
    assert [row.line for row in view.findings] == [0, 0, 1]


def test_los_reportes_dicen_que_el_analisis_es_de_antes(renderer: ReportRenderer) -> None:
    report = audio_report(_changed_after_analysis())

    pdf = _body(renderer.pdf_markup(report))
    page = _body(renderer.html(report))

    assert '<p class="nota-corregidos">1 renglón cambió después del último análisis;' in pdf
    assert '<p class="tr-corregidos">1 renglón cambió después del último análisis;' in page
    assert "Mañana pagas la cuota." not in page


def test_las_palabras_de_lo_que_cambio() -> None:
    assert stale_note(3).startswith("3 renglones cambiaron después del último análisis; ")


def _same_voice_corrected(*, after_analysis: bool) -> AudioDetail:
    """B es «posiblemente la misma voz que A» (con su cita) y su renglón se corrigió a mano.

    Con ``after_analysis``, la corrección es posterior al análisis: la cita de
    B es del texto de antes.
    """
    found = _same_voice()
    assert found.analysis is not None and found.analysis.insight is not None
    insight = found.analysis.insight
    caller, echo = insight.speakers
    echo = replace(echo, evidence=Evidence(1, 4.0, "lo tenemos en la casa"))
    analysis = replace(found.analysis, insight=replace(insight, speakers=(caller, echo)))
    first, second = found.segments
    when = WHEN + timedelta(minutes=5) if after_analysis else WHEN
    edit = ManualEdit(4, "Luis Gómez", when, second.text, second.speaker)
    corrected = replace(
        second,
        text="Sí, la tenemos en la casa de seguridad.",
        edit=edit,
        changed_at=when if after_analysis else None,
    )
    return replace(found, segments=(first, corrected), analysis=analysis)


def test_misma_voz_y_corregido_a_mano_conviven_en_pdf_y_html(renderer: ReportRenderer) -> None:
    report = audio_report(_same_voice_corrected(after_analysis=False))
    pdf = _body(renderer.pdf_markup(report))
    page = _body(renderer.html(report))

    assert '<span class="muted">posiblemente la misma voz que A</span>' in pdf
    assert pdf.count('<span class="corregido">corregido a mano</span>') == 1
    assert '<p class="nota-corregidos">1 renglón corregido a mano;' in pdf
    legend = page.split('<ul class="tr-voces" aria-label="Hablantes">', 1)[1].split("</ul>", 1)[0]
    assert legend.count('<span class="tr-voz-misma">posiblemente la misma voz que A</span>') == 1
    assert page.count('class="tr-corregido"') == 1
    assert '<p class="tr-corregidos">1 renglón corregido a mano;' in page


def test_un_renglon_que_cambio_quita_la_cita_del_hablante_pero_no_su_misma_voz(
    renderer: ReportRenderer,
) -> None:
    # same_as no es una cita: dice qué letra, no qué se dijo en ese renglón.
    found = _same_voice_corrected(after_analysis=True)
    view = audio_view(found)

    assert view.stale_note.startswith("1 renglón cambió después del último análisis;")
    assert [(s.letter, s.same_as) for s in view.speakers] == [
        ("A", ""),
        ("B", "posiblemente la misma voz que A"),
    ]
    report = audio_report(found)
    assert "posiblemente la misma voz que A" in _body(renderer.pdf_markup(report))
    assert "posiblemente la misma voz que A" in _body(renderer.html(report))


def _same_voice_as_gone() -> AudioDetail:
    """La IA dijo que A es la misma voz que B; después alguien pasó a A el único renglón de B."""
    found = with_insight()
    assert found.analysis is not None and found.analysis.insight is not None
    insight = found.analysis.insight
    (caller,) = insight.speakers
    callee = SpeakerProfile("B", SpeakerRole.CALLEE, "Contesta.", None, Confidence.HIGH, None)
    speakers = (replace(caller, same_as="B"), callee)
    analysis = replace(found.analysis, insight=replace(insight, speakers=speakers))
    first, second = found.segments
    later = WHEN + timedelta(minutes=5)
    edit = ManualEdit(4, "Luis Gómez", later, second.text, second.speaker)
    moved = replace(second, speaker="A", edit=edit, changed_at=later)
    return replace(found, segments=(first, moved), analysis=analysis)


def test_no_dice_misma_voz_que_una_letra_que_ya_no_habla(renderer: ReportRenderer) -> None:
    # Hasta que el análisis se rehaga (o si falla), lo de la IA es de antes de
    # la corrección: «la misma voz que B» señalaría una letra que ya no está.
    found = _same_voice_as_gone()

    view = audio_view(found)

    assert [(s.letter, s.same_as) for s in view.speakers] == [("A", "")]
    report = audio_report(found)
    assert "misma voz" not in _body(renderer.pdf_markup(report))
    assert "misma voz" not in _body(renderer.html(report))


def _freed_letter_reused() -> AudioDetail:
    """La IA dijo que B es la misma voz que C, y C «Participa» con apodo.

    Después alguien pasó a B el único renglón de C y le dio a otro renglón
    (de A) la letra libre, que otra vez es C: es otra persona, no la que
    describió la IA.
    """
    found = with_insight()
    assert found.analysis is not None and found.analysis.insight is not None
    insight = found.analysis.insight
    callee = SpeakerProfile(
        "B", SpeakerRole.CALLEE, "Contesta.", None, Confidence.HIGH, None, same_as="C"
    )
    guest = SpeakerProfile(
        "C",
        SpeakerRole.PARTICIPANT,
        "Solo dice que sí.",
        "el Güero",
        Confidence.HIGH,
        Evidence(2, 8.0, "Sí."),
    )
    speakers = (*insight.speakers, callee, guest)
    analysis = replace(found.analysis, insight=replace(insight, speakers=speakers))
    first, second = found.segments
    moved_at = WHEN + timedelta(minutes=5)
    reused_at = WHEN + timedelta(minutes=6)
    yes = Segment(
        "B",
        8.0,
        8.5,
        "Sí.",
        edit=ManualEdit(4, "Luis Gómez", moved_at, "Sí.", "C"),
        changed_at=moved_at,
    )
    handed = Segment(
        "C",
        9.0,
        10.5,
        "Pásale el teléfono.",
        edit=ManualEdit(4, "Luis Gómez", reused_at, "Pásale el teléfono.", "A"),
        changed_at=reused_at,
    )
    return replace(found, segments=(first, second, yes, handed), analysis=analysis)


def test_la_letra_libre_que_se_vuelve_a_usar_no_hereda_lo_de_la_ia(
    renderer: ReportRenderer,
) -> None:
    # Hasta que el análisis se rehaga (o si falla), el papel, el apodo y la
    # «misma voz» de C son de la persona que ahora es B.
    found = _freed_letter_reused()

    view = audio_view(found)

    assert [(s.letter, s.role, s.alias, s.same_as) for s in view.speakers] == [
        ("A", "Quien llama", "Chuy", ""),
        ("B", "Quien contesta", "", ""),
        ("C", "", "", ""),
    ]
    assert view.lines[3].speaker == "Hablante C"
    report = audio_report(found)
    for markup in (renderer.pdf_markup(report), renderer.html(report)):
        body = _body(markup)
        assert "el Güero" not in body
        assert "Participa" not in body
        assert "misma voz" not in body


def test_una_letra_con_su_texto_corregido_sigue_siendo_la_misma_persona() -> None:
    # Corregir solo el texto del único renglón de C no la vuelve otra persona.
    found = _freed_letter_reused()
    first, second, yes, handed = found.segments
    assert yes.edit is not None
    fixed = replace(
        yes, speaker="C", text="Sí, aquí estoy.", edit=replace(yes.edit, original_speaker="C")
    )

    view = audio_view(replace(found, segments=(first, second, fixed, replace(handed, speaker="A"))))

    assert [(s.letter, s.role, s.alias, s.same_as) for s in view.speakers] == [
        ("A", "Quien llama", "Chuy", ""),
        ("B", "Quien contesta", "", "posiblemente la misma voz que C"),
        ("C", "Participa", "el Güero", ""),
    ]


def test_el_nombre_que_puso_la_persona_gana_sobre_el_papel(renderer: ReportRenderer) -> None:
    detail = with_insight()
    named = replace(
        detail, audio=replace(detail.audio, speaker_names={"A": "Juan Pérez", "B": "El Chuy"})
    )
    view = audio_view(named)

    # El papel se queda en su lugar; el título lleva el nombre.
    assert [(s.title, s.role) for s in view.speakers] == [
        ("A · Juan Pérez", "Quien llama"),
        ("B · El Chuy", ""),
    ]
    assert view.findings[0].speaker == "A · Juan Pérez"
    for markup in (renderer.pdf_markup(audio_report(named)), renderer.html(audio_report(named))):
        assert "A · Juan Pérez" in markup
        assert "B · El Chuy" in markup


# --- renglones unidos a mano (F8, ADR-0009) ---


def _joined_detail() -> AudioDetail:
    """El audio de siempre con sus dos renglones unidos a mano en uno."""
    found = detail()
    first, second = found.segments
    return replace(found, segments=(join_segments(first, second, WHEN),))


def test_la_vista_marca_el_renglon_unido() -> None:
    view = audio_view(_joined_detail())

    assert [line.joined for line in view.lines] == [True]
    assert view.joined_note == (
        "1 renglón unido a mano; los renglones originales se conservan en el sistema."
    )
    assert joined_note(2).startswith("2 renglones unidos a mano; ")
    plain = audio_view(detail())
    assert (plain.joined_note, [line.joined for line in plain.lines]) == ("", [False, False])


def test_el_pdf_y_el_html_marcan_el_renglon_unido(renderer: ReportRenderer) -> None:
    report = audio_report(_joined_detail())

    pdf = _body(renderer.pdf_markup(report))
    page = _body(renderer.html(report))

    assert pdf.count('<span class="corregido unido">unido a mano</span>') == 1
    assert '<p class="nota-corregidos">1 renglón unido a mano;' in pdf
    assert page.count('<span class="tr-corregido tr-unido">unido a mano</span>') == 1
    assert '<p class="tr-corregidos">1 renglón unido a mano;' in page
    # Sin uniones, ni la marca ni la nota.
    plain = audio_report()
    assert "unido a mano" not in _body(renderer.pdf_markup(plain))
    assert "unido a mano" not in _body(renderer.html(plain))
