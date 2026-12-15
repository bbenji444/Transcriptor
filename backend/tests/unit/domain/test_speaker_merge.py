"""Unir y separar letras de hablante a mano (F7, parte 2; ADR-0008 «Unir letras»).

Datos sintéticos con el patrón medido en llamadas reales el 14/12/2026: una
llamada de dos voces que la máquina partió en cuatro letras.
"""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.domain.corrections import (
    InvalidSpeakerError,
    MergedSpeaker,
    SameSpeakerError,
    allowed_speakers,
    check_merge,
    check_split,
    lines_of,
    machine_speaker,
    merged_speakers,
    reassign,
    split_lines,
)
from app.domain.transcription import ManualEdit, Segment
from tests.unit.fake_audios import WHEN

LATER = WHEN + timedelta(minutes=5)
# Dos voces, cuatro letras: «C» y «D» son cortes de «A» y «B».
FOUR = (
    Segment("A", 0, 2, "Bueno, ¿quién habla?"),
    Segment("B", 2, 4, "Soy yo, el de la tienda."),
    Segment("C", 4, 6, "Ah, ¿y qué pasó?"),
    Segment("D", 6, 8, "Nada, ya quedó."),
    Segment("C", 8, 9, "Va."),
)


def _edit(original_text: str, original_speaker: str, editor: int = 2) -> ManualEdit:
    return ManualEdit(editor, "Ana", WHEN, original_text, original_speaker)


def test_la_letra_de_la_maquina() -> None:
    moved = replace(FOUR[2], speaker="A", edit=_edit(FOUR[2].text, "C"))

    assert machine_speaker(FOUR[2]) == "C"
    assert machine_speaker(moved) == "C"


def test_unir_revisa_las_letras() -> None:
    assert check_merge(" c ", "a", FOUR) == ("C", "A")
    with pytest.raises(SameSpeakerError) as same:
        check_merge("A", "a", FOUR)
    with pytest.raises(InvalidSpeakerError) as missing_from:
        check_merge("E", "A", FOUR)
    with pytest.raises(InvalidSpeakerError) as missing_into:
        check_merge("C", "Z", FOUR)

    assert same.value.code == "same_speaker"
    assert missing_from.value.details == {"field": "from", "allowed": ["A", "B", "C", "D"]}
    assert missing_into.value.details["field"] == "into"


def test_una_letra_que_agrego_el_lapiz_no_se_une() -> None:
    # B pasó con el lápiz a «E» (la primera libre): «Deshacer» la separaría
    # con «Separar E», y E no es una letra de la máquina (revisión del
    # 15/12/2026). Sí se puede unir otra letra con E.
    added = (FOUR[0], replace(FOUR[1], speaker="E", edit=_edit(FOUR[1].text, "B")), *FOUR[2:])

    with pytest.raises(InvalidSpeakerError) as error:
        check_merge("e", "A", added)

    assert error.value.details == {"field": "from", "allowed": ["A", "C", "D"]}
    assert error.value.message == "Esa letra se agregó a mano: pasa sus renglones con el lápiz."
    assert check_merge("A", "E", added) == ("A", "E")


def test_los_renglones_de_una_letra() -> None:
    assert lines_of(FOUR, "C") == (2, 4)
    assert lines_of(FOUR, "Z") == ()


def test_reasignar_guarda_el_original_la_primera_vez() -> None:
    moved = reassign(FOUR[2], "A", 3, "Jefa", LATER)

    assert (moved.text, moved.speaker, moved.changed_at) == (FOUR[2].text, "A", LATER)
    assert moved.edit == ManualEdit(3, "Jefa", LATER, FOUR[2].text, "C")


def test_reasignar_no_pisa_el_original_ni_el_texto_corregido() -> None:
    # Corregido antes a mano (texto y hablante): la unión solo cambia la letra.
    before = replace(FOUR[2], text="Ah, ¿y qué pasó ahí?", speaker="C", edit=_edit("Ah.", "B"))

    moved = reassign(before, "A", 3, "Jefa", LATER)

    assert moved.text == "Ah, ¿y qué pasó ahí?"
    assert moved.edit == ManualEdit(3, "Jefa", LATER, "Ah.", "B")


def test_reasignar_a_lo_de_la_maquina_deja_de_contar_como_corregido() -> None:
    # La máquina dijo «A»; alguien lo pasó a «C» con el lápiz; al unir C con A
    # el renglón queda igual que lo de la máquina.
    before = replace(FOUR[0], speaker="C", edit=_edit(FOUR[0].text, "A"))

    moved = reassign(before, "A", 3, "Jefa", LATER)

    assert (moved.speaker, moved.edit, moved.changed_at) == ("A", None, LATER)


def test_letras_unidas() -> None:
    joined = tuple(
        reassign(segment, "A", 2, "Ana", LATER) if segment.speaker == "C" else segment
        for segment in FOUR
    )

    assert merged_speakers(FOUR) == ()
    assert merged_speakers(joined) == (MergedSpeaker("C", ("A",), 2),)
    # Sin renombrar: quedan A, B y D (el hueco de «C» es a propósito).
    assert [s.speaker for s in joined] == ["A", "B", "A", "D", "A"]


def test_una_letra_repartida_dice_todas_sus_letras() -> None:
    spread = (
        *FOUR[:2],
        reassign(FOUR[2], "A", 2, "Ana", LATER),
        FOUR[3],
        reassign(FOUR[4], "B", 2, "Ana", LATER),
    )

    assert merged_speakers(spread) == (MergedSpeaker("C", ("A", "B"), 2),)


def test_una_letra_que_sigue_con_renglones_no_esta_unida() -> None:
    partial = (*FOUR[:2], reassign(FOUR[2], "A", 2, "Ana", LATER), *FOUR[3:])

    assert merged_speakers(partial) == ()


def test_separar_revisa_la_letra_y_encuentra_sus_renglones() -> None:
    joined = (
        *FOUR[:2],
        reassign(FOUR[2], "A", 2, "Ana", LATER),
        FOUR[3],
        reassign(FOUR[4], "A", 2, "Ana", LATER),
    )

    assert check_split(" c ", joined) == "C"
    assert split_lines(joined, "C") == (2, 4)
    # Nada que regresar: la letra está entera.
    assert split_lines(FOUR, "C") == ()
    with pytest.raises(InvalidSpeakerError) as error:
        check_split("E", joined)
    assert error.value.details == {"field": "letter", "allowed": ["A", "B", "C", "D"]}


def test_separar_regresa_solo_el_hablante() -> None:
    corrected = replace(
        reassign(FOUR[2], "A", 2, "Ana", LATER), text="Ah, ¿y qué pasó ahí?", doubts=()
    )

    back = reassign(corrected, "C", 3, "Jefa", LATER)
    plain = reassign(reassign(FOUR[4], "A", 2, "Ana", LATER), "C", 3, "Jefa", LATER)

    # La corrección del texto se queda (sigue corregido); el otro vuelve a ser de la máquina.
    assert (back.speaker, back.text) == ("C", "Ah, ¿y qué pasó ahí?")
    assert back.edit == ManualEdit(3, "Jefa", LATER, FOUR[2].text, "C")
    assert (plain.speaker, plain.edit) == ("C", None)


def test_un_renglon_puede_regresar_con_el_lapiz_a_la_letra_unida() -> None:
    joined = (*FOUR[:2], reassign(FOUR[2], "A", 2, "Ana", LATER), FOUR[3])

    # Sin volver a nombrar: «C» queda libre y el lápiz la ofrece, por si un
    # renglón sí era de esa voz.
    assert allowed_speakers(joined) == ("A", "B", "D", "C")
