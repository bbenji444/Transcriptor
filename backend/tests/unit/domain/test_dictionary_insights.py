"""Juntar las claves sugeridas de varios audios (F9, ADR-0012)."""

from app.domain.dictionary_insights import MAX_SUGGESTIONS, RawSuggestion, collect_suggestions

NONE: frozenset[str] = frozenset()


def test_junta_las_repetidas_y_cuenta_audios_distintos() -> None:
    raw = [
        RawSuggestion(9, "La Tía", "Podría ser un alias."),
        RawSuggestion(9, "la tia", "Otra vez en el mismo audio."),
        RawSuggestion(7, "¡la tía!", "Más vieja."),
        RawSuggestion(7, "agarrar aire", ""),
    ]

    found = collect_suggestions(raw, NONE, NONE)

    assert [(s.term, s.audios, s.audio_id) for s in found] == [
        ("La Tía", 2, 9),
        ("agarrar aire", 1, 7),
    ]
    # Se queda con lo que se dijo en el audio más reciente.
    assert (found[0].normalized, found[0].meaning) == ("la tia", "Podría ser un alias.")


def test_quita_las_del_diccionario_las_descartadas_y_las_vacias() -> None:
    raw = [
        RawSuggestion(1, "El Pollo", ""),
        RawSuggestion(1, "la tía", ""),
        RawSuggestion(1, "¿¡!?", ""),
        RawSuggestion(1, "los verdes", ""),
    ]

    found = collect_suggestions(raw, frozenset({"el pollo"}), frozenset({"la tia"}))

    assert [s.term for s in found] == ["los verdes"]


def test_a_igual_cuenta_van_por_orden_alfabetico_y_con_tope() -> None:
    raw = [RawSuggestion(1, f"clave {n:03}", "") for n in range(MAX_SUGGESTIONS + 5, 0, -1)]

    found = collect_suggestions(raw, NONE, NONE)

    assert len(found) == MAX_SUGGESTIONS
    assert found[0].term == "clave 001"
