"""``ReportDocumentsPort``: el reporte de un audio o de una carpeta en PDF o HTML (F5).

Reescrito para el transcriptor con la forma del ``render.py`` del
localizador (``localizador@1da3622``, que lo trajo del monitor): la misma
plantilla Jinja con todo el texto escapado, las mismas letras locales y el
PDF con WeasyPrint sin acceso a internet. Lo que cambia es el contenido:

- **PDF** (``audio_report.html.j2`` con ``audio-report.css``): hoja carta
  blanca con la banda azul marino del localizador; por audio, sus datos, el
  medidor del nivel de interés, los temas, el resumen, los hallazgos y la
  transcripción por hablante con las palabras resaltadas en el color de su
  tema. El de una carpeta abre con su resumen (temas y lista de audios).
- **HTML** (``web_report.html.j2`` con ``web-report.css`` y
  ``web-report.js``): lo mismo, oscuro como la pantalla (HUD de Oráculo),
  en un solo archivo que se abre sin servidor y sin internet: las letras
  van en ``data:`` y su política de contenido no deja conectarse a nadie.
  El script solo filtra por tema, busca en el texto y salta al renglón de
  un hallazgo, de un tema para la fiscalía o de un lugar u hora mencionados.

Desde la F7, si la IA analizó la llamada, los dos llevan además el tema de
la conversación, los temas para la fiscalía y las posibles claves; y
siempre, los hablantes (con su papel si la IA lo dijo, su color y cuánto
hablan) y las palabras dudosas subrayadas con puntos. Ninguno dice cómo ni
con qué se hizo (regla de Benji, 11-12/12/2026): sin marca «IA», sin
motor ni modelo, y el HTML va sin los comentarios de su hoja y su script.

Lo único que entra a las plantillas sin escapar son los medidores (SVG con
cifras y colores de ``view.PALETTE``), el CSS y el script del repositorio.

No hace: no decide qué va en el reporte (``GenerateReports``).
"""

import base64
import hashlib
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from weasyprint import CSS, HTML
from weasyprint.text.fonts import FontConfiguration
from weasyprint.urls import URLFetcher

from app.adapters.reports.labels import (
    INTEREST_NAMES,
    clock_text,
    count_text,
    mexico_datetime,
)
from app.adapters.reports.view import (
    PALETTE,
    AudioView,
    audio_view,
    case_topics,
    topic_color,
)
from app.application.ports.reports import ReportData
from app.domain.analysis import InterestLabel
from app.domain.cases import CaseStatus
from app.domain.reports import ReportKind

TEMPLATES_DIR = Path(__file__).parent / "templates"
FONTS_DIR = Path(__file__).parent / "fonts"
LOGOS_DIR = Path(__file__).parent / "logos"
PDF_TEMPLATE = "audio_report.html.j2"
HTML_TEMPLATE = "web_report.html.j2"
PDF_STYLESHEET = TEMPLATES_DIR / "audio-report.css"
WEB_STYLESHEET = TEMPLATES_DIR / "web-report.css"
WEB_SCRIPT = TEMPLATES_DIR / "web-report.js"
ORACULO_ICON = LOGOS_DIR / "oraculo-icon.svg"
# WeasyPrint solo lee las letras (file:) y el logo (data:).
_ALLOWED_PROTOCOLS = frozenset({"file", "data"})
# Las letras del HTML: url("orbitron-400.woff2") pasa a data: con el archivo.
_FONT_URL = re.compile(r'url\("([a-z0-9-]+\.woff2)"\)')
# Lo que no puede aparecer dentro de un <script> o <style> en línea.
_CLOSING_TAG = re.compile(r"</(script|style)", re.IGNORECASE)
# Los comentarios de la hoja y del script del HTML: de bloque, y los
# renglones que son todo comentario («// …»).
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT = re.compile(r"^[ \t]*//[^\n]*\n?", re.MULTILINE)

_CASE_STATUS = {CaseStatus.OPEN: "Abierta", CaseStatus.CLOSED: "Cerrada"}


def paragraphs(text: str) -> list[str]:
    """Separa las notas de la carpeta en párrafos por las líneas en blanco."""
    return [p.strip() for p in text.split("\n\n") if p.strip()]


def trusted_svg(svg: str) -> Markup:
    """Un medidor de ``view.gauge_svg``, para que la plantilla lo pegue tal cual.

    Solo lleva cifras y colores de ``view.PALETTE``: ningún texto que haya
    escrito una persona.

    Args:
        svg: El ``<svg>`` completo.

    Returns:
        El mismo texto marcado como seguro para Jinja.
    """
    return Markup(svg)  # noqa: S704 — SVG propio, solo cifras y colores fijos


def svg_uri(path: Path) -> str:
    """Un SVG del repositorio como ``data:`` (el logo de Oráculo)."""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def embed_fonts(css: str) -> str:
    """Cambia las letras de ``fonts/`` por ``data:`` para que el HTML no pida nada.

    Args:
        css: La hoja con ``url("archivo.woff2")``.

    Returns:
        La misma hoja con cada letra adentro.
    """

    def inline(match: re.Match[str]) -> str:
        content = (FONTS_DIR / match.group(1)).read_bytes()
        return f'url("data:font/woff2;base64,{base64.b64encode(content).decode("ascii")}")'

    return _FONT_URL.sub(inline, css)


