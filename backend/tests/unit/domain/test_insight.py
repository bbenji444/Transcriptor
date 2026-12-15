"""El aterrizaje de lo que propone la IA (F7, ADR-0007): solo queda lo que está en el texto.

Los renglones son los de la llamada sintética 01-bodega (guion inventado).
"""

from dataclasses import replace
from typing import Any

import pytest

from app.domain.analysis import InterestLabel
from app.domain.insight import (
    DISCARD_LISTS,
    MAX_AI_TOPICS,
    MAX_SUBJECT_TITLE_CHARS,
    Confidence,
    CrimeCategory,
    Evidence,
    ProposedEvidence,
    ProposedInsight,
    ProposedMention,
    ProposedSpeaker,
    ProposedTopic,
    SpeakerRole,
    alias_said_directly,
    clip,
    ground_insight,
    locate_evidence,
)
from app.domain.technical_words import TECHNICAL_WORDS
from app.domain.transcription import Segment

SEGMENTS = (
    Segment("A", 0.5, 3.0, "Bueno, ¿qué onda, Chuy?"),
    Segment("A", 3.4, 5.0, "Ya llegó el pollo."),
    Segment("B", 5.9, 10.8, "Ya, rey; llegaron diez kilos a la bodega de la colonia Industrial."),
    Segment("A", 12.2, 14.8, "¿Y la merca viene limpia o la tienen que cortar?"),
    Segment("B", 15.0, 23.0, "Viene pura; el patrón quiere que la repartan mañana temprano."),
    Segment("A", 32.5, 36.0, "Nos vemos en la bodega a las seis."),
)


def _topic(term: str, segment: int, quote: str, **values: str) -> ProposedTopic:
    fields = {"category": "drug_trafficking", "meaning": "Cocaína", "confidence": "high"}
    fields.update(values)
    return ProposedTopic(
        fields["category"],
        term,
        fields["meaning"],
        fields["confidence"],
        ProposedEvidence(segment, quote),
    )


def _speaker(
    label: str,
    segment: int,
    quote: str,
    alias: str | None = None,
    same_as: str | None = None,
) -> ProposedSpeaker:
    return ProposedSpeaker(
        label,
        "caller",
        "Pregunta por la entrega.",
        alias,
        "medium",
        ProposedEvidence(segment, quote),
        same_as,
    )


def _proposal(**values: Any) -> ProposedInsight:
    base = ProposedInsight(
        subject_title="Entrega de diez kilos en una bodega",
        subject_description="B avisa que llegaron diez kilos; A pregunta si vienen limpios.",
        category="drug_trafficking",
        ai_level="high",
        ai_level_reason="Hablan de diez kilos de merca.",
        speakers=(),
        topics=(),
        code_suggestions=(),
        places=(),
        times=(),
    )
    return replace(base, **values)


def test_cita_literal_aterriza_con_segundo_del_renglon() -> None:
    insight = ground_insight(
        _proposal(topics=(_topic("el pollo", 2, "Ya llegó el pollo."),)), SEGMENTS, ()
    )

    assert insight.topics[0].evidence == Evidence(1, 3.4, "Ya llegó el pollo.")
    assert (insight.topics[0].category, insight.topics[0].confidence) == (
        CrimeCategory.DRUG_TRAFFICKING,
        Confidence.HIGH,
    )
    assert insight.discarded == 0
    assert insight.version == 1


def test_cita_en_renglon_vecino_se_corrige() -> None:
    # La IA dice el renglón 3, pero la cita está en el 2 (y sin acentos).
    insight = ground_insight(
        _proposal(topics=(_topic("el pollo", 3, "ya llego el POLLO"),)), SEGMENTS, ()
    )

    assert insight.topics[0].evidence.segment == 1
    assert insight.topics[0].evidence.quote == "ya llego el POLLO"


def test_cita_inventada_se_descarta_y_cuenta() -> None:
    insight = ground_insight(
        _proposal(
            topics=(
                _topic("el pollo", 2, "Ya llegó el pollo a la casa."),
                # Está en el texto, pero a más de un renglón de distancia.
                _topic("la merca", 1, "la merca viene limpia"),
                _topic("la merca", 99, "la merca viene limpia"),
            )
        ),
        SEGMENTS,
        (),
    )

    assert (insight.topics, insight.discarded) == ((), 3)


