"""Versión 1 de la API REST (``/api/v1``).

Junta los routers del módulo. Es propio del transcriptor: crece por fase
(audios y carpetas en la F3, diccionario en la F4, reportes en la F5).

No hace: no define rutas; cada router vive en su archivo.
"""

from fastapi import APIRouter

from app.api.v1.access import router as access_router
from app.api.v1.app_config import router as app_config_router
from app.api.v1.audios import router as audios_router
from app.api.v1.auth import router as auth_router
from app.api.v1.cases import router as cases_router
from app.api.v1.credits import router as credits_router
from app.api.v1.dictionary import router as dictionary_router
from app.api.v1.events import router as events_router
from app.api.v1.health import router as health_router
from app.api.v1.reports import router as reports_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(app_config_router)
api_router.include_router(auth_router)
api_router.include_router(access_router)
api_router.include_router(credits_router)
api_router.include_router(audios_router)
api_router.include_router(cases_router)
api_router.include_router(dictionary_router)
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
        "name": "créditos",
        "description": (
            "Cada minuto de audio transcrito, empezado, gasta los créditos del precio "
            "«Minuto de audio»; los superusuarios son ilimitados. Pedir más, aprobar o "
            "rechazar solicitudes, asignar saldos y poner el precio (ADR-0005)."
        ),
    },
    {
        "name": "audios",
        "description": (
            "Subir un audio (el archivo tal cual, con su nombre en X-Audio-Name), verlo con "
            "su transcripción por hablante, escucharlo, cambiarlo de carpeta, volver a "
            "intentarlo, volver a analizarlo y borrarlo. Se guardan cifrados 90 días "
            "(ADR-0004)."
        ),
    },
    {
        "name": "carpetas",
        "description": (
            "Carpetas de casos: juntan audios de una investigación y se comparten con "
            "personas del equipo. Solo la dueña las cambia."
        ),
    },
    {
        "name": "diccionario",
        "description": (
            "Los temas y las palabras, frases y claves que se buscan en cada audio. Lo "
            "del equipo lo cambian los superusuarios; cada quien agrega claves propias "
            "(ADR-0003)."
        ),
    },
    {
        "name": "reportes",
        "description": (
            "El reporte de un audio o de una carpeta, en PDF (para imprimir o anexar) o "
            "en HTML (un solo archivo que se abre sin internet). Lleva el nivel de "
            "interés, los temas, el resumen, los hallazgos y la transcripción resaltada; "
            "cada reporte queda en la bitácora."
        ),
    },
    {
        "name": "avisos en vivo",
        "description": (
            "Flujo de Server-Sent Events con los cambios que la persona puede ver (solo "
            "tipo, id y etapa, nunca nombres ni texto de los audios), para que la "
            "pantalla se actualice sola."
        ),
    },
]
