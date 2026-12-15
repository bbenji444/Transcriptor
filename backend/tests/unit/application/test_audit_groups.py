"""Lo que registra el transcriptor cae en un grupo de la bitácora.

En «Accesos» → «Bitácora», el filtro «Qué» pide un grupo y el servidor
filtra por lo de antes del punto en la acción (``GROUP_PREFIXES``). Una
acción sin grupo solo saldría en «Todo» (en el localizador pasó con
«Búsquedas», QA del 03/12/2026).
"""

from types import ModuleType

import pytest

from app.application.use_cases import access, corrections, login
from app.application.use_cases import credits as credit_book
from app.domain.audit_trail import GROUP_PREFIXES, AuditGroup, AuditQuery

# Los casos de uso con acciones ``ACTION_*`` (crecen por fase).
_REGISTRAN = (credit_book, corrections)
# Los que nombran sus acciones de otra forma (vienen así del monitor).
_SUELTAS = (
    access.LOGIN_OK,
    access.USER_CREATED,
    access.KEY_CREATED,
    access.TOTP_SETTING,
    login.PASSWORD_CHANGED,
)


def _actions(module: ModuleType) -> list[str]:
    """Las acciones (``ACTION_*``) que registra un caso de uso."""
    return [
        value
        for name, value in vars(module).items()
        if name.startswith("ACTION_") and isinstance(value, str)
    ]


@pytest.mark.parametrize("module", _REGISTRAN, ids=lambda module: module.__name__)
def test_cada_accion_tiene_grupo(module: ModuleType) -> None:
    actions = _actions(module)
    assert actions
    grouped = {
        prefix
        for group, prefixes in GROUP_PREFIXES.items()
        if group is not AuditGroup.ALL
        for prefix in prefixes
    }
    for action in actions:
        assert action.split(".", maxsplit=1)[0] in grouped, action


@pytest.mark.parametrize("action", _SUELTAS)
def test_las_de_acceso_caen_en_accesos(action: str) -> None:
    assert action.split(".", maxsplit=1)[0] in AuditQuery(AuditGroup.ACCESS).prefixes


def test_accesos_trae_los_creditos() -> None:
    prefixes = AuditQuery(AuditGroup.ACCESS).prefixes
    assert credit_book.ACTION_PRICE_CHANGED.split(".")[0] in prefixes