def test_cita_de_mas_de_40_palabras_se_descarta() -> None:
    long_text = " ".join(["palabra"] * 41)
    segments = (*SEGMENTS, Segment("B", 40, 60, long_text))

    insight = ground_insight(_proposal(topics=(_topic("palabra", 7, long_text),)), segments, ())

    assert (insight.topics, insight.discarded) == ((), 1)


def test_hablante_con_letra_que_no_existe_se_descarta() -> None:
    insight = ground_insight(
        _proposal(
            speakers=(
                _speaker("C", 1, "qué onda, Chuy"),
                _speaker("B", 3, "llegaron diez kilos"),
                _speaker("A", 1, "qué onda, Chuy"),
                # Repetido: vale el primero, sin contarlo como descartado.
                _speaker("A", 2, "Ya llegó el pollo."),
            )
        ),
        SEGMENTS,
        (),
    )

    assert [s.label for s in insight.speakers] == ["A", "B"]
    assert insight.speakers[0].evidence == Evidence(0, 0.5, "qué onda, Chuy")
    assert insight.speakers[0].role is SpeakerRole.CALLER
    assert insight.discarded == 1


def test_apodo_que_no_esta_en_el_texto_se_quita() -> None:
    insight = ground_insight(
        _proposal(
            speakers=(
                _speaker("A", 2, "Ya llegó el pollo.", alias="El Güero"),
                # A le dice «Chuy» a B: es el apodo de B.
                _speaker("B", 3, "llegaron diez kilos", alias="  Chuy "),
            )
        ),
        SEGMENTS,
        (),
    )

    assert [(s.label, s.alias) for s in insight.speakers] == [("A", None), ("B", "Chuy")]
    assert insight.discarded == 1


def test_apodo_que_solo_dice_la_misma_letra_sin_presentarse_se_quita() -> None:
    # A dice «¿qué onda, Chuy?»: le habla a Chuy, así que Chuy no es A (la
    # falla de 3 de 17 llamadas reales, 14/12/2026).
    insight = ground_insight(
        _proposal(speakers=(_speaker("A", 1, "qué onda, Chuy", alias="Chuy"),)),
        SEGMENTS,
        (),
    )

    assert insight.speakers[0].alias is None
    assert insight.speakers[0].evidence is not None
    assert dict(insight.discarded_by_list)["speakers"] == 1


INTRODUCED = (
    Segment("A", 0.5, 1.0, "¿Bueno?"),
    Segment("B", 1.6, 4.0, "Quiubo, habla el Chato. Oye, dile a la Güera que ya voy."),
    Segment("A", 4.6, 5.5, "Sí, soy yo, Lupe. ¿Qué pasó?"),
    Segment("B", 6.0, 7.0, "Aquí el Flaco, ¿cómo estás? Mi nombre es Toño, por cierto."),
    Segment("A", 7.5, 9.0, "Le atiende Leti, para servirle."),
)


@pytest.mark.parametrize(
    ("label", "alias", "kept"),
    [
        ("B", "el Chato", "el Chato"),
        ("B", "Chato", "Chato"),
        ("A", "Lupe", "Lupe"),
        ("B", "Toño", "Toño"),
        ("B", "Flaco", "Flaco"),
        ("A", "Leti", "Leti"),
        # B habla de la Güera; A no la dice: no es apodo de B.
        ("B", "la Güera", None),
        # A no se presenta como el Chato: lo dice B (y B se presenta así).
        ("A", "el Chato", None),
    ],
)
def test_apodo_con_que_la_letra_se_presenta_se_queda(
    label: str, alias: str, kept: str | None
) -> None:
    quote = {"A": "soy yo, Lupe", "B": "habla el Chato"}[label]
    segment = {"A": 3, "B": 2}[label]

    insight = ground_insight(
        _proposal(speakers=(_speaker(label, segment, quote, alias=alias),)), INTRODUCED, ()
    )

    assert insight.speakers[0].alias == kept


