"""``ReportDocumentsPort``: el reporte de un caso en PDF y en HTML interactivo (ADR-0005).

Adaptado de ``render.py`` del reporte del monitor (``monitor-noticias@a745797``):
la misma plantilla Jinja con todo el texto escapado, las mismas fuentes
locales y el PDF con WeasyPrint sin acceso a internet. Lo que cambia:

- **PDF** (rediseñado el 02/12/2026 a partir del reporte de ejemplo de
  Benji): ``templates/case_report.html.j2`` con ``case-report.css`` (hoja
  carta blanca, barra azul marino con el número, todo en Orbitron). Cada
  número lleva su hoja (``sheet.py``: ubicación de la antena con QR, red,
  mapas y equipo) y sus «Consultas»; la carpeta, el trayecto de todos
  (``track_map.track_svg``), «¿Dónde se registraron más geos?»
  (``track_map.heat_svg`` con los sitios de ``geo_counts.py``), las
  «Coincidencias» (el radio del reporte, 500 m si no se elige otro, y
  30 min, ``app.domain.coincidences``) y las «Antenas compartidas»
  (``coincidences.py``).
- **HTML interactivo** (el monitor no tiene uno así): ``interactive.html.j2``
  con su CSS y su script, MapLibre adentro (``vendor/``) y los datos en
  JSON (``interactive.py``). Un solo archivo que se abre sin servidor.

Lo único que entra a la plantilla sin escapar son los SVG (mapas y QR, que
se arman aquí solo con cifras, etiquetas propias y la liga a Google Maps),
el CSS y los scripts del repositorio, y el JSON ya escapado.

WeasyPrint solo lee archivos locales (las fuentes) y ``data:`` (la foto del
equipo): nunca descarga nada de internet.

No hace: no decide qué va en el reporte (``GenerateReports``).
"""

import base64
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from weasyprint import CSS, HTML
from weasyprint.text.fonts import FontConfiguration
from weasyprint.urls import URLFetcher

from app.adapters.reports.basemap import Basemap
from app.adapters.reports.carrier_logos import logo_uri, oraculo_icon_uri
from app.adapters.reports.coincidences import (
    MAX_COINCIDENCE_ROWS,
    coincidence_rows,
    shared_sites,
)
from app.adapters.reports.embedded_tiles import embed_basemap
from app.adapters.reports.geo_counts import (
    HEAT_LEGEND_HIGH,
    HEAT_LEGEND_LOW,
    TOP_PLACES,
    geos_text,
    places,
)
from app.adapters.reports.interactive import (
    classic_script,
    classic_worker,
    embed_fonts,
    inline_safe,
    payload,
    payload_json,
)
from app.adapters.reports.labels import (
    SOURCE_LABEL,
    coords_text,
    distance_text,
    hours_text,
    meters_text,
    mexico_datetime,
    mexico_seconds,
    mexico_time,
    period_phrase,
    period_text,
    phone_text,
    source_name,
    speed_text,
    status_name,
)
from app.adapters.reports.sheet import number_sheets
from app.adapters.reports.track_map import heat_svg, track_svg
from app.adapters.reports.view import device_title, number_views, subtitle
from app.application.ports.reports import ReportData
from app.domain.cases import TrackSummary
from app.domain.coincidences import COINCIDENCE_MINUTES
from app.domain.devices import DeviceImage
from app.domain.lookup import LookupSource
from app.domain.reports import ReportKind
from app.domain.schedule import format_time

TEMPLATES_DIR = Path(__file__).parent / "templates"
FONTS_DIR = Path(__file__).parent / "fonts"
VENDOR_DIR = Path(__file__).parent / "vendor"
PDF_TEMPLATE = "case_report.html.j2"
HTML_TEMPLATE = "interactive.html.j2"
CASE_STYLESHEET = TEMPLATES_DIR / "case-report.css"
WEB_STYLESHEET = TEMPLATES_DIR / "interactive.css"
WEB_SCRIPT = TEMPLATES_DIR / "interactive.js"
MAPLIBRE_MODULE = VENDOR_DIR / "maplibre-gl.mjs"
MAPLIBRE_WORKER = VENDOR_DIR / "maplibre-gl-worker.mjs"
MAPLIBRE_STYLESHEET = VENDOR_DIR / "maplibre-gl.css"
# Con este nombre queda MapLibre en la página (el mismo de su versión UMD).
MAPLIBRE_GLOBAL = "maplibregl"
# WeasyPrint solo lee las fuentes (file:) y la foto del equipo (data:).
_ALLOWED_PROTOCOLS = frozenset({"file", "data"})
_SECONDS_PER_HOUR = 3600


