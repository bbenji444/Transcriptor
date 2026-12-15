"""Mide el análisis con IA sobre los guiones sintéticos (F7, ADR-0007).

``make evaluar-ia`` lo corre. Por cada transcripción de la carpeta (por
omisión, las del motor de prueba; con ``comparar_motores --transcripciones``
se guardan las de OpenAI) pide el análisis a ``OpenAIAnalyst``, lo aterriza
con ``ground_insight`` contra el diccionario de inicio y mide, contra su
guion:

- si la **categoría** acierta (el 07 acepta robo de combustible o lavado);
- el **largo del título** (debe caber en 80 letras);
- lo **descartado** por el aterrizaje;
- los **ecos del reloj**: «horas» que eran el minuto del renglón (la marca
  con que la IA recibe cada renglón), que no cuentan como descartadas;
- cuántas **citas aterrizan** de cuántas propuso la IA (de hablantes, temas
  y claves sugeridas), antes de descartar;
- cuántas **claves del guion** salieron como tema de la IA o como hallazgo
  del diccionario;
- las **sugerencias que ya estaban en el diccionario** (deben ser 0: el
  aterrizaje las quita);
- **fichas y costo** según el ``usage`` de cada respuesta
  (``scripts/costo_openai.py``) y el tiempo.

Escribe ``docs/evaluacion-ia.md`` con la fecha, el modelo, el esfuerzo y la
tabla. Las citas no van al documento: solo los números y el título del tema,
que son de audios sintéticos.

Solo llama a OpenAI con ``--nube`` y ``OPENAI_API_KEY`` en el ``.env`` (sale de
la máquina y cuesta, CLAUDE.md §2.6). Sin eso no llama a nadie ni toca el
documento.

No hace: no guarda nada en la base ni imprime texto transcrito o citas.

Uso (en la carpeta backend)::

    uv run python -m scripts.evaluar_ia --nube
"""

import argparse
import asyncio
import importlib.util
import json
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2

from app.adapters.analysis import build_analyst
from app.adapters.transcription import DEFAULT_FIXTURE_DIR
from app.application.ports.call_analyst import CallAnalyst
from app.application.ports.summarizer import SummaryInput
from app.core.config import Settings, get_settings
from app.domain.analysis import Finding, find_keywords
from app.domain.dictionary import Keyword, KeywordKind, normalized_term
from app.domain.errors import DomainError
from app.domain.insight import (
    MAX_SUBJECT_TITLE_CHARS,
    AiInsight,
    ProposedEvidence,
    ProposedInsight,
    ground_insight,
    locate_evidence,
)
from app.domain.transcription import Segment, normalize_words, phrase_found
from scripts.armar_audios import GUIONES_DIR
from scripts.comparar_motores import Guion, load_guiones
from scripts.costo_openai import Spend, UsageMeter

BACKEND_DIR = Path(__file__).resolve().parents[1]
OUTPUT = BACKEND_DIR.parent / "docs" / "evaluacion-ia.md"
# La siembra del diccionario de inicio vive en su migración (F4, Benji 09/12/2026).
SEED_MIGRATION = BACKEND_DIR / "alembic" / "versions" / "20261209_0003_diccionario_y_analisis.py"
# La categoría correcta de cada guion (diseño de la F7, G.1.2).
EXPECTED_CATEGORIES: dict[str, frozenset[str]] = {
    "01-bodega": frozenset({"drug_trafficking"}),
    "02-cuota": frozenset({"extortion_kidnapping"}),
    "03-paquete": frozenset({"extortion_kidnapping"}),
    "04-fierros": frozenset({"homicide_weapons"}),
    "05-facturas": frozenset({"laundering_fraud"}),
    "06-tienda": frozenset({"none"}),
    "07-ducto": frozenset({"fuel_theft", "laundering_fraud"}),
}
PERCENT = 100
MEXICO = ZoneInfo("America/Mexico_City")
_SEED_DATE = datetime(2026, 12, 9, tzinfo=UTC)
_SYSTEM = "Sistema"


@dataclass(frozen=True, slots=True)
class Transcribed:
    """Una transcripción que se analiza, con su guion."""

    name: str
    guion: Guion
    segments: tuple[Segment, ...]
    language: str


@dataclass(frozen=True, slots=True)
class Dictionary:
    """El diccionario con que se analiza: sus claves y el nombre de cada tema."""

    keywords: tuple[Keyword, ...]
    topic_names: Mapping[int, str]