@pytest.mark.parametrize(
    ("said", "speaker_keeps"),
    [
        # «te llamo» y «le llamo» no son «me llamo»: A le habla a Beto o a Chuy.
        ("Sale, ahorita te llamo, Beto.", False),
        ("Ya luego le llamo, Chuy.", False),
        # «Aquí» solo presenta si el nombre va justo después y cierra la frase:
        # con la coma, A le habla a Chuy; sin pausa después, habla de otro.
        ("Aquí, Chuy, ya llegamos.", False),
        ("Aquí Chuy dice que sí.", False),
        ("Aquí el Flaco me dijo que sí.", False),
        # Las presentaciones de verdad se quedan con la letra que habla.
        ("Me llamo Beto, para servirle.", True),
        ("Aquí Chuy, ¿qué onda?", True),
        ("Aquí el Flaco.", True),
        ("Quiubo, aquí Beto", True),
    ],
)
def test_llamar_o_decir_aqui_no_siempre_es_presentarse(said: str, speaker_keeps: bool) -> None:
    alias = "el Flaco" if "Flaco" in said else ("Beto" if "Beto" in said else "Chuy")
    segments = (Segment("B", 0.0, 1.0, "¿Bueno?"), Segment("A", 1.5, 3.0, said))

    assert alias_said_directly(alias, "A", segments) is speaker_keeps
    # Si no se presenta, el nombre es de la otra voz (o de alguien de quien se habla).
    assert alias_said_directly(alias, "B", segments) is not speaker_keeps


def test_sin_apodo_la_confianza_del_apodo_es_baja() -> None:
    sure = replace(_speaker("B", 3, "llegaron diez kilos"), alias_confidence="high")

    insight = ground_insight(_proposal(speakers=(sure,)), SEGMENTS, ())

    assert (insight.speakers[0].alias, insight.speakers[0].alias_confidence) == (
        None,
        Confidence.LOW,
    )
    assert insight.discarded == 0


def test_ante_temas_de_delito_la_categoria_no_queda_en_ninguna() -> None:
    # «Ante señales, al menos baja, nunca ninguna»: si la IA ve un tema de
    # delito, la llamada no es «sin relación con delitos».
    insight = ground_insight(
        _proposal(
            category="none",
            ai_level="none",
            topics=(
                _topic("pura", 5, "Viene pura", category="none"),
                _topic("la merca", 4, "la merca viene limpia", confidence="low"),
            ),
        ),
        SEGMENTS,
        (),
    )

    assert insight.category is CrimeCategory.DRUG_TRAFFICKING
    assert insight.ai_level is InterestLabel.LOW
    assert insight.discarded == 0


def test_al_subir_la_valoracion_el_motivo_ya_no_dice_que_no_hay_senales() -> None:
    # El motivo se ve junto a la valoración (pantalla, PDF y HTML): el que
    # escribió la IA justificaba «none» y contradecía «Valoración: Baja».
    calm = "Es una plática entre conocidos sin ninguna señal de delito."
    raised = ground_insight(
        _proposal(
            category="none",
            ai_level="none",
            ai_level_reason=calm,
            topics=(_topic("la merca", 4, "la merca viene limpia", confidence="low"),),
        ),
        SEGMENTS,
        (),
    )
    # Si la IA ya había valorado la llamada, su motivo se queda.
    kept = ground_insight(
        _proposal(
            category="none",
            ai_level="low",
            ai_level_reason="Mencionan la merca de pasada.",
            topics=(_topic("la merca", 4, "la merca viene limpia", confidence="low"),),
        ),
        SEGMENTS,
        (),
    )

    assert (raised.ai_level, raised.ai_level_reason) == (
        InterestLabel.LOW,
        "Hay una señal débil: «la merca».",
    )
    assert (kept.category, kept.ai_level) == (CrimeCategory.DRUG_TRAFFICKING, InterestLabel.LOW)
    assert kept.ai_level_reason == "Mencionan la merca de pasada."
    assert TECHNICAL_WORDS.search(raised.ai_level_reason) is None