def paragraphs(text: str) -> list[str]:
    """Separa un texto en párrafos por las líneas en blanco (del monitor).

    Args:
        text: Las notas de la carpeta.

    Returns:
        Los párrafos sin espacios sobrantes.
    """
    return [p.strip() for p in text.split("\n\n") if p.strip()]


def span_hours(summary: TrackSummary) -> float | None:
    """Horas entre la primera y la última consulta con coordenadas de un número."""
    if summary.started_at is None or summary.ended_at is None:
        return None
    return (summary.ended_at - summary.started_at).total_seconds() / _SECONDS_PER_HOUR


def data_uri(image: DeviceImage) -> str:
    """La foto del equipo como ``data:`` (WeasyPrint no pide nada afuera)."""
    return f"data:{image.media_type};base64,{base64.b64encode(image.content).decode('ascii')}"


def times_text(times: tuple[int, ...]) -> str:
    """Las horas de un seguimiento («09:00 · 11:00 · 13:00»)."""
    return " · ".join(format_time(minutes) for minutes in times)


def iso_date(value: str) -> str:
    """Una fecha ``AAAA-MM-DD`` como «07/12/2026»."""
    return date.fromisoformat(value).strftime("%d/%m/%Y")


def trusted_svg(svg: str) -> Markup:
    """Un SVG armado en este paquete, para que la plantilla lo pegue tal cual.

    Solo para los mapas de ``track_map.py`` y el QR de ``sheet.py``: llevan
    cifras, etiquetas propias («A3», «500 m») y la liga a Google Maps que
    arma ``sheet.maps_url``; ningún texto que haya escrito una persona.

    Args:
        svg: El ``<svg>`` completo.

    Returns:
        El mismo texto marcado como seguro para Jinja.
    """
    return Markup(svg)  # noqa: S704 — SVG propio, sin texto externo


def company_sources(data: ReportData) -> tuple[LookupSource, ...]:
    """Las compañías que respondieron, en orden fijo (Telcel, luego Altán), para sus logos."""
    used = {point.source for number in data.numbers for point in number.points}
    return tuple(source for source in SOURCE_LABEL if source in used)


def live_origin(url: str | None) -> str | None:
    """El origen (``https://host``) de la capa en vivo, para la CSP de la página.

    Args:
        url: ``REPORT_LIVE_TILES_URL``.

    Returns:
        ``esquema://host[:puerto]``, o ``None`` si no hay capa en vivo o la
        dirección no es https (la configuración ya lo exige).
    """
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