@dataclass(slots=True)
class Row:
    """Lo que salió del análisis de una transcripción."""

    item: Transcribed
    seconds: float
    spend: Spend = field(default_factory=Spend)
    error: str | None = None
    category: str = ""
    title: str = ""
    title_chars: int = 0
    ai_level: str = ""
    topics: int = 0
    quotes: int = 0
    quotes_landed: int = 0
    discarded: int = 0
    clock_echoes: int = 0
    keywords_found: int = 0
    known_suggestions: int = 0

    @property
    def category_ok(self) -> bool | None:
        """Si la categoría acierta (``None`` si el guion no tiene una esperada)."""
        expected = EXPECTED_CATEGORIES.get(self.item.guion.id)
        return None if expected is None else self.category in expected

    @property
    def title_ok(self) -> bool:
        """Si el título no está vacío y cabe en una línea."""
        return 0 < self.title_chars <= MAX_SUBJECT_TITLE_CHARS


def load_starter_dictionary(path: Path = SEED_MIGRATION) -> Dictionary:
    """El diccionario de inicio, leído de la siembra de su migración.

    Args:
        path: La migración que lo siembra.

    Returns:
        Las claves del equipo (con ids inventados) y el nombre de cada tema.

    Raises:
        ImportError: Si no se pudo leer la migración.
    """
    spec = importlib.util.spec_from_file_location("seed_0003", path)
    if spec is None or spec.loader is None:
        msg = f"No se pudo leer {path.name}."
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    keywords: list[Keyword] = []
    names: dict[int, str] = {}
    for topic_id, (name, _, entries) in enumerate(module._SEED, start=1):
        names[topic_id] = name
        for term, meaning, kind in entries:
            keywords.append(
                Keyword(
                    id=len(keywords) + 1,
                    topic_id=topic_id,
                    owner_id=None,
                    term=term,
                    normalized=normalized_term(term),
                    meaning=meaning,
                    kind=KeywordKind(kind),
                    created_by_name=_SYSTEM,
                    created_at=_SEED_DATE,
                )
            )
    return Dictionary(tuple(keywords), names)


def load_transcripts(directory: Path, guiones: Mapping[str, Guion]) -> list[Transcribed]:
    """Las transcripciones con guion, sin repetir las idénticas.

    Lee el formato del motor ``fixture`` (``script`` y ``segments``) y, si lo
    trae, ``variant`` (lo agrega ``comparar_motores --transcripciones``).

    Args:
        directory: La carpeta de los ``.json``.
        guiones: Los guiones por id.

    Returns:
        Las transcripciones, por guion y variante.
    """
    items: dict[tuple[str, str, str], Transcribed] = {}
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        guion = guiones.get(str(data.get("script", "")))
        if guion is None:
            continue
        segments = tuple(
            Segment(str(s["speaker"]), float(s["start"]), float(s["end"]), str(s["text"]))
            for s in data.get("segments", [])
        )
        variant = str(data.get("variant") or "")
        name = f"{guion.id} ({variant})" if variant else guion.id
        text = " ".join(s.text for s in segments)
        items.setdefault(
            (guion.id, variant, text),
            Transcribed(name, guion, segments, str(data.get("language") or "es")),
        )
    return sorted(items.values(), key=lambda item: (item.guion.id, item.name))


def _quotes(proposal: ProposedInsight) -> list[ProposedEvidence]:
    return [
        *(s.evidence for s in proposal.speakers),
        *(t.evidence for t in proposal.topics),
        *(t.evidence for t in proposal.code_suggestions),
    ]


def _found_matched(keyword: str, finding: Finding, segments: Sequence[Segment]) -> bool:
    said = segments[finding.segment].text[finding.start : finding.end]
    return phrase_found(keyword, said) or phrase_found(said, keyword)


def keywords_covered(
    guion: Guion, insight: AiInsight, findings: Sequence[Finding], segments: Sequence[Segment]
) -> int:
    """Cuántas claves del guion salieron como tema de la IA o como hallazgo.

    Una clave cuenta si su texto y el del tema (o lo que encontró el
    diccionario) se contienen uno al otro («los fierros» y «fierros»).

    Args:
        guion: El guion, con sus claves.
        insight: El análisis ya aterrizado.
        findings: Los hallazgos del diccionario.
        segments: La transcripción.

    Returns:
        El número de claves cubiertas.
    """
    count = 0
    for keyword in guion.keywords:
        by_ai = any(
            phrase_found(keyword, t.term) or phrase_found(t.term, keyword) for t in insight.topics
        )
        by_dictionary = any(_found_matched(keyword, f, segments) for f in findings)
        count += by_ai or by_dictionary
    return count


