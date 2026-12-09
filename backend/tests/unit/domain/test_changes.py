"""Reglas de los avisos de cambio: quién los recibe, qué sale y sus ids."""

import pytest

from app.domain.access import AuthUser, Role
from app.domain.changes import Change, ChangeKind, newer, parse_event_id

ANA = AuthUser(5, "ana", "Ana", Role.USER)
PEPE = AuthUser(6, "pepe", "Pepe", Role.USER)
BENJI = AuthUser(1, "benji", "Benji", Role.SUPERUSER)
OF_ANA = Change(ChangeKind.LOOKUP, 40, ANA.user_id, automatic=True)


def test_lo_recibe_su_duena_y_el_superusuario_pero_no_otra_persona() -> None:
    assert OF_ANA.visible_to(ANA)
    assert OF_ANA.visible_to(BENJI)
    assert not OF_ANA.visible_to(PEPE)


def test_a_la_pantalla_solo_salen_tipo_id_y_banderas() -> None:
    assert OF_ANA.public(ANA) == {
        "type": "lookup",
        "id": 40,
        "mine": True,
        "automatic": True,
        "located": False,
    }
    # Al superusuario le llega, pero no es suyo; nunca sale de quién es.
    assert OF_ANA.public(BENJI) == {
        "type": "lookup",
        "id": 40,
        "mine": False,
        "automatic": True,
        "located": False,
    }


def test_ids_del_flujo() -> None:
    assert parse_event_id("1733338200000-3") == (1733338200000, 3)
    assert parse_event_id(" 5-0 ") == (5, 0)
    assert parse_event_id("5") is None
    assert parse_event_id("abc-1") is None
    assert parse_event_id(None) is None
    assert newer("10-0", "9-5")
    assert newer("10-1", "10-0")
    assert not newer("10-0", "10-0")
    with pytest.raises(ValueError, match="formato"):
        newer("x", "1-0")