class ReportRenderer:
    """Convierte un ``ReportData`` en PDF o en HTML interactivo."""

    def __init__(self, basemap: Basemap | None = None, live_tiles_url: str | None = None) -> None:
        """Prepara las plantillas y los recursos una sola vez (se reutilizan).

        Args:
            basemap: El mapa base propio (``basemap.Basemap.open``) para las
                calles del PDF y del HTML; sin él, el plano gris en el PDF y
                el fondo oscuro en el HTML.
            live_tiles_url: El TileJSON de la capa en vivo del HTML
                (``REPORT_LIVE_TILES_URL``); sin él, la página no se conecta
                a nadie.
        """
        self._basemap = basemap
        self._live_url = live_tiles_url if live_origin(live_tiles_url) else None
        self._env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR),
            autoescape=select_autoescape(["html", "j2"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        filters = {
            "mx_datetime": mexico_datetime,
            "mx_seconds": mexico_seconds,
            "mx_time": mexico_time,
            "distance": distance_text,
            "speed": speed_text,
            "hours": hours_text,
            "geos": geos_text,
            "phone": phone_text,
            "source_name": source_name,
            "carrier_logo": logo_uri,
            "status_name": status_name,
            "paragraphs": paragraphs,
            "span_hours": span_hours,
            "data_uri": data_uri,
            "device_title": device_title,
            "times": times_text,
            "iso_date": iso_date,
            "svg": trusted_svg,
        }
        self._env.filters.update(filters)
        self._pdf_css = CASE_STYLESHEET.read_text(encoding="utf-8")
        self._web_css = embed_fonts(WEB_STYLESHEET.read_text(encoding="utf-8"))
        self._web_script = inline_safe(WEB_SCRIPT.read_text(encoding="utf-8"))
        self._maplibre = classic_script(
            MAPLIBRE_MODULE.read_text(encoding="utf-8"), MAPLIBRE_GLOBAL
        )
        self._maplibre_worker = classic_worker(MAPLIBRE_WORKER.read_text(encoding="utf-8"))
        self._maplibre_css = MAPLIBRE_STYLESHEET.read_text(encoding="utf-8")

    def pdf_markup(self, data: ReportData) -> str:
        """El HTML que WeasyPrint convierte en el PDF (las pruebas lo revisan).

        Dibuja las calles de los mapas desde el mapa base (si lo hay), así
        que tarda: se llama desde un hilo aparte, igual que ``pdf``.

        Args:
            data: Lo que lleva el reporte.

        Returns:
            El documento HTML con los mapas y los QR ya dibujados.
        """
        views = number_views(data)
        is_case = data.kind is ReportKind.CASE
        ranked = places(views)
        found = coincidence_rows(views, data.coincidence_m) if is_case else ()
        # El trayecto de todos y el calor van con la carpeta. En una consulta
        # la hoja del número ya trae su mapa, y el «calor» de un solo punto
        # no dice nada.
        map_svg = track_svg(views, self._basemap) if is_case else None
        heat = heat_svg(views, ranked, self._basemap) if is_case else None
        return self._env.get_template(PDF_TEMPLATE).render(
            data=data,
            views=views,
            sheets=number_sheets(views, data.devices, self._basemap),
            top_places=ranked[:TOP_PLACES],
            shared=shared_sites(views),
            coincidences=found[:MAX_COINCIDENCE_ROWS],
            coincidence_total=len(found),
            coincidence_m=meters_text(data.coincidence_m),
            coincidence_minutes=COINCIDENCE_MINUTES,
            followed=[view for view in views if view.number.follow],
            period=period_text(data.period),
            period_phrase=period_phrase(data.period),
            subtitle=subtitle(data),
            company_sources=company_sources(data),
            coords=coords_text,
            oraculo_icon=oraculo_icon_uri(),
            map_svg=trusted_svg(map_svg) if map_svg else None,
            heat_svg=trusted_svg(heat) if heat else None,
        )

    def pdf(self, data: ReportData) -> bytes:
        """El reporte en PDF (hoja carta).

        Tarda un par de segundos (WeasyPrint y las calles de los mapas): quien
        lo llame desde código asíncrono debe correrlo en un hilo aparte.

        Args:
            data: Lo que lleva el reporte.

        Returns:
            Los bytes del PDF.
        """
        html = self.pdf_markup(data)
        fonts = FontConfiguration()
        fetcher = URLFetcher(allowed_protocols=_ALLOWED_PROTOCOLS)
        stylesheet = CSS(
            string=self._pdf_css,
            base_url=f"{FONTS_DIR.as_uri()}/",
            font_config=fonts,
            url_fetcher=fetcher,
        )
        document = HTML(string=html, base_url=f"{FONTS_DIR.as_uri()}/", url_fetcher=fetcher)
        pdf: bytes = document.write_pdf(stylesheets=[stylesheet], font_config=fonts)
        return pdf

    def html(self, data: ReportData) -> str:
        """El reporte como un solo archivo HTML interactivo.

        Lee del disco el recorte del mapa base (``embedded_tiles.py``, menos
        de un segundo): quien lo llame desde código asíncrono debe correrlo
        en un hilo aparte.

        Args:
            data: Lo que lleva el reporte.

        Returns:
            La página completa, con MapLibre, las fuentes, las calles de la
            zona y los datos adentro: sin internet se ve completa. Con
            internet, y si ``live_tiles_url`` lo pide, rellena con la capa en
            vivo lo que el recorte no trae (su CSP solo deja conectarse ahí).
        """
        located = [
            (stop.point.lat, stop.point.lng)
            for view in number_views(data)
            for stop in view.stops
            if stop.point.lat is not None and stop.point.lng is not None
        ]
        embedded = embed_basemap(located, self._basemap) if self._basemap else None
        return self._env.get_template(HTML_TEMPLATE).render(
            data=data,
            subtitle=subtitle(data),
            # Los extremos de la leyenda del calor (geo_counts.py), los mismos
            # del PDF.
            heat_low=HEAT_LEGEND_LOW,
            heat_high=HEAT_LEGEND_HIGH,
            streets=bool(embedded and embedded.tiles),
            live_origin=live_origin(self._live_url),
            oraculo_icon=oraculo_icon_uri(),
            # Recursos del repositorio y el JSON ya escapado (payload_json).
            css=Markup(self._web_css),  # noqa: S704 — CSS propio del repositorio
            maplibre_css=Markup(self._maplibre_css),  # noqa: S704 — CSS de MapLibre (vendor/)
            maplibre=Markup(self._maplibre),  # noqa: S704 — MapLibre de vendor/, revisado por inline_safe
            maplibre_worker=Markup(self._maplibre_worker),  # noqa: S704 — worker de vendor/, revisado por inline_safe
            script=Markup(self._web_script),  # noqa: S704 — script propio del repositorio
            payload=Markup(payload_json(payload(data, embedded, self._live_url))),  # noqa: S704 — JSON con < > & escapados
        )
