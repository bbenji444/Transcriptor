"""Las palabras que dicen cómo o con qué se hizo algo (regla de Benji, 11-12/12/2026).

Nada de lo que lee un analista (la pantalla, los reportes PDF y HTML, un
mensaje de error) nombra la IA, un proveedor, un modelo, el «motor», los
tokens ni un costo en dinero. La lista vive en ``technical_words.json``, al
lado de este archivo, porque la leen también las pruebas que lo revisan, y
una de ellas es de la pantalla (``frontend/src/ui/texts.guard.test.tsx``),
que no corre Python. Así las tres revisan lo mismo:

- ``shown_error`` (``domain/transcription.py``): el motivo de una falla
  guardado antes de la regla;
- ``tests/unit/adapters/test_report_sin_procedimiento.py``: el PDF y el
  HTML enteros;
- ``frontend/src/ui/texts.guard.test.tsx``: las frases de ``texts.ts`` y
  lo que dibujan las pantallas.

No hace: no cambia ningún texto (solo dice si nombra el método).
"""

import json
import re
from pathlib import Path

# Junto a este archivo: el backend corre desde su carpeta (sin empaquetar).
TECHNICAL_WORDS_FILE = Path(__file__).with_name("technical_words.json")


def _load(path: Path) -> re.Pattern[str]:
    """La expresión que junta todos los patrones de la lista.

    Args:
        path: El JSON con ``patterns`` (expresiones que Python y JavaScript
            leen igual).

    Returns:
        Una sola expresión, sin distinguir mayúsculas.
    """
    patterns: list[str] = json.loads(path.read_text(encoding="utf-8"))["patterns"]
    return re.compile("|".join(patterns), re.IGNORECASE)


# Lo que no puede leer un analista: el nombre de un servicio o de un modelo,
# «IA», «motor», tokens o dinero.
TECHNICAL_WORDS = _load(TECHNICAL_WORDS_FILE)
