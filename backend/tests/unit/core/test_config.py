"""La configuración de OpenAI (F7): sin llave (motor o análisis) o más de 60 min no arranca."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings

FAKE_KEY = "llave-de-prueba-de-openai"


def settings(**values: Any) -> Settings:
    # Explícito: el .env de la máquina puede pedir otro motor o traer llaves.
    base: dict[str, Any] = {
        "transcriber": "fixture",
        "summarizer": "extractive",
        "openai_api_key": None,
    }
    return Settings(postgres_password="x", auth_mode="dev", **{**base, **values})


def test_openai_sin_llave_no_arranca() -> None:
    with pytest.raises(ValidationError, match="TRANSCRIBER=openai necesita OPENAI_API_KEY"):
        settings(transcriber="openai")
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        settings(transcriber="openai", openai_api_key="")
    configured = settings(transcriber="openai", openai_api_key=FAKE_KEY)
    assert configured.openai_transcribe_mode == "hybrid"
    assert configured.transcription_hints is True
    # El análisis con IA también la pide.
    with pytest.raises(ValidationError, match="SUMMARIZER=openai necesita OPENAI_API_KEY"):
        settings(summarizer="openai")
    analysis = settings(summarizer="openai", openai_api_key=FAKE_KEY)
    assert (analysis.openai_analysis_model, analysis.openai_analysis_effort) == (
        "gpt-6-luna",
        "low",
    )
    with pytest.raises(ValidationError):
        settings(summarizer="openai", openai_api_key=FAKE_KEY, openai_analysis_effort="max")


def test_openai_con_mas_de_60_minutos_no_arranca() -> None:
    with pytest.raises(ValidationError, match="hasta 60 minutos"):
        settings(transcriber="openai", openai_api_key=FAKE_KEY, audio_max_minutes=61)
    assert settings(transcriber="openai", openai_api_key=FAKE_KEY, audio_max_minutes=60)
    # Los demás motores conservan su tope.
    assert settings(transcriber="fixture", audio_max_minutes=120).audio_max_minutes == 120


def test_topes_de_pistas_y_simultaneas() -> None:
    with pytest.raises(ValidationError):
        settings(openai_max_keywords=201)
    with pytest.raises(ValidationError):
        settings(openai_max_concurrency=0)
    with pytest.raises(ValidationError):
        settings(openai_transcribe_mode="otro")


def test_la_llave_no_sale_en_repr() -> None:
    configured = settings(transcriber="openai", openai_api_key=FAKE_KEY)

    assert FAKE_KEY not in repr(configured)
    assert FAKE_KEY not in str(configured.model_dump())
    assert configured.openai_api_key is not None
    assert configured.openai_api_key.get_secret_value() == FAKE_KEY
