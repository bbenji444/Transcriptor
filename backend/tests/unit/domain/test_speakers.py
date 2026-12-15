"""Voces dudosas (F7, 14/12/2026): letras del diarize que hablan muy poco.

- cuáles se marcan (``doubtful_speakers``);
- el suavizado (``smooth_doubtful``): un pedazo corto de una voz dudosa entre
  dos renglones de otra toma la letra de esa otra; una voz principal no se
  toca.

Todo con segmentos sintéticos: los tiempos imitan la forma de las llamadas
medidas, y el texto son palabras de relleno (nunca el de una llamada real).
"""

from app.domain.alignment import merge_turns
from app.domain.speakers import Smoothing, doubtful_speakers, smooth_doubtful
from app.domain.transcription import Segment

_FILLER = ("uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez")


def line(speaker: str, start: float, end: float, words: int) -> Segment:
    """Un renglón con ``words`` palabras de relleno."""
    text = " ".join(_FILLER[i % len(_FILLER)] for i in range(words))
    return Segment(speaker, start, end, text)


# Una llamada de 2 personas de un minuto que el diarize partió en 4 letras:
# B es un pedazo de 2 palabras en medio de A, D es el final de C con otra
# letra, y C (la segunda voz) tiene sus 4 turnos.
SHORT_CALL = (
    line("A", 2.0, 4.5, 1),
    line("A", 16.0, 16.5, 1),
    line("B", 16.5, 16.9, 2),
    line("A", 18.5, 19.0, 1),
    line("A", 22.0, 23.5, 3),
    line("C", 24.5, 28.0, 11),
    line("A", 29.0, 37.5, 19),
    line("C", 38.5, 40.0, 6),
    line("A", 40.5, 42.0, 8),
    line("C", 42.5, 44.0, 3),
    line("A", 44.5, 49.5, 13),
    line("C", 51.0, 51.3, 1),
    line("D", 51.7, 57.3, 14),
)


def test_con_dos_letras_ninguna_es_dudosa() -> None:
    # Aunque B diga una sola palabra en toda la llamada.
    segments = (line("A", 0, 30, 60), line("B", 30, 30.4, 1), line("A", 31, 50, 40))

    assert doubtful_speakers(segments) == frozenset()
    assert doubtful_speakers(()) == frozenset()


def test_llamada_corta_partida_en_cuatro_letras_marca_b_y_d() -> None:
    assert doubtful_speakers(SHORT_CALL) == frozenset({"B", "D"})


def test_un_tercero_real_con_5_turnos_y_el_20_por_ciento_no_se_marca() -> None:
    segments = (
        line("A", 0, 10, 20),
        line("B", 10, 16, 12),
        line("C", 16, 18, 4),
        line("A", 18, 28, 20),
        line("C", 28, 30, 4),
        line("B", 30, 36, 12),
        line("C", 36, 38, 4),
        line("A", 38, 43, 10),
        line("C", 43, 45, 4),
        line("B", 45, 48, 6),
        line("C", 48, 50, 4),
    )

    # C no está entre las 2 con más tiempo, pero tiene 5 turnos y el 20 %.
    assert doubtful_speakers(segments) == frozenset()


def test_llamada_de_6_minutos_con_dos_renglones_sueltos_al_inicio_marca_a() -> None:
    # A solo aparece al principio (2 renglones, menos de 2 s); B y C se
    # turnan el resto.
    opening = (line("A", 10.0, 10.5, 1), line("B", 11.0, 18.0, 12), line("A", 19.0, 20.0, 3))
    turns = tuple(
        line("B" if i % 2 else "C", 22.0 + i * 20.0, 40.0 + i * 20.0, 30) for i in range(16)
    )

    assert doubtful_speakers(opening + turns) == frozenset({"A"})


def test_la_tercera_voz_con_mucho_tiempo_pero_dos_renglones_es_dudosa() -> None:
    # Dos renglones bastan, aunque pase del 5 % (como D en la llamada corta).
    segments = (
        line("A", 0, 20, 40),
        line("B", 20, 40, 40),
        line("C", 40, 50, 20),
        line("A", 50, 70, 40),
        line("C", 70, 80, 20),
        line("B", 80, 100, 40),
    )

    assert doubtful_speakers(segments) == frozenset({"C"})


