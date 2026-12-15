"""Reglas del reporte (``app.domain.reports``, F5 y F7): nombre del archivo y renglones marcados."""

from datetime import date

from app.domain.analysis import FindingView
from app.domain.reports import Piece, ReportFormat, ReportKind, report_filename, transcript_pieces
from app.domain.transcription import Doubt

TEXT = "¿Ya llegó el pollo a la plaza?"


def _finding(term: str, *, start: int | None = None, end: int | None = None) -> FindingView:
    begin = TEXT.index(term) if start is None else start
    return FindingView(
        segment=0,
        start=begin,
        end=begin + len(term) if end is None else end,
        seconds=1.0,
        term=term,
        meaning="",
        topic_id=1,
        topic_name="Narcotráfico",
        color="violet",
    )


def test_el_nombre_del_archivo_no_lleva_datos_de_la_investigacion() -> None:
    assert (
        report_filename(ReportKind.AUDIO, 12, ReportFormat.PDF, date(2026, 12, 9))
        == "transcriptor-audio-12-20261209.pdf"
    )
    assert (
        report_filename(ReportKind.CASE, 3, ReportFormat.HTML, date(2026, 1, 2))
        == "transcriptor-carpeta-3-20260102.html"
    )


def test_parte_el_renglon_en_texto_y_palabras_detectadas() -> None:
    pollo, plaza = _finding("el pollo"), _finding("la plaza")

    pieces = transcript_pieces(TEXT, [plaza, pollo])

    assert pieces == (
        Piece("¿Ya llegó "),
        Piece("el pollo", pollo),
        Piece(" a "),
        Piece("la plaza", plaza),
        Piece("?"),
    )
    assert "".join(piece.text for piece in pieces) == TEXT


def test_sin_hallazgos_queda_el_renglon_entero() -> None:
    assert transcript_pieces(TEXT, []) == (Piece(TEXT),)
    assert transcript_pieces("", []) == ()


def test_al_principio_y_al_final_del_renglon() -> None:
    first = _finding("¿Ya")
    last = _finding("plaza?")

    pieces = transcript_pieces(TEXT, [first, last])

    assert pieces[0] == Piece("¿Ya", first)
    assert pieces[-1] == Piece("plaza?", last)


def test_ignora_los_que_se_enciman_o_se_salen_del_renglon() -> None:
    pollo = _finding("el pollo")
    inside = _finding("pollo")
    outside = _finding("x", start=len(TEXT) - 1, end=len(TEXT) + 4)
    empty = _finding("y", start=5, end=5)

    pieces = transcript_pieces(TEXT, [inside, outside, pollo, empty])

    assert [piece.finding for piece in pieces if piece.finding] == [pollo]
    assert "".join(piece.text for piece in pieces) == TEXT


# --- palabras dudosas (F7) --------------------------------------------------------


def test_pedazos_con_hallazgo_y_duda_encimados() -> None:
    pollo = _finding("el pollo")
    # «pollo» es dudosa y está dentro del hallazgo; «llegó» es dudosa sola.
    in_finding = Doubt(TEXT.index("pollo"), TEXT.index("pollo") + 5, 0.42)
    alone = Doubt(TEXT.index("llegó"), TEXT.index("llegó") + 5, 0.3)

    pieces = transcript_pieces(TEXT, [pollo], [in_finding, alone])

    assert pieces == (
        Piece("¿Ya "),
        Piece("llegó", None, alone),
        Piece(" "),
        Piece("el ", pollo),
        Piece("pollo", pollo, in_finding),
        Piece(" a la plaza?"),
    )
    assert "".join(piece.text for piece in pieces) == TEXT


def test_duda_que_cruza_el_borde_de_un_hallazgo_se_parte() -> None:
    pollo = _finding("el pollo")
    crossing = Doubt(TEXT.index("pollo"), TEXT.index("pollo") + 7, 0.4)

    pieces = transcript_pieces(TEXT, [pollo], [crossing])

    assert pieces == (
        Piece("¿Ya llegó "),
        Piece("el ", pollo),
        Piece("pollo", pollo, crossing),
        Piece(" a", None, crossing),
        Piece(" la plaza?"),
    )


def test_duda_fuera_del_renglon_se_ignora() -> None:
    outside = Doubt(len(TEXT) - 2, len(TEXT) + 3, 0.2)
    empty = Doubt(4, 4, 0.2)
    overlapped = (Doubt(0, 3, 0.4), Doubt(1, 5, 0.1))

    assert transcript_pieces(TEXT, [], [outside, empty]) == (Piece(TEXT),)
    assert transcript_pieces(TEXT, [], overlapped) == (
        Piece("¿Ya", None, overlapped[0]),
        Piece(TEXT[3:]),
    )