def test_con_categoria_de_delito_la_valoracion_es_al_menos_baja() -> None:
    insight = ground_insight(
        _proposal(
            category="extortion_kidnapping",
            ai_level="none",
            ai_level_reason="No hay nada que valorar.",
        ),
        SEGMENTS,
        (),
    )

    assert (insight.category, insight.ai_level) == (
        CrimeCategory.EXTORTION_KIDNAPPING,
        InterestLabel.LOW,
    )
    # Sin un tema que lo diga, un motivo neutro que concuerde con «Baja».
    assert insight.ai_level_reason == "Hay una señal débil de un posible delito."
    assert TECHNICAL_WORDS.search(insight.ai_level_reason) is None


def test_sin_senales_se_queda_en_ninguna() -> None:
    calm = ground_insight(_proposal(category="none", ai_level="none"), SEGMENTS, ())
    medium = ground_insight(_proposal(ai_level="medium"), SEGMENTS, ())

    assert (calm.category, calm.ai_level) == (CrimeCategory.NONE, InterestLabel.NONE)
    assert medium.ai_level is InterestLabel.MEDIUM


def test_hablante_sin_evidencia_se_conserva_sin_cita() -> None:
    weird = ProposedSpeaker("B", "jefe", "x" * 200, "", "segura", ProposedEvidence(3, "no dijo"))

    insight = ground_insight(_proposal(speakers=(weird,)), SEGMENTS, ())

    (speaker,) = insight.speakers
    assert speaker.evidence is None
    assert speaker.alias is None
    # Papel y confianza desconocidos quedan en lo más prudente.
    assert (speaker.role, speaker.alias_confidence) == (SpeakerRole.UNKNOWN, Confidence.LOW)
    assert len(speaker.description) <= 120
    assert speaker.description.endswith("…")
    assert insight.discarded == 1


def test_tema_sin_su_termino_en_la_cita_se_descarta() -> None:
    insight = ground_insight(
        _proposal(
            topics=(
                _topic("los halcones", 2, "Ya llegó el pollo."),
                # El término no está en la cita pero sí en el renglón: vale.
                _topic("diez kilos", 3, "la bodega de la colonia Industrial"),
            )
        ),
        SEGMENTS,
        (),
    )

    assert [t.term for t in insight.topics] == ["diez kilos"]
    assert insight.discarded == 1


def test_temas_repetidos_y_tope_de_12() -> None:
    segments = tuple(Segment("A", float(i), i + 0.5, f"Trae el paquete {i}.") for i in range(20))
    topics = [_topic("el paquete", i + 1, f"Trae el paquete {i}") for i in range(20)]
    repeated = _topic("El  Paquete", 1, "Trae el paquete 0")

    insight = ground_insight(_proposal(topics=(topics[0], repeated, *topics[1:])), segments, ())

    assert len(insight.topics) == MAX_AI_TOPICS
    assert [t.evidence.segment for t in insight.topics] == list(range(MAX_AI_TOPICS))
    assert insight.discarded == 0


def test_sugerencia_que_ya_esta_en_el_diccionario_se_quita() -> None:
    insight = ground_insight(
        _proposal(
            code_suggestions=(
                _topic("El Patrón", 5, "el patrón quiere que la repartan"),
                _topic("la merca", 4, "la merca viene limpia"),
            )
        ),
        SEGMENTS,
        ("el patron", "Cocaína"),
    )

    assert [t.term for t in insight.code_suggestions] == ["la merca"]
    assert insight.discarded == 1


def test_sugerencia_repetida_en_otro_renglon_queda_una_sola_vez() -> None:
    insight = ground_insight(
        _proposal(
            code_suggestions=(
                _topic("la bodega", 3, "a la bodega de la colonia Industrial"),
                _topic("La Bodega", 6, "Nos vemos en la bodega"),
                _topic("diez kilos", 3, "llegaron diez kilos"),
            )
        ),
        SEGMENTS,
        (),
    )

    # Una entrada por clave: un solo botón «Agregar» y un solo renglón en el reporte.
    assert [(t.term, t.evidence.segment) for t in insight.code_suggestions] == [
        ("la bodega", 2),
        ("diez kilos", 2),
    ]
    # Es repetida, no inventada: no cuenta como descartada.
    assert insight.discarded == 0