def test_sin_tiempo_de_habla_cuentan_solo_los_renglones() -> None:
    # Renglones de 0 a 0 s: sin tiempo no se puede decir quién habla menos
    # del 5 %; las principales son las de más renglones.
    even = tuple(line(s, 0, 0, 2) for s in "ABCABCABC")
    fewer = tuple(line(s, 0, 0, 2) for s in "ABABCACAC")

    assert doubtful_speakers(even) == frozenset()
    assert doubtful_speakers(fewer) == frozenset({"B"})


# --- suavizado -------------------------------------------------------------------


def test_una_pregunta_partida_en_una_voz_dudosa_queda_en_una_letra() -> None:
    # El diarize partió una pregunta de A en tres pedazos y al de en medio le
    # puso otra letra (C), que no vuelve a hablar en toda la llamada.
    phrases = (
        line("A", 0.0, 6.0, 12),
        line("B", 6.5, 12.0, 11),
        line("A", 12.5, 12.9, 1),
        line("C", 12.9, 13.5, 2),
        line("A", 13.6, 14.0, 1),
        line("B", 14.5, 20.0, 11),
        line("A", 20.5, 26.0, 11),
    )
    assert doubtful_speakers(merge_turns(phrases)) == frozenset({"C"})

    smoothed = smooth_doubtful(phrases).phrases

    assert [p.speaker for p in smoothed] == ["A", "B", "A", "A", "A", "B", "A"]
    # Solo cambia la letra: los tiempos y el texto son los mismos.
    assert [(p.start, p.end, p.text) for p in smoothed] == [
        (p.start, p.end, p.text) for p in phrases
    ]
    # La unión de turnos que ya existe la deja en un solo renglón.
    lines = merge_turns(smoothed)
    assert [(s.speaker, s.text) for s in lines][2] == ("A", "uno uno dos uno")
    assert len(lines) == 5


def test_un_si_de_una_voz_principal_no_cambia() -> None:
    # B contesta con una palabra entre dos renglones de A: es una de las dos
    # voces de la llamada, no una dudosa. C sí es dudosa, pero está entre B y
    # A (no entre dos de la misma letra).
    phrases = (
        line("A", 0.0, 6.0, 12),
        line("B", 6.2, 6.5, 1),
        line("A", 6.7, 12.0, 11),
        line("B", 12.5, 20.0, 15),
        line("C", 20.5, 20.9, 2),
        line("A", 21.0, 26.0, 10),
    )
    assert doubtful_speakers(merge_turns(phrases)) == frozenset({"C"})

    assert smooth_doubtful(phrases) == Smoothing(phrases, 0)


def test_solo_se_suaviza_hasta_1_s_y_2_palabras() -> None:
    def call(middle: Segment) -> tuple[Segment, ...]:
        return (
            line("A", 0.0, 6.0, 12),
            line("B", 6.5, 12.0, 11),
            line("A", 12.5, 12.9, 1),
            middle,
            line("A", 14.5, 20.0, 11),
            line("B", 20.5, 26.0, 11),
        )

    def middle_speaker(middle: Segment) -> str:
        return smooth_doubtful(call(middle)).phrases[3].speaker

    # Justo en el tope: 1 s y 2 palabras.
    assert middle_speaker(line("C", 13.0, 14.0, 2)) == "A"
    # Más largo, o con más palabras: puede ser una respuesta de verdad.
    assert middle_speaker(line("C", 13.0, 14.2, 2)) == "C"
    assert middle_speaker(line("C", 13.0, 13.8, 3)) == "C"
    # Dos frases seguidas de C cuentan juntas, como el renglón que forman:
    # 0.9 s, pero 3 palabras.
    two_pieces = (
        line("A", 0.0, 6.0, 12),
        line("B", 6.5, 12.0, 11),
        line("A", 12.5, 12.9, 1),
        line("C", 13.0, 13.4, 2),
        line("C", 13.5, 13.9, 1),
        line("A", 14.5, 20.0, 11),
        line("B", 20.5, 26.0, 11),
    )
    assert [p.speaker for p in smooth_doubtful(two_pieces).phrases][3:5] == ["C", "C"]


