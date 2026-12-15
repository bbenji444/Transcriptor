"""El diccionario y el análisis (``app.domain.dictionary`` y ``app.domain.analysis``, F4).

- lo que escribe la persona se limpia y se revisa (nombre, color, palabra,
  significado, tipo);
- las palabras se encuentran sin mayúsculas ni acentos, con plurales
  simples, con el artículo de entrada flexible (opcional ante dos
  palabras o más; ante una sola, cambia por otro determinante o una
  palabra de cantidad, y solo desaparece si la palabra no es un color ni
  el verbo de «lo …» y se dice en el número de la clave) y sin encimarse;
- el nivel de interés sigue la fórmula de ``analysis.py``.
"""

from datetime import UTC, datetime

import pytest

from app.domain.analysis import (
    Finding,
    InterestLabel,
    find_keywords,
    interest,
    label_for,
    stem,
    tokenize,
)
from app.domain.dictionary import (
    MAX_MEANING_CHARS,
    MAX_TERM_CHARS,
    MAX_TOPIC_NAME_CHARS,
    DictionaryValidationError,
    Keyword,
    KeywordDraft,
    KeywordKind,
    Topic,
    TopicDraft,
    normalized_term,
)
from app.domain.transcription import Segment

NARCO, ARMAS = 1, 2
NOW = datetime(2026, 12, 9, tzinfo=UTC)


def _kw(keyword_id: int, topic_id: int, term: str, meaning: str = "") -> Keyword:
    return Keyword(
        keyword_id,
        topic_id,
        None,
        term,
        normalized_term(term),
        meaning,
        KeywordKind.CODE,
        "Sistema",
        NOW,
    )


KEYWORDS = [
    _kw(1, NARCO, "el pollo", "Cocaína"),
    _kw(2, NARCO, "kilos"),
    _kw(3, NARCO, "diez kilos", "Cantidad de droga"),
    _kw(4, NARCO, "el patrón", "Jefe"),
    _kw(5, ARMAS, "fierro", "Arma"),
    _kw(6, ARMAS, "cargadores"),
    _kw(7, ARMAS, "cuerno de chivo"),
]


def _segments(*texts: str) -> list[Segment]:
    return [Segment("A" if i % 2 == 0 else "B", i * 5, i * 5 + 4, t) for i, t in enumerate(texts)]


# --- Lo que escribe la persona ---------------------------------------------------------


def test_el_tema_se_limpia_y_revisa() -> None:
    assert TopicDraft.validated("  Robo   de  autos ", "amber") == TopicDraft(
        "Robo de autos", "amber"
    )


@pytest.mark.parametrize(
    ("name", "color", "field"),
    [
        ("   ", "cyan", "name"),
        ("x" * (MAX_TOPIC_NAME_CHARS + 1), "cyan", "name"),
        ("Robo", "pink", "color"),
    ],
)
def test_tema_invalido(name: str, color: str, field: str) -> None:
    with pytest.raises(DictionaryValidationError) as caught:
        TopicDraft.validated(name, color)
    assert caught.value.details == {"field": field}


def test_la_palabra_se_limpia_y_normaliza() -> None:
    draft = KeywordDraft.validated("  El   POLLO! ", "  Cocaína ", "code")

    assert (draft.term, draft.normalized, draft.meaning, draft.kind) == (
        "El POLLO!",
        "el pollo",
        "Cocaína",
        KeywordKind.CODE,
    )


@pytest.mark.parametrize(
    ("term", "meaning", "kind", "field"),
    [
        ("¡¿?!", "", "code", "term"),
        ("x" * (MAX_TERM_CHARS + 1), "", "word", "term"),
        ("uno dos tres cuatro cinco seis siete ocho nueve", "", "phrase", "term"),
        ("pollo", "x" * (MAX_MEANING_CHARS + 1), "code", "meaning"),
        ("pollo", "", "otra", "kind"),
    ],
)
def test_palabra_invalida(term: str, meaning: str, kind: str, field: str) -> None:
    with pytest.raises(DictionaryValidationError) as caught:
        KeywordDraft.validated(term, meaning, kind)
    assert caught.value.details == {"field": field}


def test_compartido_es_sin_duenio() -> None:
    topic = Topic(1, "Narcotráfico", "violet", None, "", ())
    mine = Topic(2, "Mío", "cyan", 7, "Ana", ())

    assert (topic.shared, mine.shared, KEYWORDS[0].shared) == (True, False, True)


# --- Tokens y plurales ----------------------------------------------------------------


def test_tokenize_recuerda_la_posicion_en_el_original() -> None:
    text = "¿Llegó el POLLO, güey?"
    tokens = tokenize(text)

    assert [t.word for t in tokens] == ["llego", "el", "pollo", "guey"]
    assert [text[t.start : t.end] for t in tokens] == ["Llegó", "el", "POLLO", "güey"]


