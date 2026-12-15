"""El híbrido de OpenAI (F7): repartir el texto en las frases del diarize, turnos y medidas.

Las dos pruebas «de verdad» usan las respuestas grabadas de los audios
sintéticos (``tests/fixtures/openai``) y su guion (``tests/fixtures/guiones``).
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from app.domain.alignment import (
    HybridResult,
    TextWord,
    join_words,
    merge_hybrid,
    merge_turns,
    reunite_sentences,
    speaker_attribution,
    speaking_shares,
    text_words,
)
from app.domain.transcription import Doubt, Segment, word_error_rate

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def recorded(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "openai" / name).read_text("utf-8"))
    return data


def script(audio: str) -> list[tuple[str, str]]:
    data = json.loads((FIXTURES / "guiones" / f"{audio}.json").read_text("utf-8"))
    return [(turn["speaker"], turn["text"]) for turn in data["turns"]]


def phrases_of(diarize: dict[str, Any]) -> list[Segment]:
    return [
        Segment(s["speaker"], float(s["start"]), float(s["end"]), s["text"].strip())
        for s in diarize["segments"]
    ]


def tokens_of(transcribe: dict[str, Any]) -> list[tuple[str, float]]:
    return [(t["token"], float(t["logprob"])) for t in transcribe.get("logprobs", [])]


def words(*texts: str) -> list[TextWord]:
    return [TextWord(text) for text in texts]


def texts(result: HybridResult) -> list[tuple[str, str]]:
    return [(s.speaker, s.text) for s in result.segments]


# --- text_words -------------------------------------------------------------------


def test_texto_con_logprobs_da_la_probabilidad_de_cada_palabra() -> None:
    transcribe = recorded("transcribe-02-cuota-logprobs.json")

    found = text_words(transcribe["text"], tokens_of(transcribe))

    assert [w.text for w in found] == transcribe["text"].split()
    assert all(w.probability is not None for w in found)
    assert found[0].probability == pytest.approx(math.exp(-0.000110626220703125))
    # La palabra toma la ficha menos segura; los espacios sueltos no cuentan.
    made = text_words("Hola mundo", [("Hola", -0.1), (" ", -9.0), ("mu", -0.2), ("ndo", -2.0)])
    assert [(w.text, w.probability) for w in made] == [
        ("Hola", pytest.approx(math.exp(-0.1))),
        ("mundo", pytest.approx(math.exp(-2.0))),
    ]


def test_texto_sin_logprobs_o_que_no_cuadra_queda_sin_probabilidad() -> None:
    assert text_words("Ya llegó  el pollo") == words("Ya", "llegó", "el", "pollo")
    # La palabra que las fichas escribieron distinto se queda sin seguridad;
    # las demás conservan la suya (bordes de turno y dudas, 14/12/2026).
    made = text_words("Ya llegó", [("Ya", -0.1), (" llego", -0.2)])
    assert [(w.text, w.probability) for w in made] == [
        ("Ya", pytest.approx(math.exp(-0.1))),
        ("llegó", None),
    ]
    assert text_words("") == []


def test_fichas_con_espacios_de_mas_conservan_las_dudas() -> None:
    # El motor quita los espacios de las orillas del texto (``strip``) pero no
    # de las fichas, o el texto trae un salto de línea donde las fichas un
    # espacio: antes, una sola letra de diferencia borraba TODAS las dudas
    # de la llamada (las 0 dudas en 2973 palabras de una llamada de 21 min).
    tokens = [(" Ya", -0.01), (" llegó", -2.0), ("\n", -0.01), ("el", -0.01), (" pollo.", -0.9)]

    found = text_words("Ya llegó el pollo.", tokens)

    assert [
        (w.text, None if w.probability is None else round(w.probability, 3)) for w in found
    ] == [
        ("Ya", round(math.exp(-0.01), 3)),
        ("llegó", round(math.exp(-2.0), 3)),
        ("el", round(math.exp(-0.01), 3)),
        ("pollo.", round(math.exp(-0.9), 3)),
    ]


def test_una_palabra_distinta_no_borra_las_dudas_del_resto() -> None:
    # Inventado: el texto dice «5» donde las fichas dicen «cinco» (el texto ya
    # no es la unión de las fichas). Solo «5» queda sin seguridad.
    tokens = [("Son", -0.01), (" cinco", -0.01), (" mil", -1.2), (" pesos.", -0.01)]

    found = text_words("Son 5 mil pesos.", tokens)

    assert [w.text for w in found] == ["Son", "5", "mil", "pesos."]
    assert [w.probability is None for w in found] == [False, True, False, False]
    assert found[2].probability == pytest.approx(math.exp(-1.2))
    _, doubts = join_words(found)
    assert [(d.start, d.end) for d in doubts] == [(6, 9)]


# --- merge_hybrid con las respuestas grabadas -------------------------------------


def test_hibrido_02_cuota_reparte_igual_que_la_prueba_real() -> None:
    diarize = recorded("diarize-02-cuota.json")
    transcribe = recorded("transcribe-02-cuota-logprobs.json")
    reference = script("02-cuota")

    result = merge_hybrid(phrases_of(diarize), text_words(transcribe["text"]))

    hybrid_text = " ".join(s.text for s in result.segments)
    assert word_error_rate(" ".join(t for _, t in reference), hybrid_text) == 0.0
    assert speaker_attribution(reference, result.segments) == 1.0
    assert result.orphan_words == 0
    assert result.matched_ratio > 0.9
    # Lo mismo que dio la prueba real (hibrido-02-cuota): el diarize escribió
    # «Sí. ¿Quién habla?» y quedan las comas del texto.
    assert texts(result)[2:4] == [("B", "Sí,"), ("B", "¿quién habla?")]


def test_hibrido_01_bodega_telefono_mejora_al_diarize() -> None:
    diarize = recorded("diarize-01-bodega-telefono.json")
    transcribe = recorded("transcribe-01-bodega-telefono.json")
    reference = script("01-bodega")
    spoken = " ".join(t for _, t in reference)

    result = merge_hybrid(phrases_of(diarize), text_words(transcribe["text"]))

    hybrid_wer = word_error_rate(spoken, " ".join(s.text for s in result.segments))
    assert hybrid_wer <= 0.025
    assert hybrid_wer < word_error_rate(spoken, diarize["text"])
    assert speaker_attribution(reference, result.segments) >= 0.96


# --- merge_hybrid con casos hechos a mano ------------------------------------------


PHRASES = [
    Segment("A", 0.0, 1.0, "ya llegó el pollo"),
    Segment("B", 1.2, 2.0, "órale pues"),
    Segment("A", 2.5, 4.0, "mañana temprano en la bodega"),
]


def test_reemplazo_va_al_segmento_equivalente() -> None:
    # El texto escribió «orale, sale» donde el diarize oyó «órale pues».
    result = merge_hybrid(
        PHRASES,
        words(
            "Ya",
            "llegó",
            "el",
            "pollo.",
            "Órale,",
            "sale.",
            "Mañana",
            "temprano",
            "en",
            "la",
            "bodega.",
        ),
    )

    assert texts(result) == [
        ("A", "Ya llegó el pollo."),
        ("B", "Órale, sale."),
        ("A", "Mañana temprano en la bodega."),
    ]
    assert [(s.start, s.end) for s in result.segments] == [(0.0, 1.0), (1.2, 2.0), (2.5, 4.0)]
    # Un reemplazo con más palabras en el texto: las de sobra, a la última frase del tramo.
    longer = merge_hybrid(
        [Segment("A", 0, 1, "uno"), Segment("B", 1, 2, "dos tres cuatro cinco")],
        words("un", "o", "dos", "tres", "cuatro", "cinco"),
    )
    assert texts(longer) == [("A", "un o"), ("B", "dos tres cuatro cinco")]


def test_inserciones_toman_el_segmento_anterior() -> None:
    result = merge_hybrid(
        PHRASES,
        words(
            "Bueno,",
            "ya",
            "llegó",
            "el",
            "pollo",
            "güey.",
            "Órale",
            "pues.",
            "Mañana",
            "temprano",
            "en",
            "la",
            "bodega.",
        ),
    )

    # «güey» no lo oyó el diarize: va con la frase anterior. «Bueno», que es
    # la primera, va con la siguiente.
    assert texts(result) == [
        ("A", "Bueno, ya llegó el pollo güey."),
        ("B", "Órale pues."),
        ("A", "Mañana temprano en la bodega."),
    ]


def test_palabras_sin_pareja_entre_dos_voces_se_cortan_donde_empieza_la_oracion() -> None:
    # El patrón de las llamadas reales (14/12/2026), con frases inventadas: el
    # diarize no oyó «Bueno,» ni «este,» al empezar el turno de B, y antes se
    # quedaban al final del renglón de A (la primera palabra del turno
    # siguiente pegada al anterior).
    phrases = [
        Segment("A", 0.0, 1.0, "ya llegó el pollo"),
        Segment("B", 1.2, 2.0, "órale nos vemos"),
        Segment("A", 2.5, 4.0, "mañana temprano"),
    ]
    text = words(
        "Ya",
        "llegó",
        "el",
        "pollo.",
        "Bueno,",
        "este,",
        "órale,",
        "nos",
        "vemos.",
        "Mañana",
        "temprano.",
    )

    result = merge_hybrid(phrases, text)

    assert texts(result) == [
        ("A", "Ya llegó el pollo."),
        ("B", "Bueno, este, órale, nos vemos."),
        ("A", "Mañana temprano."),
    ]


def test_palabras_sin_pareja_que_cierran_su_oracion_se_quedan_con_la_anterior() -> None:
    phrases = [Segment("A", 0.0, 1.0, "ya llegó el pollo"), Segment("B", 1.2, 2.0, "órale pues")]

    # «¿Me oyes?» cierra su oración antes del turno de B: no hay nada que diga
    # que es de B, y se queda donde estaba (con la frase anterior).
    closed = merge_hybrid(
        phrases, words("Ya", "llegó", "el", "pollo.", "¿Me", "oyes?", "Órale", "pues.")
    )
    # Sin ningún fin de oración en medio, todo sigue a la frase anterior.
    open_ = merge_hybrid(phrases, words("Ya", "llegó", "el", "pollo", "y", "eso", "órale", "pues."))
    # Entre dos frases de la misma voz da igual: también a la anterior.
    same = merge_hybrid(
        [Segment("A", 0.0, 1.0, "ya llegó el pollo"), Segment("A", 1.2, 2.0, "órale pues")],
        words("Ya", "llegó", "el", "pollo.", "Bueno,", "órale", "pues."),
    )

    assert texts(closed) == [("A", "Ya llegó el pollo. ¿Me oyes?"), ("B", "Órale pues.")]
    assert texts(open_) == [("A", "Ya llegó el pollo y eso"), ("B", "órale pues.")]
    assert texts(same) == [("A", "Ya llegó el pollo. Bueno,"), ("A", "órale pues.")]


def test_tramo_que_falta_en_el_texto_se_conserva_del_diarize() -> None:
    result = merge_hybrid(PHRASES, words("Ya", "llegó", "el", "pollo.", "Órale", "pues."))

    assert texts(result) == [
        ("A", "Ya llegó el pollo."),
        ("B", "Órale pues."),
        ("A", "mañana temprano en la bodega"),
    ]
    assert result.orphan_words == 5


def test_frase_saltada_junto_a_un_reemplazo_se_conserva_en_su_lugar() -> None:
    # El texto se saltó la frase de B y además escribió «Ándale» donde el
    # diarize oyó «Órale»: el diff da un solo «replace» de 10 contra 1.
    phrases = [
        Segment("A", 0.0, 1.0, "Ya llegó el pollo."),
        Segment("B", 1.2, 4.0, "Llegaron diez kilos a la bodega de la colonia Industrial."),
        Segment("A", 4.5, 6.0, "Órale, nos vemos a las seis."),
    ]
    text = words("Ya", "llegó", "el", "pollo.", "Ándale,", "nos", "vemos", "a", "las", "seis.")

    result = merge_hybrid(phrases, text)

    assert texts(result) == [
        ("A", "Ya llegó el pollo."),
        ("B", "Llegaron diez kilos a la bodega de la colonia Industrial."),
        ("A", "Ándale, nos vemos a las seis."),
    ]
    assert result.orphan_words == 10
    assert result.matched_ratio == pytest.approx(10 / 20)
    # Una palabra del texto que no se parece a ninguna del tramo se reparte
    # como una inserción, y el tramo entero queda del diarize. Va después de
    # que A cerró su oración y antes del turno de B: es de B (bordes de
    # turno, 14/12/2026; antes se quedaba al final del renglón de A).
    longer = [*phrases[:2], Segment("A", 4.5, 6.0, "Órale, nos vemos a las seis en la bodega.")]
    unlike = merge_hybrid(
        longer, [*text[:4], TextWord("qqq"), *text[5:-1], *words("seis", "en", "la", "bodega.")]
    )
    assert texts(unlike) == [
        ("A", "Ya llegó el pollo."),
        ("B", "qqq Llegaron diez kilos a la bodega de la colonia Industrial."),
        ("A", "Órale, nos vemos a las seis en la bodega."),
    ]
    assert unlike.orphan_words == 11


def test_borrado_corto_se_descarta() -> None:
    result = merge_hybrid(
        PHRASES,
        words("Ya", "llegó", "el", "pollo.", "Mañana", "temprano", "en", "la", "bodega."),
    )

    # «órale pues» (2 palabras) no está en el texto: el texto decidió que no se dijo.
    assert texts(result) == [("A", "Ya llegó el pollo."), ("A", "Mañana temprano en la bodega.")]
    assert result.orphan_words == 0


def test_textos_distintos_usan_solo_el_diarize() -> None:
    result = merge_hybrid(PHRASES, words("nada", "que", "ver", "con", "esto"))

    assert result.segments == tuple(PHRASES)
    assert result.matched_ratio < 0.5
    assert result.orphan_words == 0


def test_sin_diarize_queda_un_segmento_a() -> None:
    result = merge_hybrid([], [TextWord("Ya"), TextWord("llegó", 0.25)])

    assert result.segments == (Segment("A", 0.0, 0.0, "Ya llegó", (Doubt(3, 8, 0.25),)),)
    assert merge_hybrid([Segment("A", 0, 0, "  ")], words("hola")).segments[0].text == "hola"


def test_todo_vacio_es_sin_voz() -> None:
    assert merge_hybrid([], []) == HybridResult((), 0.0, 0)
    # Sin texto, el diarize tal cual.
    assert merge_hybrid(PHRASES, []) == HybridResult(tuple(PHRASES), 0.0, 0)


def test_la_puntuacion_suelta_no_empata_con_todo() -> None:
    result = merge_hybrid(
        [Segment("A", 0, 1, "hola"), Segment("B", 1, 2, "— adiós")], words("hola", "…", "adiós")
    )

    assert texts(result) == [("A", "hola"), ("B", "… adiós")]


def test_dudas_con_letras_correctas_y_acentos() -> None:
    transcript = "Ya llegó el señor. Órale."
    tokens = [
        ("Ya", -0.01),
        (" lleg", -0.02),
        ("ó", -1.5),
        (" el", -0.01),
        (" se", -0.9),
        ("ñor", -0.1),
        (".", -0.01),
        (" Ór", -0.01),
        ("ale", -0.01),
        (".", -0.01),
    ]
    phrases = [Segment("A", 0, 1, "ya llego el señor"), Segment("B", 1, 2, "orale")]

    result = merge_hybrid(phrases, text_words(transcript, tokens))

    first, second = result.segments
    assert first.text == "Ya llegó el señor."
    assert [(first.text[d.start : d.end], round(d.probability, 3)) for d in first.doubts] == [
        ("llegó", round(math.exp(-1.5), 3)),
        ("señor.", round(math.exp(-0.9), 3)),
    ]
    assert (first.doubts[0].start, first.doubts[0].end) == (3, 8)
    assert second.doubts == ()


# --- merge_turns -------------------------------------------------------------------


def test_turnos_juntan_frases_del_mismo_hablante_y_recorren_dudas() -> None:
    turns = merge_turns(
        [
            Segment("A", 0.0, 1.0, "Mire,"),
            Segment("A", 1.5, 3.0, "señora, son cinco mil", (Doubt(0, 7, 0.3),)),
            Segment("B", 3.2, 4.0, "No."),
        ]
    )

    assert turns == (
        Segment("A", 0.0, 3.0, "Mire, señora, son cinco mil", (Doubt(6, 13, 0.3),)),
        Segment("B", 3.2, 4.0, "No."),
    )
    assert turns[0].text[6:13] == "señora,"


def test_turnos_no_juntan_con_pausa_larga_ni_mas_de_30_s() -> None:
    long_pause = [Segment("A", 0, 1, "uno"), Segment("A", 2.6, 3, "dos")]
    too_long = [Segment("A", 0, 20, "uno"), Segment("A", 20.5, 31, "dos")]

    assert merge_turns(long_pause) == tuple(long_pause)
    assert merge_turns(too_long) == tuple(too_long)
    assert merge_turns(too_long, max_seconds=40)[0].text == "uno dos"
    assert merge_turns([]) == ()


# --- reunite_sentences ---------------------------------------------------------------
# Frases inventadas con el patrón que el juez vio en 16 de 17 llamadas reales
# (14/12/2026): una oración partida entre dos renglones de letras distintas.


def lines(result: tuple[Segment, ...]) -> list[tuple[str, str]]:
    return [(s.speaker, s.text) for s in result]


def test_pregunta_partida_entre_dos_letras_se_queda_con_quien_pregunta() -> None:
    # «¿Ya lo» / «firmaste?»: el diarize reconoció la voz de A tarde. La
    # pregunta entera es de A (B contesta después), y el cambio de voz se
    # recorre a donde empieza la pregunta.
    result = reunite_sentences(
        [
            Segment("B", 0.0, 2.0, "Te paso el contrato. ¿Ya lo"),
            Segment("A", 2.4, 2.9, "firmaste?"),
            Segment("B", 3.1, 5.0, "No, mañana lo firmo."),
        ]
    )

    assert lines(result) == [
        ("B", "Te paso el contrato."),
        ("A", "¿Ya lo firmaste?"),
        ("B", "No, mañana lo firmo."),
    ]
    # Los tiempos de cada renglón no cambian.
    assert [(s.start, s.end) for s in result] == [(0.0, 2.0), (2.4, 2.9), (3.1, 5.0)]


def test_pedazo_de_otra_letra_en_medio_de_una_oracion_larga_vuelve_a_ella() -> None:
    # La oración de B venía de antes (más de 2 palabras sin cerrar): el
    # pedazo «venir.» de A es su final y A desaparece de ahí.
    result = reunite_sentences(
        [
            Segment("B", 0.0, 2.0, "Le avisé que no podía"),
            Segment("A", 2.4, 2.9, "venir."),
            Segment("B", 3.1, 5.0, "Y luego me colgó."),
        ]
    )

    assert lines(result) == [("B", "Le avisé que no podía venir."), ("B", "Y luego me colgó.")]
    # El renglón crece hasta donde terminaba el pedazo, y merge_turns los
    # junta después, como a cualquier turno.
    assert (result[0].start, result[0].end) == (0.0, 2.9)
    assert lines(merge_turns(result)) == [("B", "Le avisé que no podía venir. Y luego me colgó.")]
    # Con más de 2 palabras en el principio del segundo renglón, tampoco.
    long_head = [
        Segment("B", 0.0, 2.0, "Le avisé que no podía"),
        Segment("A", 2.4, 4.0, "venir a la casa."),
    ]
    assert reunite_sentences(long_head) == tuple(long_head)


def test_pedazo_de_otra_letra_dentro_de_una_oracion_de_la_misma_voz_vuelve_a_ella() -> None:
    # La oración empieza y termina en B y el pedazo de A no cierra nada: es
    # de B, aunque el final de B antes del pedazo sea corto (no se recorre a A).
    result = reunite_sentences(
        [
            Segment("B", 0.0, 2.0, "Ya salió. Mañana"),
            Segment("A", 2.2, 2.8, "a las"),
            Segment("B", 3.0, 4.0, "diez."),
        ]
    )

    assert lines(result) == [("B", "Ya salió. Mañana a las diez.")]
    assert (result[0].start, result[0].end) == (0.0, 4.0)
    # Con 3 palabras o más el texto no basta para decidir de quién es el
    # pedazo: no se mueve nada, ni las orillas de B hacia él.
    longer = [
        Segment("B", 0.0, 2.0, "Ya salió. Mañana"),
        Segment("A", 2.2, 3.0, "a las diez"),
        Segment("B", 3.1, 4.0, "en punto."),
    ]
    assert reunite_sentences(longer) == tuple(longer)
    # Una respuesta corta en medio tampoco se mueve.
    reply = [
        Segment("B", 0.0, 2.0, "Te digo que"),
        Segment("A", 2.2, 2.5, "sí"),
        Segment("B", 2.7, 4.0, "mañana llega."),
    ]
    assert reunite_sentences(reply) == tuple(reply)


def test_inicio_del_turno_pegado_al_anterior_pasa_al_siguiente() -> None:
    # «Como la» / «oficina está…»: el principio del turno de B se quedó
    # al final del renglón de A.
    result = reunite_sentences(
        [
            Segment("A", 0.0, 3.0, "Mándalo por paquetería. Como la"),
            Segment("B", 3.0, 6.0, "oficina está cerrada."),
        ]
    )

    assert lines(result) == [
        ("A", "Mándalo por paquetería."),
        ("B", "Como la oficina está cerrada."),
    ]
    assert [(s.start, s.end) for s in result] == [(0.0, 3.0), (3.0, 6.0)]


def test_renglon_que_solo_era_el_inicio_del_siguiente_desaparece() -> None:
    result = reunite_sentences(
        [
            Segment("A", 0.0, 2.0, "¿Ya cenaste?"),
            Segment("B", 2.2, 2.5, "Pues"),
            Segment("A", 2.6, 5.0, "todavía estoy cocinando."),
        ]
    )

    # «Pues» (B) empieza la oración de A: B ya no habla (las letras se
    # vuelven a nombrar después, en el motor).
    assert lines(result) == [("A", "¿Ya cenaste?"), ("A", "Pues todavía estoy cocinando.")]
    assert result[1].start == 2.2


def test_misma_letra_partida_por_una_pausa_se_junta() -> None:
    # «Listo. ¿Cuándo» / «regresas?» (misma letra, 2 s de pausa: merge_turns no
    # los junta).
    turns = merge_turns(
        [Segment("A", 15.8, 16.7, "Listo. ¿Cuándo"), Segment("A", 18.6, 18.9, "regresas?")]
    )

    assert len(turns) == 2
    assert lines(reunite_sentences(turns)) == [("A", "Listo. ¿Cuándo regresas?")]
    # Sin pasar del tope de un turno.
    too_long = [Segment("A", 0.0, 20.0, "Le decía que"), Segment("A", 25.0, 40.0, "mañana sí.")]
    assert reunite_sentences(too_long) == tuple(too_long)


def test_interjeccion_de_la_otra_voz_no_se_mueve() -> None:
    # «Sí.» y «Bueno,» empiezan con mayúscula o el renglón anterior cierra su
    # oración: son de quien las dijo.
    turns = [
        Segment("A", 0.0, 2.0, "¿Ya te depositaron?"),
        Segment("B", 2.2, 2.5, "Sí."),
        Segment("A", 2.7, 4.0, "Bueno, me avisas"),
        Segment("B", 4.2, 5.0, "Bueno."),
        Segment("A", 5.2, 6.0, "luego te marco."),
    ]

    assert reunite_sentences(turns) == tuple(turns)


def test_un_renglon_que_solo_es_una_respuesta_corta_no_se_vacia() -> None:
    # «Sí,» contesta la pregunta de B aunque el texto lo una con «no, la verdad…».
    answered = [
        Segment("B", 0.0, 2.0, "¿Te gustó la película o no,"),
        Segment("A", 2.1, 2.4, "Sí,"),
        Segment("B", 2.5, 4.0, "no, la verdad estuvo larga."),
    ]
    # Ni una respuesta de la otra voz se mete en una oración larga.
    replied = [Segment("B", 0.0, 2.0, "Le avisé que no podía"), Segment("A", 2.1, 2.4, "no.")]

    assert reunite_sentences(answered) == tuple(answered)
    assert reunite_sentences(replied) == tuple(replied)
    # «No,» se queda y el pedazo que lo sigue va con él: B, A, B (una frase de
    # quien llama partida en tres renglones) vuelve a ser un renglón de B.
    split = [
        Segment("B", 0.0, 0.4, "No,"),
        Segment("A", 0.4, 1.0, "pues"),
        Segment("B", 1.2, 4.0, "mejor lo dejamos para el lunes."),
    ]
    assert lines(reunite_sentences(split)) == [("B", "No, pues mejor lo dejamos para el lunes.")]


def test_una_respuesta_corta_tampoco_vacia_el_renglon_de_la_otra_voz() -> None:
    # La protección va en los dos sentidos: si el «Sí,» no se mueve porque el
    # texto no es confiable después de él, ese mismo texto tampoco basta para
    # quitarle a la otra voz su renglón entero (antes quedaba «Sí, buenos
    # días. Buenos días. ¿Quién habla?» en B y A perdía su saludo).
    greeting = [
        Segment("A", 0.0, 0.8, "¿Bueno?"),
        Segment("B", 1.1, 1.4, "Sí,"),
        Segment("A", 1.6, 2.3, "buenos días."),
        Segment("B", 2.5, 4.0, "Buenos días. ¿Quién habla?"),
    ]
    # El diarize puso el «Sí,» en la letra equivocada: la otra conserva su pregunta.
    asked = [
        Segment("A", 0.0, 0.8, "Le marco por lo del pedido."),
        Segment("B", 1.0, 1.3, "Sí,"),
        Segment("C", 1.4, 2.05, "¿quién habla?"),
    ]

    assert reunite_sentences(greeting) == tuple(greeting)
    assert lines(merge_turns(reunite_sentences(greeting))) == lines(tuple(greeting))
    assert reunite_sentences(asked) == tuple(asked)


def test_solo_se_mueven_pedazos_de_hasta_dos_palabras() -> None:
    turns = [
        Segment("A", 0.0, 3.0, "Te dije que mañana en la tarde"),
        Segment("B", 3.2, 6.0, "pasaba por el dinero a la casa."),
    ]

    assert reunite_sentences(turns) == tuple(turns)
    # Con un tope más alto sí se mueve (el final del primero, que se vacía).
    moved = reunite_sentences(turns, max_words=7)
    assert lines(moved) == [("B", "Te dije que mañana en la tarde pasaba por el dinero a la casa.")]
    assert (moved[0].start, moved[0].end) == (0.0, 6.0)


def test_puntos_suspensivos_seguidos_de_minuscula_no_cierran_la_oracion() -> None:
    turns = [
        Segment("A", 0.0, 3.0, "Me quedé pensando… le"),
        Segment("B", 3.2, 6.0, "dije a tu hermano que no."),
    ]
    closed = [
        Segment("A", 0.0, 3.0, "Me quedé pensando… Le"),
        Segment("B", 3.2, 6.0, "dije que no."),
    ]

    # «pensando… le» sigue la misma oración: el pedazo es «Me quedé pensando…
    # le» (4 palabras) y «dije…» (6): ninguno se mueve.
    assert reunite_sentences(turns) == tuple(turns)
    # «pensando… Le» sí cierra: «Le» pasa a B.
    assert lines(reunite_sentences(closed)) == [
        ("A", "Me quedé pensando…"),
        ("B", "Le dije que no."),
    ]


def test_signo_de_pregunta_abre_oracion_salvo_despues_de_una_coma() -> None:
    opened = [Segment("A", 0.0, 2.0, "Ya llegó todo ¿y"), Segment("B", 2.2, 4.0, "cuándo pagas?")]
    after_comma = [
        Segment("A", 0.0, 2.0, "Ya llegó todo, ¿y"),
        Segment("B", 2.2, 4.0, "cuándo pagas?"),
    ]

    # «¿y» empieza otra oración: pasa con su pregunta a B.
    assert lines(reunite_sentences(opened)) == [("A", "Ya llegó todo"), ("B", "¿y cuándo pagas?")]
    # Después de la coma es la misma oración de A, que venía de antes.
    assert lines(reunite_sentences(after_comma)) == [("A", "Ya llegó todo, ¿y cuándo pagas?")]


def test_renglon_que_empieza_con_cifra_no_sigue_la_oracion() -> None:
    # Sin letra al principio no se sabe si sigue la oración: no se mueve.
    turns = [Segment("A", 0.0, 2.0, "Me debes"), Segment("B", 2.2, 4.0, "500 pesos.")]

    assert reunite_sentences(turns) == tuple(turns)


def test_las_dudas_se_mueven_con_su_palabra() -> None:
    result = reunite_sentences(
        [
            Segment("B", 0.0, 2.0, "Ya voy. ¿Ya lo", (Doubt(0, 2, 0.4), Doubt(12, 14, 0.3))),
            Segment("A", 2.4, 2.9, "firmaste?", (Doubt(0, 9, 0.2),)),
            Segment("A", 3.0, 6.0, "Sí. Y le", (Doubt(4, 5, 0.45),)),
            Segment("B", 6.1, 7.0, "marco al rato.", (Doubt(9, 14, 0.1),)),
        ]
    )

    assert lines(result) == [
        ("B", "Ya voy."),
        ("A", "¿Ya lo firmaste?"),
        ("A", "Sí."),
        ("B", "Y le marco al rato."),
    ]
    for segment in result:
        assert [segment.text[d.start : d.end] for d in segment.doubts] == {
            "Ya voy.": ["Ya"],
            "¿Ya lo firmaste?": ["lo", "firmaste?"],
            "Sí.": [],
            "Y le marco al rato.": ["Y", "rato."],
        }[segment.text]
    # Y al revés: el principio del segundo renglón con su duda al primero.
    back = reunite_sentences(
        [
            Segment("B", 0.0, 2.0, "Le avisé que no podía", (Doubt(3, 8, 0.4),)),
            Segment("A", 2.4, 4.0, "venir. Ya sabes.", (Doubt(0, 6, 0.3), Doubt(10, 16, 0.2))),
        ]
    )
    assert lines(back) == [("B", "Le avisé que no podía venir."), ("A", "Ya sabes.")]
    assert [[s.text[d.start : d.end] for d in s.doubts] for s in back] == [
        ["avisé", "venir."],
        ["sabes."],
    ]


def test_reunir_sin_renglones_o_con_uno() -> None:
    assert reunite_sentences([]) == ()
    one = [Segment("A", 0, 1, "hola")]
    assert reunite_sentences(one) == tuple(one)


# --- medidas -----------------------------------------------------------------------


def test_atribucion_con_mejor_mapeo_de_letras() -> None:
    reference = [("A", "ya llegó el pollo"), ("B", "órale pues")]
    # El motor llamó «B» a quien el guion llama «A», y se equivocó en una palabra.
    segments = [Segment("B", 0, 1, "Ya llegó el"), Segment("A", 1, 2, "pollo, órale pues")]

    assert speaker_attribution(reference, segments) == pytest.approx(5 / 6)


def test_atribucion_con_tres_hablantes() -> None:
    reference = [("A", "uno dos"), ("B", "tres cuatro"), ("C", "cinco seis")]
    segments = [
        Segment("C", 0, 1, "uno dos"),
        Segment("A", 1, 2, "tres cuatro"),
        Segment("B", 2, 3, "cinco seis"),
    ]

    assert speaker_attribution(reference, segments) == 1.0
    # Una etiqueta de sobra en el motor no le quita aciertos a las demás.
    assert speaker_attribution(reference, [*segments, Segment("D", 3, 4, "siete")]) == 1.0


def test_atribucion_con_muchas_etiquetas_asigna_la_pareja_mas_frecuente() -> None:
    labels = "ABCDEFGH"
    reference = [(label, f"palabra{n} otra{n}") for n, label in enumerate(labels)]
    segments = [
        Segment(labels[(n + 1) % len(labels)], n, n + 1, text)
        for n, (_, text) in enumerate(reference)
    ]

    assert speaker_attribution(reference, segments) == 1.0
    # La última frase partida en dos etiquetas: solo una se queda con «H».
    split = [*segments[:-1], Segment("A", 7, 7.5, "palabra7"), Segment("Z", 7.5, 8, "otra7")]
    assert speaker_attribution(reference, split) == 15 / 16


def test_atribucion_sin_palabras_es_cero() -> None:
    assert speaker_attribution([], [Segment("A", 0, 1, "hola")]) == 0.0
    assert speaker_attribution([("A", "¿?")], []) == 0.0
    assert speaker_attribution([("A", "hola")], []) == 0.0


def test_tiempo_de_habla_por_hablante() -> None:
    shares = speaking_shares(
        [Segment("A", 0, 3, "uno"), Segment("B", 3, 4, "dos"), Segment("A", 4, 4, "tres")]
    )

    assert shares == {"A": pytest.approx(0.75), "B": pytest.approx(0.25)}
    assert speaking_shares([]) == {}
    assert speaking_shares([Segment("A", 2, 2, "nada")]) == {}
