"""La lista de palabras del método (``app.domain.technical_words``).

Una sola lista, en ``technical_words.json``, para todo lo que revisa que el
analista no lea cómo ni con qué se hizo algo (regla de Benji,
11-12/12/2026): ``shown_error``, la guarda de los reportes y la de la
pantalla (``frontend/src/ui/texts.guard.test.tsx``, que lee el mismo
archivo). Aquí se prueba que la expresión sale del archivo y que atrapa sus
ejemplos.
"""

import json
import re

import pytest

from app.domain.technical_words import TECHNICAL_WORDS, TECHNICAL_WORDS_FILE

_WORDS = json.loads(TECHNICAL_WORDS_FILE.read_text(encoding="utf-8"))


def test_la_expresion_sale_del_archivo() -> None:
    assert TECHNICAL_WORDS.pattern == "|".join(_WORDS["patterns"])
    assert TECHNICAL_WORDS.flags & re.IGNORECASE


@pytest.mark.parametrize("said", _WORDS["caught"])
def test_atrapa_lo_que_no_se_dice(said: str) -> None:
    assert TECHNICAL_WORDS.search(said), said


@pytest.mark.parametrize("said", _WORDS["allowed"])
def test_deja_pasar_lo_neutro(said: str) -> None:
    assert TECHNICAL_WORDS.search(said) is None, said


@pytest.mark.parametrize(
    "said",
    [
        # Lo que dejaba pasar la lista de antes (revisión del 14/12/2026):
        # el plural, los motores que se pueden configurar, el modelo de
        # Whisper, los tokens, el dinero sin cifra y la abreviatura.
        "Los motores de hoy",
        "según los modelos",
        "ElevenLabs (scribe_v1)",
        "large-v3-turbo",
        "1,200 tokens",
        "gratis",
        "de pago",
        "Claude",
        "Ollama",
        "I.A.",
        "claude/haiku",
        'class="tr-ai-temas"',
    ],
)
def test_atrapa_lo_que_antes_se_escapaba(said: str) -> None:
    assert TECHNICAL_WORDS.search(said), said