async def analyze(
    item: Transcribed, analyst: CallAnalyst, dictionary: Dictionary, meter: UsageMeter
) -> Row:
    """Analiza una transcripción y mide lo que salió.

    Args:
        item: La transcripción y su guion.
        analyst: El analista con IA.
        dictionary: El diccionario de inicio.
        meter: Lo que suma el ``usage`` de cada respuesta.

    Returns:
        El renglón de la tabla (con ``error`` si la IA falló).
    """
    findings = find_keywords(item.segments, dictionary.keywords)
    names = {f.topic_id: dictionary.topic_names[f.topic_id] for f in findings}
    source = SummaryInput(item.segments, findings, names, item.language)
    meter.take()
    started = time.perf_counter()
    try:
        reading = await analyst.read(source)
    except DomainError as error:
        return Row(item, time.perf_counter() - started, meter.take(), error=error.message)
    row = Row(item, time.perf_counter() - started, meter.take())
    known_terms = [k.term for k in dictionary.keywords]
    insight = ground_insight(reading.proposal, item.segments, known_terms)
    quotes = _quotes(reading.proposal)
    known = {" ".join(normalize_words(term)) for term in known_terms}
    row.category = str(insight.category)
    row.title = insight.subject.title
    row.title_chars = len(" ".join(reading.proposal.subject_title.split()))
    row.ai_level = str(insight.ai_level)
    row.topics = len(insight.topics)
    row.quotes = len(quotes)
    row.quotes_landed = sum(locate_evidence(q, item.segments) is not None for q in quotes)
    row.discarded = insight.discarded
    row.clock_echoes = insight.clock_echoes
    row.keywords_found = keywords_covered(item.guion, insight, findings, item.segments)
    row.known_suggestions = sum(
        " ".join(normalize_words(s.term)) in known for s in insight.code_suggestions
    )
    return row


def _key_problem(settings: Settings, *, cloud: bool) -> str | None:
    key = settings.openai_api_key
    if key is None or not key.get_secret_value():
        return "Pendiente: falta OPENAI_API_KEY en .env."
    if not cloud:
        return "Pendiente: se llama solo con --nube (sale de la máquina y cuesta)."
    return None


async def evaluate(
    items: Sequence[Transcribed],
    settings: Settings,
    dictionary: Dictionary,
    *,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> list[Row]:
    """Analiza cada transcripción, una a la vez.

    Args:
        items: Las transcripciones.
        settings: Configuración (llave, modelo y esfuerzo del análisis).
        dictionary: El diccionario de inicio.
        transport: Otro transporte HTTP (las pruebas lo reemplazan).

    Returns:
        Un renglón por transcripción.
    """
    meter = UsageMeter()
    config = settings.model_copy(update={"summarizer": "openai"})
    rows: list[Row] = []
    async with httpx2.AsyncClient(
        transport=transport, event_hooks={"response": [meter.on_response]}
    ) as client:
        analyst = build_analyst(config, client)
        if analyst is None:  # pragma: no cover - con summarizer=openai siempre hay
            return rows
        for item in items:
            row = await analyze(item, analyst, dictionary, meter)
            rows.append(row)
            _say(f"{item.name}: {'falló' if row.error else 'listo'}")
    return rows


def _pct(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole * PERCENT:.0f} %)" if whole else "—"


def _yes(value: bool | None) -> str:
    return "—" if value is None else ("sí" if value else "no")


def _cell(text: str) -> str:
    return text.replace("|", "/")


def _row(row: Row) -> str:
    name = row.item.name
    if row.error:
        return f"| {name} | falló: {_cell(row.error)} ||||||||||| {row.seconds:.1f} s |"
    expected = "/".join(sorted(EXPECTED_CATEGORIES.get(row.item.guion.id, ())))
    usd = f"{row.spend.usd:.5f}" if row.spend.usd is not None else "—"
    return (
        f"| {name} | {row.category} ({_yes(row.category_ok)}; esperada {expected or '—'}) "
        f"| {_cell(row.title)} | {row.title_chars} | {row.ai_level} | {row.topics} "
        f"| {_pct(row.quotes_landed, row.quotes)} | {row.discarded} | {row.clock_echoes} "
        f"| {_pct(row.keywords_found, len(row.item.guion.keywords))} | {row.known_suggestions} "
        f"| {row.spend.input_tokens}/{row.spend.output_tokens} ({row.spend.reasoning_tokens}) "
        f"· {usd} USD | {row.seconds:.1f} s |"
    )


