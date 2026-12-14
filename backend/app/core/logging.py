"""Logs estructurados en JSON (CLAUDE.md §6.1).

Cada línea de log es un objeto JSON con fecha UTC, nivel, origen, mensaje y
los campos extra que se pasen (por ejemplo ``search_id``). Así se pueden
filtrar y buscar con herramientas sin interpretar texto libre.

Las excepciones de la base (SQLAlchemy y psycopg) salen sin su mensaje: el
``DETAIL`` de PostgreSQL repite la fila que falló («Failing row contains
(…)») y SQLAlchemy agrega los parámetros, y ahí van textos transcritos,
citas y apodos (CLAUDE.md §6.1). Solo quedan su tipo, su ``sqlstate`` y la
restricción, que bastan para saber qué pasó.

Lo usan la API y el worker al arrancar (``configure_logging``).
No hace: no envía logs a servicios externos; solo escribe a la salida estándar.
"""

import json
import logging
import sys
import traceback
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

# Atributos que trae todo LogRecord. Lo que no esté aquí es un campo "extra"
# que el código agregó a propósito y debe aparecer en el JSON.
_STANDARD_RECORD_ATTRS = frozenset(
    vars(logging.LogRecord("", logging.INFO, "", 0, "", None, None)).keys()
    | {"message", "asctime", "taskName"}
)


# Paquetes cuyas excepciones pueden traer datos de la fila o los parámetros.
_DATABASE_PACKAGES = frozenset({"sqlalchemy", "psycopg"})
# Los mismos encabezados que pone ``traceback.format_exception`` entre causas.
_CAUSE = "\nThe above exception was the direct cause of the following exception:\n\n"
_CONTEXT = "\nDuring handling of the above exception, another exception occurred:\n\n"

ExcInfo = tuple[type[BaseException], BaseException, TracebackType | None] | tuple[None, None, None]


def _is_database_error(exc: BaseException) -> bool:
    return type(exc).__module__.split(".", 1)[0] in _DATABASE_PACKAGES


def _database_summary(exc: BaseException) -> str:
    """El tipo, el ``sqlstate`` y la restricción de un error de la base, sin su mensaje."""
    original = getattr(exc, "orig", None) or exc
    diag = getattr(original, "diag", None)
    sqlstate = getattr(original, "sqlstate", None) or "?"
    constraint = getattr(diag, "constraint_name", None) or "-"
    name = f"{type(exc).__module__}.{type(exc).__qualname__}"
    if original is not exc:
        name += f" ({type(original).__module__}.{type(original).__qualname__})"
    return f"{name}: mensaje oculto (sqlstate={sqlstate}, constraint={constraint})\n"


def _format_chain(exc: BaseException, seen: set[int]) -> list[str]:
    """Como ``traceback.format_exception``, pero sin el mensaje de los errores de la base."""
    seen.add(id(exc))
    lines: list[str] = []
    cause, context = exc.__cause__, exc.__context__
    if cause is not None and id(cause) not in seen:
        lines += [*_format_chain(cause, seen), _CAUSE]
    elif context is not None and not exc.__suppress_context__ and id(context) not in seen:
        lines += [*_format_chain(context, seen), _CONTEXT]
    if exc.__traceback__ is not None:
        lines.append("Traceback (most recent call last):\n")
        lines += traceback.format_tb(exc.__traceback__)
    if _is_database_error(exc):
        lines.append(_database_summary(exc))
    else:
        lines += traceback.format_exception_only(exc)
    return lines


class JsonFormatter(logging.Formatter):
    """Convierte cada registro de log en una línea JSON.

    Example:
        >>> logger.info("Búsqueda iniciada", extra={"search_id": "abc"})
        {"timestamp": "2026-10-15T18:00:00.123456+00:00", "level": "INFO",
         "logger": "app.worker", "message": "Búsqueda iniciada", "search_id": "abc"}
    """

    def format(self, record: logging.LogRecord) -> str:
        """Arma la línea JSON del registro.

        Args:
            record: Registro de log de la biblioteca estándar.

        Returns:
            Una línea JSON con los campos estándar y los extra.
        """
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in vars(record).items():
            if key not in _STANDARD_RECORD_ATTRS and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        # ensure_ascii=False conserva acentos y ñ legibles; default=str evita
        # que un valor no serializable (UUID, fecha) tumbe el log.
        return json.dumps(payload, ensure_ascii=False, default=str)

    def formatException(self, ei: ExcInfo) -> str:  # noqa: N802 (nombre que define logging.Formatter)
        """El traceback, sin el mensaje de los errores de la base.

        Args:
            ei: El ``exc_info`` del registro.

        Returns:
            El texto del traceback con toda la cadena de causas.
        """
        exc = ei[1]
        if exc is None:
            return ""
        return "".join(_format_chain(exc, set())).rstrip("\n")


def configure_logging(level: str) -> None:
    """Configura el logger raíz para escribir JSON a la salida estándar.

    Reemplaza los handlers existentes para que no haya líneas duplicadas
    (uvicorn y Celery instalan los suyos).

    Args:
        level: Nivel mínimo (``DEBUG``, ``INFO``, ``WARNING`` o ``ERROR``).
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # uvicorn trae handlers propios; se quitan para que todo pase por el JSON.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    # httpx2 escribe cada petición en INFO con su URL completa, y la URL de las
    # fuentes lleva el token y el número consultado (CLAUDE.md §6.1).
    logging.getLogger("httpx2").setLevel(logging.WARNING)