def test_tokenize_con_acentos_descompuestos_y_enie() -> None:
    # «Llegó» escrito como «o» + acento suelto (NFD), como lo dejan algunos motores.
    text = "Llegó el niño"

    assert [(t.word, text[t.start : t.end]) for t in tokenize(text)] == [
        ("llego", "Llegó"),
        ("el", "el"),
        ("niño", "niño"),
    ]


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("kilos", "kilo"),
        ("cargadores", "cargador"),
        ("cuotas", "cuota"),
        ("fierros", "fierro"),
        ("tres", "tres"),
        ("es", "es"),
        ("mes", "mes"),
        ("pollo", "pollo"),
    ],
)
def test_plural_simple(word: str, expected: str) -> None:
    assert stem(word) == expected


# --- Búsqueda ---------------------------------------------------------------------------


def test_encuentra_sin_mayusculas_ni_acentos_y_marca_las_letras() -> None:
    segments = _segments("¿Ya llegó EL POLLO?", "Lo manda el PATRON.")

    findings = find_keywords(segments, KEYWORDS)

    assert [
        (f.segment, segments[f.segment].text[f.start : f.end], f.keyword_id) for f in findings
    ] == [
        (0, "EL POLLO", 1),
        (1, "el PATRON", 4),
    ]
    assert findings[0].seconds == 0
    assert findings[1].seconds == 5
    assert findings[0].meaning == "Cocaína"


def test_el_articulo_de_entrada_es_opcional() -> None:
    findings = find_keywords(_segments("Ya llegó lo del pollo"), KEYWORDS)

    assert [(f.term, f.keyword_id) for f in findings] == [("el pollo", 1)]


# Claves de artículo más una palabra, como «los verdes» del diccionario de
# inicio: sin artículo, la palabra sola suele ser un adjetivo de lo que va
# antes (falsa alarma vista el 14/12/2026; el texto es inventado).
ARTICLE_KEYWORDS = [
    _kw(11, NARCO, "los verdes", "Militares"),
    _kw(12, NARCO, "la blanca", "Cocaína"),
    _kw(13, NARCO, "lo levantamos", "Lo secuestramos"),
    _kw(14, ARMAS, "el cuerno de chivo", "Fusil"),
    _kw(15, ARMAS, "fierro", "Arma"),
]


@pytest.mark.parametrize(
    "text",
    [
        "Es la muchacha de los ojos verdes",
        "Se fue en la camioneta blanca",
        "Ya levantamos la cosecha",
    ],
)
def test_sin_su_articulo_una_sola_palabra_no_es_la_clave(text: str) -> None:
    assert find_keywords(_segments(text), ARTICLE_KEYWORDS) == []


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Ahí vienen los verdes", "los verdes"),
        ("Cuidado con esos verdes", "verdes"),
        ("Pásame la de las verdes", "verdes"),
        ("Le hablé al de la blanca", "la blanca"),
        ("Esa blanca está cortada", "blanca"),
        ("Ya los levantamos", "levantamos"),
        ("Traigo un cuerno de chivo", "cuerno de chivo"),
        ("Traigo cuerno de chivo", "cuerno de chivo"),
        ("Guarda el FIERRO", "FIERRO"),
        ("Fierros no hay", "Fierros"),
    ],
)
def test_el_articulo_cambia_por_otro_determinante_pero_no_desaparece(text: str, said: str) -> None:
    findings = find_keywords(_segments(text), ARTICLE_KEYWORDS)

    assert [text[f.start : f.end] for f in findings] == [said]


# Las claves de inicio con artículo y una palabra que no es un color
# (revisión del 15/12/2026): pedir determinante a todas dejaba de marcar
# usos comunes, con la palabra después de un verbo, una preposición, una
# palabra de cantidad o al llamar a alguien. Las frases son inventadas.
NOUN_KEYWORDS = [
    _kw(21, NARCO, "el rescate", "Pago por soltar a la víctima"),
    _kw(22, NARCO, "la plaza", "Territorio de venta"),
    _kw(23, NARCO, "la cuota", "Pago de la extorsión"),
    _kw(24, NARCO, "la merca", "Droga para vender"),
    _kw(25, NARCO, "el patrón", "Jefe del grupo"),
    _kw(26, ARMAS, "el parque", "Munición"),
    _kw(27, NARCO, "el perico", "Cocaína"),
    _kw(28, NARCO, "el pollo", "Cocaína"),
    _kw(29, NARCO, "los verdes", "Militares"),
]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Piden dos millones de rescate", "rescate"),
        ("Ya pidieron rescate", "rescate"),
        ("Es el nuevo jefe de plaza", "plaza"),
        ("Hay que pagar cuota cada semana", "cuota"),
        ("Cobran cuota a todos", "cuota"),
        ("Traigo pura merca", "merca"),
        ("Quiero merca", "merca"),
        ("Sí, patrón, ahorita voy", "patrón"),
        ("Oiga patrón", "patrón"),
        ("Patrón, ya llegué", "Patrón"),
        ("Nos quedamos sin parque", "parque"),
        ("Mándame más perico", "perico"),
        ("¿Tienes perico?", "perico"),
        ("Cuota pagada", "Cuota"),
        ("Ya llegaron los paquetes y las cuotas", "cuotas"),
        ("Hay puros verdes en la caseta", "verdes"),
        ("Andan muchos verdes", "verdes"),
        ("Vi dos verdes en la esquina", "verdes"),
        ("Vi 2 verdes en la esquina", "verdes"),
    ],
)
def test_sin_su_articulo_un_sustantivo_cuenta_solo_y_un_color_tras_una_cantidad(
    text: str, said: str
) -> None:
    findings = find_keywords(_segments(text), NOUN_KEYWORDS)

    assert [text[f.start : f.end] for f in findings] == [said]