def _totals(rows: Sequence[Row]) -> list[str]:
    done = [r for r in rows if r.error is None]
    if not done:
        return ["Ningún análisis terminó."]
    graded = [r for r in done if r.category_ok is not None]
    costs = [r.spend.usd for r in done if r.spend.usd is not None]
    keywords = sum(len(r.item.guion.keywords) for r in done)
    return [
        f"- **Categoría correcta:** {_pct(sum(bool(r.category_ok) for r in graded), len(graded))}.",
        f"- **Título no vacío de ≤ {MAX_SUBJECT_TITLE_CHARS} letras:** "
        f"{_pct(sum(r.title_ok for r in done), len(done))}.",
        f"- **Citas aterrizadas antes de descartar:** "
        f"{_pct(sum(r.quotes_landed for r in done), sum(r.quotes for r in done))}.",
        f"- **Claves del guion como tema o hallazgo:** "
        f"{_pct(sum(r.keywords_found for r in done), keywords)}.",
        f"- **Sugerencias que ya estaban en el diccionario:** "
        f"{sum(r.known_suggestions for r in done)}.",
        "- **Costo promedio:** "
        + (f"{sum(costs) / len(costs):.5f} USD por llamada." if costs else "sin precio."),
        f"- **Fallaron:** {len(rows) - len(done)} de {len(rows)}.",
    ]


def render(rows: Sequence[Row], meta: Mapping[str, str]) -> str:
    """El documento con la tabla.

    Args:
        rows: Los renglones.
        meta: Datos de la corrida (fecha, modelo, esfuerzo, transcripciones).

    Returns:
        El documento completo en Markdown.
    """
    return "\n".join(
        [
            "# Evaluación del análisis con IA",
            "",
            "Generado por `make evaluar-ia` (`backend/scripts/evaluar_ia.py`). "
            "No se edita a mano: se vuelve a generar. La decisión va en el ADR-0007.",
            "",
            *(f"- **{key}:** {value}" for key, value in meta.items()),
            "",
            "## Resumen",
            "",
            *_totals(rows),
            "",
            "## Por audio",
            "",
            "| Audio | Categoría | Título | Letras | Valoración IA | Temas | Citas aterrizadas "
            "| Descartado | Ecos del reloj | Claves del guion | Sugerencias ya en el diccionario "
            "| Fichas entrada/salida (razonamiento) · costo | Tiempo |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
            *(_row(row) for row in rows),
            "",
            "- **Citas aterrizadas**: las de hablantes, temas y claves sugeridas que están "
            "en su renglón o en uno vecino, antes de quitar repetidos o pasar topes.",
            "- **Ecos del reloj**: «horas» que eran el minuto del renglón (la marca de la "
            "grabación); se quitan sin contarlas como descartadas.",
            "- **Claves del guion**: las que salieron como tema de la IA o como hallazgo "
            "del diccionario de inicio.",
            "- Las citas no van aquí: solo números y el título del tema (audios sintéticos).",
        ]
    )


def _say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def main(
    argv: Sequence[str] | None = None, *, transport: httpx2.AsyncBaseTransport | None = None
) -> int:
    """Corre la evaluación y escribe el documento.

    Args:
        argv: Argumentos de la línea de comandos (``None``, los del proceso).
        transport: Otro transporte HTTP (las pruebas lo reemplazan).

    Returns:
        0 si se escribió el documento; 1 si no hay transcripciones o no se
        puede llamar a OpenAI.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--transcripciones", type=Path, default=DEFAULT_FIXTURE_DIR)
    parser.add_argument("--guiones", type=Path, default=GUIONES_DIR)
    parser.add_argument("--salida", type=Path, default=OUTPUT)
    parser.add_argument("--nube", action="store_true", help="Permite llamar a OpenAI.")
    args = parser.parse_args(argv)
    items = load_transcripts(args.transcripciones, load_guiones(args.guiones))
    if not items:
        _say("No hay transcripciones con guion en esa carpeta.")
        return 1
    settings = get_settings()
    if problem := _key_problem(settings, cloud=args.nube):
        _say(problem)
        return 1
    rows = asyncio.run(evaluate(items, settings, load_starter_dictionary(), transport=transport))
    meta = {
        "Fecha": datetime.now(UTC).astimezone(MEXICO).strftime("%d/%m/%Y %H:%M"),
        "Modelo": settings.openai_analysis_model,
        "Esfuerzo": settings.openai_analysis_effort,
        "Transcripciones": f"{len(items)} de `{args.transcripciones.name}` (guiones sintéticos)",
        "Diccionario": "el de inicio (migración 0003)",
    }
    args.salida.write_text(render(rows, meta).rstrip("\n") + "\n", encoding="utf-8")
    _say(f"Tabla en {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
