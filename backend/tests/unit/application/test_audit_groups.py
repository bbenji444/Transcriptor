"""Lo que registra el localizador cae en un grupo de la bitácora.

En «Accesos» → «Bitácora», el filtro «Qué» pide un grupo y el servidor
filtra por lo de antes del punto en la acción (``GROUP_PREFIXES``). Las
búsquedas automáticas y la revisión de las búsquedas del equipo no estaban en
ningún grupo: «Búsquedas» salía siempre vacío (QA, 03/12/2026).
"""

from types import ModuleType

import pytest

from app.application.use_cases import automatic_lookups, cases, reports, team_lookups
from app.domain.audit_trail import GROUP_PREFIXES, AuditGroup, AuditQuery

# Los casos de uso propios del localizador que dejan registro en la bitácora.
_LOCALIZADOR = (automatic_lookups, cases, reports, team_lookups)


def _actions(module: ModuleType) -> list[str]:
    """Las acciones (``ACTION_*``) que registra un caso de uso."""
    return [
        value
        for name, value in vars(module).items()
        if name.startswith("ACTION_") and isinstance(value, str)
    ]


@pytest.mark.parametrize("module", _LOCALIZADOR, ids=lambda module: module.__name__)
def test_cada_accion_del_localizador_tiene_grupo(module: ModuleType) -> None:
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


def test_busquedas_trae_las_automaticas_y_las_del_equipo() -> None:
    prefixes = AuditQuery(AuditGroup.SEARCHES).prefixes
    assert automatic_lookups.ACTION_CREATED.split(".")[0] in prefixes
    assert team_lookups.ACTION_VIEWED.split(".")[0] in prefixes