@pytest.mark.parametrize(
    "text",
    [
        # Sin artículo, el plural de una clave en singular es otra cosa: los
        # migrantes de un cruce (guion 08), no «el pollo» de una bodega.
        "Ah, sí. ¿Cuántos pollos son esta vez?",
        "Hay parques y plazas en la colonia",
        # Un color sigue siendo un color después de otra palabra.
        "Iba vestido de verde",
        "Ya están más verdes",
        "Quedó todo verde",
    ],
)
def test_sin_su_articulo_no_cuenta_otro_numero_ni_un_color_suelto(text: str) -> None:
    assert find_keywords(_segments(text), NOUN_KEYWORDS) == []


def test_la_regla_del_articulo_respeta_los_acentos() -> None:
    segments = _segments("Le avisé al PATRÓN", "Su patron no sabe", "Pregúntale al patrón")

    findings = find_keywords(segments, KEYWORDS)

    assert [(f.segment, f.keyword_id) for f in findings] == [(0, 4), (1, 4), (2, 4)]


def test_plurales_y_frases() -> None:
    findings = find_keywords(
        _segments("Traigo dos cuernos de chivo, tres fierros y los cargadores"), KEYWORDS
    )

    assert [f.keyword_id for f in findings] == [7, 5, 6]


def test_gana_la_mas_larga_y_no_se_enciman() -> None:
    findings = find_keywords(_segments("Llegaron diez kilos y otros kilos"), KEYWORDS)

    assert [f.keyword_id for f in findings] == [3, 2]


def test_no_marca_pedazos_de_palabras() -> None:
    assert find_keywords(_segments("El pollito y los kilómetros"), KEYWORDS) == []


def test_sin_palabras_no_hay_hallazgos() -> None:
    assert find_keywords(_segments("Hola"), []) == []


# --- Nivel de interés -------------------------------------------------------------------


def _finding(keyword_id: int, topic_id: int) -> Finding:
    return Finding(0, 0, 1, 0, keyword_id, topic_id, "x", "")


@pytest.mark.parametrize(
    ("level", "label"),
    [
        (0, InterestLabel.NONE),
        (1, InterestLabel.LOW),
        (39, InterestLabel.LOW),
        (40, InterestLabel.MEDIUM),
        (69, InterestLabel.MEDIUM),
        (70, InterestLabel.HIGH),
        (100, InterestLabel.HIGH),
    ],
)
def test_etiqueta(level: int, label: InterestLabel) -> None:
    assert label_for(level) == label


def test_sin_hallazgos_es_ninguno() -> None:
    result = interest([])
    assert (result.level, result.label, result.topics) == (0, InterestLabel.NONE, ())


def test_el_nivel_crece_con_claves_distintas_mas_que_con_repeticiones() -> None:
    one = interest([_finding(1, NARCO)])
    repeated = interest([_finding(1, NARCO), _finding(1, NARCO)])
    two = interest([_finding(1, NARCO), _finding(2, NARCO)])
    four = interest([_finding(k, NARCO) for k in (1, 2, 3, 4)])

    assert (one.level, repeated.level, two.level, four.level) == (39, 53, 63, 86)
    assert (one.label, two.label, four.label) == (
        InterestLabel.LOW,
        InterestLabel.MEDIUM,
        InterestLabel.HIGH,
    )


def test_cada_tema_extra_suma_y_el_total_no_pasa_de_100() -> None:
    result = interest([_finding(1, NARCO), _finding(2, NARCO), _finding(5, ARMAS)])
    many = interest([_finding(k, t) for t in range(1, 9) for k in range(t * 10, t * 10 + 6)])

    assert [(t.topic_id, t.hits, t.distinct, t.score) for t in result.topics] == [
        (NARCO, 2, 2, 63),
        (ARMAS, 1, 1, 39),
    ]
    assert result.level == 68
    assert many.level == 100
