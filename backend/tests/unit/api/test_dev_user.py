"""La persona del modo ``dev`` lleva el id que tiene en la base.

QA de «Automáticas» (04/12/2026): lo que corre el reloj va a nombre del id
de ``users`` (benji = 1), pero en ``dev`` la persona de cada petición tenía
id 0. Los avisos en vivo comparan los dos ids, así que las corridas del
reloj no le salían como suyas («mine» falso) y ni la lista de automáticas
ni el historial se actualizaban solos.
"""

from collections.abc import Awaitable, Callable

import pytest

from app.api.auth import dev_user, resolve_dev_user
from app.domain.access import AuthUser, Role
from app.domain.changes import Change, ChangeKind

pytestmark = pytest.mark.anyio

DB_USER = AuthUser(1, "benji", "Benjamín", Role.SUPERUSER)
PRUEBA = AuthUser(3, "prueba", "Usuario de prueba", Role.USER)


async def _found(username: str) -> AuthUser | None:
    return {user.username: user for user in (DB_USER, PRUEBA)}.get(username)


async def _missing(username: str) -> AuthUser | None:
    return None


async def _broken(username: str) -> AuthUser | None:
    raise ConnectionError("sin base")


async def test_toma_el_id_de_la_base() -> None:
    assert await resolve_dev_user("benji", _found) == DB_USER


async def test_toma_el_rol_de_la_base_para_ver_como_una_persona_normal() -> None:
    # Benji, 07/12/2026: «quiero verlo como el usuario prueba».
    assert await resolve_dev_user("prueba", _found) == PRUEBA


async def test_un_aviso_del_reloj_le_sale_como_suyo() -> None:
    user = await resolve_dev_user("benji", _found)
    clock_change = Change(
        ChangeKind.LOOKUP, entity_id=245, owner_id=DB_USER.user_id, automatic=True
    )

    assert clock_change.public(user)["mine"] is True


@pytest.mark.parametrize("find", [_missing, _broken])
async def test_sin_la_persona_en_la_base_queda_la_de_siempre(
    find: Callable[[str], Awaitable[AuthUser | None]],
) -> None:
    assert await resolve_dev_user("benji", find) == dev_user("benji")
