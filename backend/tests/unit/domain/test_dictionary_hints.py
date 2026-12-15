"""Las pistas para el motor de transcripción (F7): orden y sin repetir (``transcription_hints``)."""

from datetime import UTC, datetime

from app.domain.dictionary import Keyword, KeywordKind, normalized_term, transcription_hints

ANA = 2
OTRA = 3
WHEN = datetime(2026, 12, 14, tzinfo=UTC)


def keyword(term: str, kind: KeywordKind, owner_id: int | None = None) -> Keyword:
    return Keyword(
        id=len(term),
        topic_id=1,
        owner_id=owner_id,
        term=term,
        normalized=normalized_term(term),
        meaning="",
        kind=kind,
        created_by_name="Sistema",
        created_at=WHEN,
    )


def test_pistas_personales_primero_y_claves_antes_que_palabras() -> None:
    keywords = [
        keyword("secuestro", KeywordKind.WORD),
        keyword("derecho de piso", KeywordKind.PHRASE),
        keyword("el pollo", KeywordKind.CODE),
        keyword("Chuy", KeywordKind.WORD, owner_id=ANA),
        keyword("la cuota", KeywordKind.CODE),
        keyword("el compa", KeywordKind.CODE, owner_id=ANA),
    ]

    assert transcription_hints(keywords, ANA) == (
        "el compa",
        "Chuy",
        "el pollo",
        "la cuota",
        "derecho de piso",
        "secuestro",
    )
    # Para otra persona, las de Ana no son personales: van con su tipo.
    assert transcription_hints(keywords, OTRA)[:3] == ("el compa", "el pollo", "la cuota")
    assert transcription_hints([], ANA) == ()


def test_pistas_sin_repetir_por_forma_normalizada() -> None:
    keywords = [
        keyword("El Pollo", KeywordKind.CODE),
        keyword("el pollo", KeywordKind.CODE, owner_id=ANA),
        keyword("cocaína", KeywordKind.WORD),
        keyword("COCAINA", KeywordKind.WORD),
    ]

    # Se queda la primera en orden: la personal de Ana gana a la del equipo y,
    # entre iguales, la que va antes en orden alfabético («cocaina» < «cocaína»).
    assert transcription_hints(keywords, ANA) == ("el pollo", "COCAINA")
