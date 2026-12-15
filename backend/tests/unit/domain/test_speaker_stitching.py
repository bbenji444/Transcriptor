"""Unir las letras de los pedazos del diarize (F7): ``map_letters`` y ``stitch_pieces``.

Las respuestas grabadas son del guion SINTÉTICO largo y se guardaron sin
texto, solo letras y tiempos (``tests/fixtures/openai``): el stream de 21 min
de una sola petición y la pieza 2 del de 10 min, que empieza a los 314.475 s
(lo que duró la pieza 1). Los demás casos son inventados.
"""

import json
from pathlib import Path

import pytest

from app.domain.speaker_stitching import (
    MIN_SHARED_SECONDS,
    DiarizedPiece,
    map_letters,
    stitch_pieces,
)
from app.domain.transcription import Segment

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "openai"
PIECE_2_OFFSET = 314.475
# 20 s de zona común, como en la medición del 14/12/2026.
ZONE = (PIECE_2_OFFSET, PIECE_2_OFFSET + 20.0)


def stream_segments(name: str) -> list[Segment]:
    segments: list[Segment] = []
    for line in (FIXTURES / name).read_text("utf-8").splitlines():
        if not line.startswith("data:"):
            continue
        body = line.removeprefix("data:").strip()
        if body == "[DONE]":
            break
        event = json.loads(body)
        if event["type"] == "transcript.text.segment":
            segments.append(Segment(event["speaker"], event["start"], event["end"], ""))
    return segments


def piece_segments(name: str, offset: float) -> list[Segment]:
    body = json.loads((FIXTURES / name).read_text("utf-8"))
    return [
        Segment(s["speaker"], s["start"] + offset, s["end"] + offset, "") for s in body["segments"]
    ]


WHOLE = stream_segments("diarize-stream-largo-21min-tiempos.sse")
PIECE_2 = piece_segments("diarize-largo-10-pieza2-sin-refs-tiempos.json", PIECE_2_OFFSET)


def seg(speaker: str, start: float, end: float, text: str = "") -> Segment:
    return Segment(speaker, start, end, text)


# --- map_letters ---------------------------------------------------------------------


def test_map_letters_con_las_respuestas_grabadas() -> None:
    # En el stream entero, A es Pablo y B es Laura; en la pieza 2, al revés.
    mapping = map_letters(WHOLE, PIECE_2, *ZONE)

    assert (mapping["A"], mapping["B"]) == ("B", "A")
    # La C de la pieza 2 no habla en la zona común: letra nueva, no la C de antes.
    assert mapping["C"] not in {"A", "B", "C"}
    assert len(set(mapping.values())) == 3


def test_sin_traslape_suficiente_no_se_funde() -> None:
    # La pareja A→B comparte 3.7 s en la zona: con 4 s de mínimo ya no se junta.
    strict = map_letters(WHOLE, PIECE_2, *ZONE, min_seconds=4.0)

    assert strict["B"] == "A"
    assert strict["A"] not in {"A", "B", "C"}
    assert len(set(strict.values())) == 3

    # Sin zona común nadie se junta, y ninguna letra nueva choca con las de antes.
    alone = map_letters(WHOLE, PIECE_2, 0.0, 0.0)

    assert not set(alone.values()) & {"A", "B", "C"}
    assert len(set(alone.values())) == 3


def test_poco_tiempo_compartido_no_alcanza() -> None:
    prev = [seg("A", 0, 5)]
    nxt = [seg("A", 3.5, 5)]

    assert MIN_SHARED_SECONDS > 1.5
    assert map_letters(prev, nxt, 0, 5) == {"A": "B"}
    assert map_letters(prev, nxt, 0, 5, min_seconds=1.5) == {"A": "A"}


def test_escoge_la_asignacion_de_suma_maxima() -> None:
    # La A siguiente comparte 5 s con la A de antes y 4 s con la B; la B
    # siguiente, 4 s con la A. A lo voraz saldría A→A (5 s) y la B sin
    # pareja; la de suma máxima es A→B y B→A (8 s).
    prev = [seg("A", 0, 5), seg("B", 5, 9), seg("A", 10, 14)]
    nxt = [seg("A", 0, 9), seg("B", 10, 14)]

    assert map_letters(prev, nxt, 0, 20) == {"A": "B", "B": "A"}


