"""Versión 1 de la API REST (``/api/v1``).

Junta los routers del módulo. Es propio del módulo: el del monitor de
noticias arma también conceptos, búsquedas, casos y envíos.

No hace: no define rutas; cada router vive en su archivo.
"""

from fastapi import APIRouter

from app.api.v1.access import router as access_router
from app.api.v1.app_config import router as app_config_router
from app.api.v1.auth import router as auth_router
from app.api.v1.automatic_lookups import router as automatic_lookups_router
from app.api.v1.cases import router as cases_router
from app.api.v1.credits import router as credits_router
from app.api.v1.devices import router as devices_router
from app.api.v1.events import router as events_router
from app.api.v1.health import router as health_router
from app.api.v1.lookups import router as lookups_router
from app.api.v1.reports import router as reports_router
from app.api.v1.team_lookups import router as team_lookups_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(app_config_router)
api_router.include_router(auth_router)
api_router.include_router(access_router)
api_router.include_router(team_lookups_router)
api_router.include_router(lookups_router)
api_router.include_router(credits_router)
api_router.include_router(automatic_lookups_router)
api_router.include_router(devices_router)
api_router.include_router(cases_router)
api_router.include_router(reports_router)
api_router.include_router(events_router)

# Etiquetas de OpenAPI, en el orden en que se muestran en /api/v1/docs.
OPENAPI_TAGS = [
    {"name": "diagnóstico", "description": "Salud del sistema y configuración de la pantalla."},
    {
        "name": "acceso",
        "description": (
            "Entrar con una llave orc_live_… (cookie de sesión) o mandarla en "
            "Authorization: Bearer; personas y llaves, solo superusuarios (ADR-0042 del monitor)."
        ),
    },
    {
        "name": "consultas",
        "description": (
            "Ubicar un identificador en una fuente del servicio interno. El identificador "
            "va en el cuerpo, nunca en la URL; cada consulta queda en la bitácora."
        ),
    },
    {
        "name": "créditos",
        "description": (
            "Cada consulta respondida gasta 1 crédito; los superusuarios son ilimitados. "
            "Pedir más, aprobar o rechazar solicitudes y asignar saldos (ADR-0010)."
        ),
    },
    {
        "name": "búsquedas automáticas",
        "description": (
            "Repetir la consulta de un número a horas fijas hasta una fecha de fin, con "
            "tope diario y aviso por correo sin ubicación (F6, ADR-0002)."
        ),
    },
    {
        "name": "equipos",
        "description": (
            "Ficha del equipo por IMEI: marca, modelo, características y foto, de fuentes "
            "públicas y gratuitas. Solo se usa el TAC; el IMEI va en el cuerpo (F7, ADR-0004)."
        ),
    },
    {
        "name": "casos",
        "description": (
            "Carpetas de casos con sus números y el trayecto de cada número para "
            "reproducirlo en el globo (F7, ADR-0003). El número va en el cuerpo."
        ),
    },
    {
        "name": "reportes",
        "description": (
            "Reporte de una carpeta o de una consulta en PDF o en HTML interactivo con "
            "mapa de seguimiento (F7, ADR-0005). Cada reporte queda en la bitácora."
        ),
    },
    {
        "name": "avisos en vivo",
        "description": (
            "Flujo de Server-Sent Events con los cambios que la persona puede ver (solo "
            "tipo e id, nunca números ni ubicaciones), para que la pantalla se actualice "
            "sola (ADR-0007)."
        ),
    },
]