def test_sugerencia_de_mas_de_8_palabras_se_quita() -> None:
    quote = "Ya, rey; llegaron diez kilos a la bodega de la colonia Industrial."
    long_meaning = "m " * 150

    insight = ground_insight(
        _proposal(
            code_suggestions=(
                _topic(quote, 3, quote),
                _topic("diez kilos", 3, quote, meaning=long_meaning),
            )
        ),
        SEGMENTS,
        (),
    )

    assert [t.term for t in insight.code_suggestions] == ["diez kilos"]
    assert len(insight.code_suggestions[0].meaning) <= 200
    assert insight.discarded == 1


def test_titulo_largo_se_corta_en_palabra_con_puntos() -> None:
    title = "Coordinación de recepción y distribución de una sustancia aparentemente narcótica."

    insight = ground_insight(
        _proposal(subject_title=title, subject_description="  dos   espacios  "),
        SEGMENTS,
        (),
    )

    assert len(title) > MAX_SUBJECT_TITLE_CHARS
    assert insight.subject.title == (
        "Coordinación de recepción y distribución de una sustancia aparentemente…"
    )
    assert insight.subject.description == "dos espacios"
    assert clip("", 10) == ""
    assert clip("palabrademasiadolarga", 10) == "palabrade…"


def test_categoria_invalida_queda_otro_delito() -> None:
    insight = ground_insight(
        _proposal(
            category="narcotráfico",
            ai_level="alto",
            topics=(_topic("el pollo", 2, "Ya llegó el pollo.", category="x", confidence="y"),),
        ),
        SEGMENTS,
        (),
    )

    assert insight.category is CrimeCategory.OTHER_CRIME
    # La valoración inválida sería «none», pero con «otro posible delito» es
    # al menos «low» (ante señales, nunca ninguna).
    assert insight.ai_level is InterestLabel.LOW
    assert (insight.topics[0].category, insight.topics[0].confidence) == (
        CrimeCategory.OTHER_CRIME,
        Confidence.LOW,
    )
    assert insight.discarded == 2


def test_lugares_y_horas_aterrizan_o_se_descartan() -> None:
    insight = ground_insight(
        _proposal(
            places=(
                ProposedMention("la bodega de la colonia Industrial", 3),
                ProposedMention("La bodega de la colonia industrial", 3),
                ProposedMention("la bodega", 6),
                ProposedMention("Tepito", 3),
            ),
            times=(ProposedMention("mañana temprano", 4), ProposedMention("a las seis", 6)),
        ),
        SEGMENTS,
        (),
    )

    assert [(m.text, m.segment, m.seconds) for m in insight.places] == [
        ("la bodega de la colonia Industrial", 2, 5.9),
        ("la bodega", 5, 32.5),
    ]
    assert [(m.text, m.segment) for m in insight.times] == [
        ("mañana temprano", 4),
        ("a las seis", 5),
    ]
    assert insight.discarded == 1


def test_sin_renglones_todo_se_descarta() -> None:
    insight = ground_insight(
        _proposal(
            speakers=(_speaker("A", 1, "hola"),),
            topics=(_topic("hola", 1, "hola"),),
            places=(ProposedMention("aquí", 1),),
        ),
        (),
        (),
    )

    assert (insight.speakers, insight.topics, insight.places) == ((), (), ())
    assert insight.discarded == 3


def test_ubicar_una_cita_sola() -> None:
    # La misma regla del aterrizaje, para contar citas (scripts/evaluar_ia.py).
    assert locate_evidence(ProposedEvidence(1, "ya llegó el pollo"), SEGMENTS) == Evidence(
        1, 3.4, "ya llegó el pollo"
    )
    assert locate_evidence(ProposedEvidence(5, "llegó el pollo"), SEGMENTS) is None
    assert locate_evidence(ProposedEvidence(2, "   "), SEGMENTS) is None
    assert locate_evidence(ProposedEvidence(99, "el pollo"), SEGMENTS) is None


# --- Ecos del reloj (14/12/2026): la IA copia el minuto del renglón como hora ---


def test_hora_igual_al_minuto_del_renglon_es_eco_y_no_inventada() -> None:
    # Así lo vio la IA: «[4] (00:12) A: ¿Y la merca…», «[5] (00:15) B: …».
    insight = ground_insight(
        _proposal(
            times=(
                ProposedMention("00:12", 4),
                # Entre paréntesis, y del renglón vecino (la IA a veces se
                # equivoca por uno, como con las citas).
                ProposedMention(" (00:15) ", 4),
                ProposedMention("a las seis", 6),
            )
        ),
        SEGMENTS,
        (),
    )

    assert [(m.text, m.segment) for m in insight.times] == [("a las seis", 5)]
    assert insight.clock_echoes == 2
    assert insight.discarded == 0


