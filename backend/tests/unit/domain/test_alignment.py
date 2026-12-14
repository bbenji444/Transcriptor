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
    merge_hybrid,
    merge_turns,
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
    assert text_words("Ya llegó", [("Ya", -0.1), (" llego", -0.2)]) == words("Ya", "llegó")
    assert text_words("") == []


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
    # Una palabra del texto que no se parece a ninguna del tramo va con la
    # frase anterior, como una inserción, y el tramo entero queda del diarize.
    longer = [*phrases[:2], Segment("A", 4.5, 6.0, "Órale, nos vemos a las seis en la bodega.")]
    unlike = merge_hybrid(
        longer, [*text[:4], TextWord("qqq"), *text[5:-1], *words("seis", "en", "la", "bodega.")]
    )
    assert texts(unlike) == [
        ("A", "Ya llegó el pollo. qqq"),
        ("B", "Llegaron diez kilos a la bodega de la colonia Industrial."),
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
