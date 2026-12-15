"""Voces dudosas (F7, 14/12/2026): letras del diarize que hablan muy poco.

Todo con segmentos sintéticos: los tiempos imitan la forma de las llamadas
medidas, y el texto son palabras de relleno (nunca el de una llamada real).
"""

from app.domain.speakers import doubtful_speakers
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