def test_hora_con_forma_de_reloj_que_no_es_la_del_renglon_se_descarta() -> None:
    insight = ground_insight(
        _proposal(
            times=(
                # El minuto del renglón 6 (00:32), pero dicho del renglón 2.
                ProposedMention("00:32", 2),
                ProposedMention("10:30", 3),
                ProposedMention("1:00:12", 4),
            )
        ),
        SEGMENTS,
        (),
    )

    assert (insight.times, insight.clock_echoes, insight.discarded) == ((), 0, 3)
    assert dict(insight.discarded_by_list)["times"] == 3


def test_hora_con_forma_de_reloj_dicha_en_el_texto_aterriza() -> None:
    segments = (*SEGMENTS, Segment("B", 40.0, 43.0, "Mejor a las 10:30 en la bodega."))

    insight = ground_insight(
        _proposal(times=(ProposedMention("a las 10:30", 7), ProposedMention("10:30", 7))),
        segments,
        (),
    )

    assert [(m.text, m.segment, m.seconds) for m in insight.times] == [
        ("a las 10:30", 6, 40.0),
        ("10:30", 6, 40.0),
    ]
    assert (insight.clock_echoes, insight.discarded) == (0, 0)


def test_lo_descartado_se_desglosa_por_lista() -> None:
    insight = ground_insight(
        _proposal(
            category="narcotráfico",
            speakers=(_speaker("C", 1, "qué onda, Chuy"),),
            topics=(_topic("el pollo", 2, "Ya llegó el pollo a la casa."),),
            code_suggestions=(
                _topic("la merca", 99, "la merca viene limpia"),
                _topic("El Patrón", 5, "el patrón quiere que la repartan"),
            ),
            places=(ProposedMention("Tepito", 3),),
            times=(ProposedMention("00:12", 4), ProposedMention("el lunes", 1)),
        ),
        SEGMENTS,
        ("el patron",),
    )

    assert [name for name, _ in insight.discarded_by_list] == list(DISCARD_LISTS)
    assert dict(insight.discarded_by_list) == {
        "category": 1,
        "ai_level": 0,
        "speakers": 1,
        "topics": 1,
        "code_suggestions": 2,
        "places": 1,
        "times": 1,
    }
    assert insight.discarded == 7
    assert insight.clock_echoes == 1


# --- La misma voz que otra letra (same_as, 14/12/2026) ---


def test_misma_voz_que_otra_letra_que_existe_se_conserva() -> None:
    segments = (*SEGMENTS, Segment("C", 37.0, 37.4, "Va."))

    insight = ground_insight(
        _proposal(
            speakers=(
                _speaker("A", 1, "qué onda, Chuy"),
                _speaker("C", 7, "Va", same_as=" A "),
                _speaker("B", 3, "llegaron diez kilos", same_as=None),
            )
        ),
        segments,
        (),
    )

    assert [(s.label, s.same_as) for s in insight.speakers] == [
        ("A", None),
        ("B", None),
        ("C", "A"),
    ]
    assert insight.discarded == 0


def test_misma_voz_con_letra_que_no_existe_o_la_propia_se_quita() -> None:
    insight = ground_insight(
        _proposal(
            speakers=(
                _speaker("A", 1, "qué onda, Chuy", same_as="A"),
                _speaker("B", 3, "llegaron diez kilos", same_as="D"),
            )
        ),
        SEGMENTS,
        (),
    )

    assert [(s.label, s.same_as) for s in insight.speakers] == [("A", None), ("B", None)]
    assert insight.discarded == 2
    assert dict(insight.discarded_by_list)["speakers"] == 2


def test_misma_voz_vacia_es_ninguna() -> None:
    insight = ground_insight(
        _proposal(speakers=(_speaker("A", 1, "qué onda, Chuy", same_as="  "),)), SEGMENTS, ()
    )

    assert insight.speakers[0].same_as is None
    assert insight.discarded == 0
