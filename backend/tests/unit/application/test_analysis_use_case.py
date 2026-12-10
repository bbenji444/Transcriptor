"""Analizar una transcripción (F4): palabras del equipo y del dueño, nivel y resumen.

- se usan las claves del equipo y las personales del dueño del audio, no
  las de otras personas;
- el resumen con IA, si falla, se cambia por el resumen sin IA y se anota;
- un tema borrado entre que se buscan las palabras y se guarda se muestra
  como «Tema borrado».
"""

import pytest

from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.application.ports.summarizer import SummaryInput
from app.application.use_cases.analysis import FALLBACK_SUFFIX, AnalyzeTranscript
from app.domain.analysis import InterestLabel, SummarizerUnavailableError
from app.domain.transcription import Segment
from tests.unit.fake_dictionary import FakeDictionary

pytestmark = pytest.mark.anyio

ANA, PEPE = 2, 3
SEGMENTS = (
    Segment("A", 0, 4, "¿Ya llegó el pollo?"),
    Segment("B", 4.5, 9, "Sí, diez kilos y la blanca. Traigo el fierro."),
    Segment("A", 9.5, 12, "Va."),
)


class _Fixed:
    def __init__(self, text: str = "Resumen de la IA.") -> None:
        self.text = text
        self.seen: list[SummaryInput] = []

    @property
    def name(self) -> str:
        return "claude/prueba"

    async def summarize(self, source: SummaryInput) -> str:
        self.seen.append(source)
        return self.text


class _Broken:
    @property
    def name(self) -> str:
        return "claude/prueba"

    async def summarize(self, source: SummaryInput) -> str:
        del source
        msg = "No respondió."
        raise SummarizerUnavailableError(msg)


def _dictionary() -> FakeDictionary:
    store = FakeDictionary({2: "Ana", 3: "Pepe"}, superusers=[])
    narco = store.seed_topic("Narcotráfico", "violet")
    armas = store.seed_topic("Homicidio y armas", "red")
    store.seed_keyword(narco, "el pollo", "Cocaína")
    store.seed_keyword(narco, "kilos")
    store.seed_keyword(narco, "la blanca", "Cocaína", owner_id=ANA)
    store.seed_keyword(armas, "fierro", "Arma", owner_id=PEPE)
    return store


async def test_usa_las_claves_del_equipo_y_las_del_duenio() -> None:
    summarizer = _Fixed()
    analyze = AnalyzeTranscript(_dictionary(), summarizer, ExtractiveSummarizer())

    result = await analyze.analyze(1, ANA, SEGMENTS)

    # «el fierro» es de Pepe: no cuenta en el audio de Ana.
    assert [(f.term, f.segment, f.topic_name, f.color) for f in result.findings] == [
        ("el pollo", 0, "Narcotráfico", "violet"),
        ("kilos", 1, "Narcotráfico", "violet"),
        ("la blanca", 1, "Narcotráfico", "violet"),
    ]
    assert [(t.name, t.hits, t.distinct, t.score) for t in result.topics] == [
        ("Narcotráfico", 3, 3, 78)
    ]
    assert (result.level, result.label) == (78, InterestLabel.HIGH)
    assert (result.summary, result.summary_engine) == ("Resumen de la IA.", "claude/prueba")
    assert summarizer.seen[0].topic_names == {1: "Narcotráfico"}


async def test_si_la_ia_falla_se_usa_el_resumen_sin_ia() -> None:
    analyze = AnalyzeTranscript(_dictionary(), _Broken(), ExtractiveSummarizer())

    result = await analyze.analyze(1, PEPE, SEGMENTS)

    assert result.summary_engine == "extractivo" + FALLBACK_SUFFIX
    assert result.summary.startswith("Conversación de 2 hablantes (00:12).")
    assert "Homicidio y armas («fierro»)" in result.summary
    assert result.level > 0


async def test_sin_hallazgos() -> None:
    analyze = AnalyzeTranscript(_dictionary(), ExtractiveSummarizer(), ExtractiveSummarizer())

    result = await analyze.analyze(1, ANA, (Segment("A", 0, 3, "Trae tortillas."),))

    assert (result.level, result.label, result.topics, result.findings) == (
        0,
        InterestLabel.NONE,
        (),
        (),
    )
    assert result.summary == (
        "Conversación de 1 hablante (00:03). No se encontraron palabras del diccionario."
    )
    assert result.summary_engine == "extractivo"


async def test_un_tema_borrado_a_medio_analisis() -> None:
    store = _dictionary()

    async def no_styles(topic_ids: list[int]) -> dict[int, tuple[str, str]]:
        del topic_ids
        return {}

    store.topic_styles = no_styles  # type: ignore[method-assign]  # simula el tema recién borrado
    result = await AnalyzeTranscript(store, _Fixed(), ExtractiveSummarizer()).analyze(
        1, ANA, SEGMENTS
    )

    assert {(f.topic_name, f.color) for f in result.findings} == {("Tema borrado", "cyan")}