def test_con_mas_de_seis_letras_escoge_a_lo_voraz() -> None:
    letters = "ABCDEFG"
    prev = [seg(letter, 3 * n, 3 * n + 2.5) for n, letter in enumerate(letters)]
    nxt = [seg(letter, 3 * n, 3 * n + 2.5) for n, letter in enumerate(reversed(letters))]
    # La G también comparte 2.2 s con la B, pero ya se quedó con la A (2.5 s).
    nxt.append(seg("G", 3, 5.2))

    mapping = map_letters(prev, nxt, 0, 30)

    assert mapping == dict(zip(reversed(letters), letters, strict=True))


def test_letra_de_antes_que_no_vuelve_no_se_reusa() -> None:
    # La C de antes ya no habla en la zona: la voz nueva no se llama C.
    prev = [seg("A", 0, 4), seg("C", 4.5, 6), seg("B", 10, 14)]
    nxt = [seg("A", 10, 14), seg("B", 15, 18)]

    assert map_letters(prev, nxt, 9, 14) == {"A": "B", "B": "D"}


# --- stitch_pieces -------------------------------------------------------------------


def first_piece() -> DiarizedPiece:
    return DiarizedPiece(
        offset=0.0,
        overlap=0.0,
        segments=(
            seg("A", 0, 3, "uno"),
            seg("B", 3.5, 6, "dos"),
            seg("A", 6.5, 9.5, "tres"),
            seg("B", 9.8, 12, "cuatro"),
        ),
    )


def test_las_frases_del_traslape_no_se_duplican_y_las_letras_se_unen() -> None:
    # La pieza 2 empieza a los 6 s (zona común de 6 a 12, corte a los 9) y
    # su diarize le puso las letras al revés.
    second = DiarizedPiece(
        offset=6.0,
        overlap=6.0,
        segments=(
            seg("B", 0.5, 3.5, "tres"),
            seg("A", 3.8, 6, "cuatro"),
            seg("B", 6.5, 9, "cinco"),
        ),
    )

    stitched = stitch_pieces([first_piece(), second])

    assert [(s.speaker, s.text) for s in stitched] == [
        ("A", "uno"),
        ("B", "dos"),
        ("A", "tres"),
        ("B", "cuatro"),
        ("A", "cinco"),
    ]
    # Los tiempos quedan en el audio completo.
    assert [(s.start, s.end) for s in stitched][-2:] == [
        pytest.approx((9.8, 12.0)),
        pytest.approx((12.5, 15.0)),
    ]


def test_hablante_nuevo_en_el_pedazo_2_recibe_letra_nueva() -> None:
    second = DiarizedPiece(
        offset=6.0,
        overlap=6.0,
        segments=(
            seg("A", 0.5, 3.5, "tres"),
            seg("B", 3.8, 6, "cuatro"),
            seg("C", 6.5, 9, "cinco"),
        ),
    )

    stitched = stitch_pieces([first_piece(), second])

    assert [(s.speaker, s.text) for s in stitched][-2:] == [("B", "cuatro"), ("C", "cinco")]


def test_tres_pedazos_y_letras_en_orden_de_aparicion() -> None:
    # Dos voces en todo el audio y una tercera al final. Cada diarize les
    # puso otras letras (el primero empezó con «B»); la frase cortada al
    # inicio de un pedazo («dos» en el segundo) es del pedazo anterior.
    first = DiarizedPiece(
        0.0, 0.0, (seg("B", 0, 3.8, "uno"), seg("A", 4, 7.6, "dos"), seg("B", 7.8, 10, "tres"))
    )
    second = DiarizedPiece(
        4.0,
        6.0,
        (
            seg("B", 0, 3.6, "dos"),
            seg("A", 3.8, 6, "tres"),
            seg("B", 6.5, 9.5, "cuatro"),
            seg("A", 10, 12, "cinco"),
        ),
    )
    third = DiarizedPiece(
        10.0, 6.0, (seg("A", 0.5, 3.5, "cuatro"), seg("C", 4, 6, "cinco"), seg("B", 6.5, 9, "seis"))
    )

    stitched = stitch_pieces([first, second, third])

    assert [(s.speaker, s.text) for s in stitched] == [
        ("A", "uno"),
        ("B", "dos"),
        ("A", "tres"),
        ("B", "cuatro"),
        ("A", "cinco"),
        ("C", "seis"),
    ]


def test_sin_pedazos_o_con_uno() -> None:
    assert stitch_pieces([]) == ()
    only = DiarizedPiece(0.0, 0.0, (seg("B", 0, 1, "hola"), seg("A", 1, 2, "qué tal")))
    assert [s.speaker for s in stitch_pieces([only])] == ["A", "B"]