def test_pasan_el_telefono_y_la_tercera_voz_no_cambia() -> None:
    # B contesta («¿Bueno?»), habla con A («Sí, espéreme») y pasa el
    # teléfono a C. B es dudosa (2 renglones) y su segundo pedazo es corto y
    # está entre dos de A, pero su primer renglón abre la llamada: B es una
    # persona real y nada suyo pasa a A.
    phrases = (
        line("B", 0.5, 1.0, 1),
        line("A", 1.3, 3.0, 5),
        line("B", 3.3, 4.0, 2),
        line("A", 4.2, 4.6, 1),
        line("C", 9.0, 10.0, 3),
        line("A", 10.5, 20.0, 20),
        line("C", 20.5, 30.0, 20),
        line("A", 30.5, 40.0, 20),
        line("C", 40.5, 50.0, 20),
    )
    assert doubtful_speakers(merge_turns(phrases)) == frozenset({"B"})

    assert smooth_doubtful(phrases) == Smoothing(phrases, 0)


def test_un_tercero_real_breve_no_cambia() -> None:
    # C habla dos veces y poco: una entre dos renglones de A y otra entre A
    # y B. Como no todo lo suyo es un pedazo entre dos de la misma voz,
    # puede ser una persona real y se queda con su letra.
    phrases = (
        line("A", 0.0, 2.0, 4),
        line("C", 2.2, 3.0, 2),
        line("A", 3.2, 10.0, 15),
        line("C", 10.2, 10.8, 2),
        line("B", 11.0, 20.0, 20),
        line("A", 20.5, 30.0, 20),
        line("B", 30.5, 40.0, 20),
    )
    assert doubtful_speakers(merge_turns(phrases)) == frozenset({"C"})

    assert smooth_doubtful(phrases) == Smoothing(phrases, 0)


def test_dos_voces_dudosas_alternadas_no_se_intercambian_pedazos() -> None:
    # A y C son dudosas y se alternan en pedazos cortos entre B y D. Ninguna
    # desaparece entera como pedazos entre dos de otra voz (A abre después
    # de D; C cierra antes de B): no se toca nada.
    voices = (line("B", 0.0, 10.0, 20), line("D", 10.2, 19.7, 19))
    tail = (line("B", 22.6, 32.6, 20), line("D", 32.8, 42.3, 19))
    middle = (
        line("A", 20.5, 20.9, 1),
        line("C", 21.0, 21.4, 1),
        line("A", 21.5, 21.9, 1),
        line("C", 22.0, 22.4, 1),
    )
    phrases = voices + middle + tail
    assert doubtful_speakers(merge_turns(phrases)) == frozenset({"A", "C"})

    assert smooth_doubtful(phrases) == Smoothing(phrases, 0)

    # Con un pedazo más de A, todos los de C quedan entre dos de A: C pasa a
    # A entera y ningún pedazo de A pasa a C.
    five = (*middle, line("A", 22.5, 22.9, 1))
    later = tuple(Segment(s.speaker, s.start + 0.5, s.end + 0.5, s.text) for s in tail)
    longer = voices + five + later
    assert doubtful_speakers(merge_turns(longer)) == frozenset({"A", "C"})

    smoothing = smooth_doubtful(longer)

    assert len({p.speaker for p in smoothing.phrases[2:7]}) == 1
    assert smoothing.pieces == 2


def test_al_suavizar_se_vuelven_a_nombrar_las_letras() -> None:
    # En la llamada corta, B (2 palabras en 0.4 s entre dos de A) pasa a A;
    # C y D se recorren a B y C. D no se toca: su renglón es largo.
    smoothing = smooth_doubtful(SHORT_CALL)

    assert "".join(p.speaker for p in smoothing.phrases) == "AAAAABABABABC"
    # Un solo pedazo cambió de letra (el conteo que va al log).
    assert smoothing.pieces == 1


def test_sin_voces_dudosas_no_cambia_nada() -> None:
    two = (line("A", 0, 6, 12), line("B", 6.2, 6.5, 1), line("A", 6.7, 12, 11))

    assert smooth_doubtful(two) == Smoothing(two, 0)
    assert smooth_doubtful(()) == Smoothing((), 0)
