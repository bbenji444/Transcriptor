"""Analizar una transcripción (F4): palabras del equipo y del dueño, nivel y resumen.

- se usan las claves del equipo y las personales del dueño del audio, no
  las de otras personas;
- el resumen con IA, si falla, se cambia por el resumen sin IA y se anota;
- un tema borrado entre que se buscan las palabras y se guarda se muestra
  como «Tema borrado»;
- con el analista de IA (F7) su propuesta se aterriza contra el texto; si
  falla o responde vacío se usa el resumen sin IA, y el log solo lleva conteos.
"""

import logging

import pytest

from app.adapters.analysis.extractive import ExtractiveSummarizer
from app.application.ports.call_analyst import CallReading
from app.application.ports.summarizer import SummaryInput
from app.application.use_cases.analysis import FALLBACK_SUFFIX, AnalyzeTranscript
from app.domain.analysis import InterestLabel, SummarizerUnavailableError
from app.domain.insight import (
    MAX_SUMMARY_CHARS,
    ProposedEvidence,
    ProposedInsight,
    ProposedMention,
    ProposedSpeaker,
    ProposedTopic,
)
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


async def test_si_la_ia_falla_se_usa_el_resumen_sin_ia(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    analyze = AnalyzeTranscript(_dictionary(), _Broken(), ExtractiveSummarizer())

    result = await analyze.analyze(1, PEPE, SEGMENTS)

    assert result.summary_engine == "extractivo" + FALLBACK_SUFFIX
    assert result.summary.startswith("Conversación de 2 hablantes (00:12).")
    assert "Homicidio y armas («fierro»)" in result.summary
    assert result.level > 0
    # Qué pasó queda en el log (la pantalla no lo dice, regla de Benji).
    (warning,) = [r for r in caplog.records if r.getMessage().startswith("El análisis con IA")]
    assert getattr(warning, "detail", None) == "No respondió."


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


# --- con el analista de IA (F7) ----------------------------------------------------


def _proposal(alias: str | None = "Chuy") -> ProposedInsight:
    return ProposedInsight(
        subject_title="Entrega de diez kilos",
        subject_description="B avisa que trae diez kilos.",
        category="drug_trafficking",
        ai_level="high",
        ai_level_reason="Hablan de una entrega.",
        speakers=(
            ProposedSpeaker(
                "A", "caller", "Pregunta.", alias, "low", ProposedEvidence(1, "Ya llegó el pollo")
            ),
        ),
        topics=(
            ProposedTopic(
                "drug_trafficking",
                "la blanca",
                "Cocaína",
                "high",
                ProposedEvidence(2, "diez kilos y la blanca"),
            ),
            ProposedTopic(
                "drug_trafficking", "el cuerno", "Arma", "low", ProposedEvidence(2, "el cuerno")
            ),
        ),
        code_suggestions=(
            # «kilos» ya está en el diccionario del equipo; «el fierro» es de Pepe,
            # así que para Ana sí es una sugerencia.
            ProposedTopic("none", "kilos", "", "low", ProposedEvidence(2, "diez kilos")),
            ProposedTopic(
                "homicide_weapons", "el fierro", "Arma", "medium", ProposedEvidence(2, "el fierro")
            ),
        ),
        places=(),
        # «00:04» es la marca del renglón 2 (empieza en 4.5 s), no una hora
        # dicha: un eco del reloj, que no cuenta como descartado.
        times=(ProposedMention("00:04", 2),),
    )


class _Analyst:
    def __init__(self, summary: str = "A pregunta; B responde.", *, broken: bool = False) -> None:
        self.summary = summary
        self.broken = broken
        self.seen: list[SummaryInput] = []

    @property
    def name(self) -> str:
        return "openai/gpt-6-luna"

    async def read(self, source: SummaryInput) -> CallReading:
        self.seen.append(source)
        if self.broken:
            msg = "OpenAI no respondió."
            raise SummarizerUnavailableError(msg)
        return CallReading(self.summary, _proposal())


async def test_con_analista_guarda_el_insight_aterrizado() -> None:
    analyst = _Analyst("  A pregunta; B responde.  ")
    analyze = AnalyzeTranscript(_dictionary(), _Broken(), ExtractiveSummarizer(), analyst=analyst)

    result = await analyze.analyze(1, ANA, SEGMENTS)

    # El analista va en lugar del resumen (_Broken nunca se llama).
    assert (result.summary, result.summary_engine) == (
        "A pregunta; B responde.",
        "openai/gpt-6-luna",
    )
    assert analyst.seen[0].segments == SEGMENTS
    assert [f.term for f in analyst.seen[0].findings] == ["el pollo", "kilos", "la blanca"]
    insight = result.insight
    assert insight is not None
    assert insight.subject.title == "Entrega de diez kilos"
    assert [(t.term, t.evidence.segment) for t in insight.topics] == [("la blanca", 1)]
    assert [t.term for t in insight.code_suggestions] == ["el fierro"]
    # La cita del hablante aterriza, el apodo no está en el texto y el
    # «cuerno» tampoco: 2 descartados, más la sugerencia que ya está.
    assert insight.speakers[0].alias is None
    assert insight.discarded == 3
    assert result.level == 78


async def test_analista_falla_usa_extractivo_sin_insight() -> None:
    analyst = _Analyst(broken=True)
    analyze = AnalyzeTranscript(_dictionary(), _Fixed(), ExtractiveSummarizer(), analyst=analyst)

    result = await analyze.analyze(1, ANA, SEGMENTS)

    assert result.insight is None
    assert result.summary_engine == "extractivo" + FALLBACK_SUFFIX
    assert result.summary.startswith("Conversación de 2 hablantes")


async def test_analista_resumen_vacio_usa_extractivo() -> None:
    analyze = AnalyzeTranscript(
        _dictionary(), _Fixed(), ExtractiveSummarizer(), analyst=_Analyst("   ")
    )

    result = await analyze.analyze(1, ANA, SEGMENTS)

    assert result.insight is None
    assert result.summary_engine == "extractivo" + FALLBACK_SUFFIX


async def test_resumen_desbocado_se_recorta_al_tope() -> None:
    # La IA (o algo dicho en el audio) puede dar un resumen de decenas de KB:
    # se guardaría y saldría en pantalla, PDF y HTML.
    runaway = "A pregunta por la entrega y B responde que ya llegó. " * 200
    analyze = AnalyzeTranscript(
        _dictionary(), _Broken(), ExtractiveSummarizer(), analyst=_Analyst(runaway)
    )

    result = await analyze.analyze(1, ANA, SEGMENTS)

    assert len(result.summary) <= MAX_SUMMARY_CHARS
    assert result.summary.endswith("…")
    assert result.summary_engine == "openai/gpt-6-luna"
    assert result.insight is not None


async def test_log_del_analisis_no_lleva_texto(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    analyze = AnalyzeTranscript(_dictionary(), _Fixed(), ExtractiveSummarizer(), analyst=_Analyst())

    await analyze.analyze(7, ANA, SEGMENTS)
    await AnalyzeTranscript(
        _dictionary(), _Fixed(), ExtractiveSummarizer(), analyst=_Analyst(broken=True)
    ).analyze(8, ANA, SEGMENTS)

    (reviewed,) = [r for r in caplog.records if r.getMessage() == "Análisis con IA revisado"]
    counts = ("audio_id", "speakers", "topics", "suggestions", "discarded", "clock_echoes")
    assert [getattr(reviewed, name) for name in counts] == [7, 1, 1, 1, 3, 1]
    # El desglose de lo descartado: solo conteos por lista.
    assert reviewed.__dict__["discarded_by_list"] == {
        "category": 0,
        "ai_level": 0,
        "speakers": 1,
        "topics": 1,
        "code_suggestions": 1,
        "places": 0,
        "times": 0,
    }
    forbidden = ("pollo", "blanca", "fierro", "Entrega", "drug_trafficking", "kilos", "Chuy")
    for record in caplog.records:
        logged = record.getMessage() + str(record.__dict__)
        assert not any(word in logged for word in forbidden), record.getMessage()
