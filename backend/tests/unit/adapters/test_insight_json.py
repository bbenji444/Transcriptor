"""El análisis de la IA y las dudas como JSONB (F7): ida y vuelta, y lectura tolerante."""

import json

from app.adapters.persistence.insight_json import (
    doubts_from_json,
    doubts_to_json,
    insight_from_json,
    insight_to_json,
)
from app.domain.analysis import InterestLabel
from app.domain.insight import (
    AiInsight,
    AiTopic,
    Confidence,
    ConversationSubject,
    CrimeCategory,
    Evidence,
    Mention,
    SpeakerProfile,
    SpeakerRole,
)
from app.domain.transcription import Doubt

INSIGHT = AiInsight(
    version=1,
    subject=ConversationSubject("Entrega en la bodega", "B avisa que llegó el pollo."),
    category=CrimeCategory.DRUG_TRAFFICKING,
    ai_level=InterestLabel.HIGH,
    ai_level_reason="Hablan de diez kilos.",
    speakers=(
        SpeakerProfile(
            "A",
            SpeakerRole.CALLEE,
            "Contesta.",
            "Chuy",
            Confidence.MEDIUM,
            Evidence(0, 0.54, "qué onda, Chuy"),
        ),
        SpeakerProfile("B", SpeakerRole.UNKNOWN, "Avisa.", None, Confidence.LOW, None, "A"),
    ),
    topics=(
        AiTopic(
            CrimeCategory.DRUG_TRAFFICKING,
            "la merca",
            "Droga",
            Confidence.HIGH,
            Evidence(3, 11.2, "la merca viene limpia"),
        ),
    ),
    code_suggestions=(
        AiTopic(
            CrimeCategory.OTHER_CRIME,
            "la otra línea",
            "Otro teléfono",
            Confidence.MEDIUM,
            Evidence(9, 30.6, "mejor por la otra línea"),
        ),
    ),
    places=(Mention("la bodega", 2, 6.1),),
    times=(Mention("a las seis", 9, 31.0),),
    discarded=2,
)


def test_ida_y_vuelta() -> None:
    raw = insight_to_json(INSIGHT)

    assert raw is not None
    assert "línea" in raw  # con acentos tal cual
    data = json.loads(raw)
    assert data["version"] == 1
    assert data["speakers"][1]["evidence"] is None
    assert [s["same_as"] for s in data["speakers"]] == [None, "A"]
    # Lo que no se guarda (solo va al log) no está en el JSON.
    assert "clock_echoes" not in data
    assert "discarded_by_list" not in data
    assert data["topics"][0]["evidence"] == {
        "segment": 3,
        "seconds": 11.2,
        "quote": "la merca viene limpia",
    }
    # psycopg entrega el jsonb ya leído; un texto también sirve.
    assert insight_from_json(data) == INSIGHT
    assert insight_from_json(raw) == INSIGHT
    assert insight_to_json(None) is None


def test_json_raro_da_none_sin_lanzar() -> None:
    assert insight_from_json(None) is None
    assert insight_from_json("no es json") is None
    assert insight_from_json([1, 2]) is None
    assert insight_from_json({"version": 2}) is None

    data = json.loads(insight_to_json(INSIGHT) or "{}")
    data["category"] = "nueva_categoria"
    data["ai_level"] = "altisimo"
    data["subject"] = "texto"
    data["ai_level_reason"] = 3
    data["discarded"] = -1
    data["speakers"] = [
        "no es objeto",
        {"label": 1},
        {"label": "A", "description": "x", "role": "jefe", "evidence": {"segment": "1"}},
        {"label": "B", "description": "x", "role": "jefe", "alias": 5, "evidence": None},
    ]
    data["topics"] = [{"term": "t", "meaning": "m", "evidence": None}]
    data["places"] = [{"text": "aquí", "segment": True, "seconds": 1}]
    data["times"] = "nada"

    insight = insight_from_json(data)

    assert insight is not None
    assert (insight.category, insight.ai_level) == (CrimeCategory.OTHER_CRIME, InterestLabel.NONE)
    assert insight.subject == ConversationSubject("", "")
    assert (insight.ai_level_reason, insight.discarded) == ("", 0)
    assert insight.speakers == (
        SpeakerProfile("B", SpeakerRole.UNKNOWN, "x", None, Confidence.LOW, None),
    )
    assert (insight.topics, insight.places, insight.times) == ((), (), ())
    assert insight.code_suggestions == INSIGHT.code_suggestions


def test_dudas_ida_y_vuelta() -> None:
    doubts = (Doubt(18, 23, 0.42), Doubt(0, 3, 0.1))

    raw = doubts_to_json(doubts)

    assert json.loads(raw) == [
        {"start": 18, "end": 23, "probability": 0.42},
        {"start": 0, "end": 3, "probability": 0.1},
    ]
    assert doubts_from_json(json.loads(raw)) == doubts
    assert doubts_from_json(raw) == doubts
    assert doubts_to_json(()) == "[]"
    assert doubts_from_json(None) == ()
    assert doubts_from_json(
        [
            {"start": 5, "end": 2, "probability": 0.3},
            {"start": 0, "end": 2, "probability": 1.5},
            {"start": 0, "end": 2},
            {"start": 1, "end": 4, "probability": 0},
        ]
    ) == (Doubt(1, 4, 0.0),)


def test_analisis_viejo_sin_misma_voz_se_lee_como_ninguna() -> None:
    data = json.loads(insight_to_json(INSIGHT) or "{}")
    for speaker in data["speakers"]:
        del speaker["same_as"]
    data["speakers"].append(
        {"label": "C", "role": "unknown", "description": "", "same_as": 7, "evidence": None}
    )

    insight = insight_from_json(data)

    assert insight is not None
    assert [(s.label, s.same_as) for s in insight.speakers] == [
        ("A", None),
        ("B", None),
        ("C", None),
    ]