def strip_comments(source: str) -> str:
    """Quita los comentarios de la hoja o del script antes de pegarlos en el HTML.

    Son para quien programa y pueden decir cómo se hizo algo; el archivo
    que se entrega no los lleva (regla de Benji, 11-12/12/2026). La hoja y
    el script del repositorio no traen «/*» ni «//» dentro de un texto: por
    eso basta quitar los bloques y los renglones que son todo comentario
    (un «//» a media línea se queda).

    Args:
        source: El CSS o el JavaScript del repositorio.

    Returns:
        El mismo código sin sus comentarios.
    """
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", source))


def inline_safe(source: str) -> str:
    """Revisa que un script o una hoja se pueda pegar dentro de su etiqueta.

    Args:
        source: El texto del repositorio.

    Returns:
        El mismo texto.

    Raises:
        ValueError: Si trae ``</script`` o ``</style`` (cerraría la etiqueta).
    """
    if _CLOSING_TAG.search(source):
        msg = "El script o la hoja del reporte no puede cerrar su propia etiqueta."
        raise ValueError(msg)
    return source


def csp_hash(source: str) -> str:
    """La huella del script para la política de contenido («sha256-…»)."""
    digest = hashlib.sha256(source.encode("utf-8")).digest()
    return f"sha256-{base64.b64encode(digest).decode('ascii')}"


def _totals(views: list[AudioView]) -> dict[str, str | int]:
    seconds = sum(view.detail.audio.duration_seconds for view in views)
    return {
        "duration": clock_text(seconds),
        "high": sum(1 for view in views if view.label is InterestLabel.HIGH),
        "findings": sum(len(view.findings) for view in views),
    }


class ReportRenderer:
    """Convierte un ``ReportData`` en PDF o en HTML."""

    def __init__(self) -> None:
        """Prepara las plantillas, las hojas y el script una sola vez."""
        self._env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR),
            autoescape=select_autoescape(["html", "j2"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self._env.filters.update(
            {
                "mx_datetime": mexico_datetime,
                "clock": clock_text,
                "count": count_text,
                "topic_color": topic_color,
                "svg": trusted_svg,
            }
        )
        self._pdf_css = PDF_STYLESHEET.read_text(encoding="utf-8")
        self._web_css = inline_safe(
            embed_fonts(strip_comments(WEB_STYLESHEET.read_text(encoding="utf-8")))
        )
        self._web_script = inline_safe(strip_comments(WEB_SCRIPT.read_text(encoding="utf-8")))
        self._icon = svg_uri(ORACULO_ICON)

    def _context(self, data: ReportData) -> dict[str, object]:
        views = [audio_view(detail) for detail in data.audios]
        case = data.case
        return {
            "data": data,
            "is_case": data.kind is ReportKind.CASE,
            "views": views,
            "case_topics": case_topics(views),
            "case_status": _CASE_STATUS.get(case.status, "") if case else "",
            "notes": paragraphs(case.notes) if case and data.kind is ReportKind.CASE else [],
            "totals": _totals(views),
            "truncated": data.total_audios > len(views),
            "generated": mexico_datetime(data.generated_at),
            "oraculo_icon": self._icon,
            "palette": PALETTE,
            "interest_names": INTEREST_NAMES,
        }

    def pdf_markup(self, data: ReportData) -> str:
        """El HTML que WeasyPrint convierte en el PDF (las pruebas lo revisan).

        Args:
            data: Lo que lleva el reporte.

        Returns:
            El documento HTML.
        """
        return self._env.get_template(PDF_TEMPLATE).render(**self._context(data))

    def pdf(self, data: ReportData) -> bytes:
        """El reporte en PDF (hoja carta).

        Tarda (WeasyPrint): quien lo llame desde código asíncrono debe
        correrlo en un hilo aparte.

        Args:
            data: Lo que lleva el reporte.

        Returns:
            Los bytes del PDF.
        """
        fonts = FontConfiguration()
        fetcher = URLFetcher(allowed_protocols=_ALLOWED_PROTOCOLS)
        base_url = f"{FONTS_DIR.as_uri()}/"
        stylesheet = CSS(
            string=self._pdf_css, base_url=base_url, font_config=fonts, url_fetcher=fetcher
        )
        document = HTML(string=self.pdf_markup(data), base_url=base_url, url_fetcher=fetcher)
        pdf: bytes = document.write_pdf(stylesheets=[stylesheet], font_config=fonts)
        return pdf

    def html(self, data: ReportData) -> str:
        """El reporte como un solo archivo HTML, oscuro como la pantalla.

        Args:
            data: Lo que lleva el reporte.

        Returns:
            La página completa, con las letras, el estilo y el script
            adentro; su política de contenido no deja pedir nada afuera.
        """
        return self._env.get_template(HTML_TEMPLATE).render(
            **self._context(data),
            # Recursos del repositorio, revisados por inline_safe.
            css=Markup(self._web_css),  # noqa: S704 — CSS propio del repositorio
            script=Markup(self._web_script),  # noqa: S704 — script propio del repositorio
            script_hash=csp_hash(self._web_script),
        )
