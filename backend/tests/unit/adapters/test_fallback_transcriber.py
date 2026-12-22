"""El motor con respaldo (ADR-0015), con motores falsos: nunca llama a la nube."""

from collections.abc import Sequence
from typing import Any

import pytest

from app.adapters.openai.client import OpenAIError, OpenAIFailure
from app.adapters.transcription import build_transcriber
from app.adapters.transcription.fallback import FallbackTranscriber
from app.adapters.transcription.fixture import FixtureTranscriber
from app.adapters.transcription.openai import _translate
from app.adapters.transcription.whisper_local import WhisperLocalTranscriber
from app.application.ports.transcriber import AudioInput, StageCallback
from app.core.config import Settings
from app.domain.transcription import (
    Segment,
    TranscriberNoCreditError,
    TranscriberUnavailableError,
    Transcript,
)

pytestmark = pytest.mark.anyio

AUDIO = AudioInput(b"RIFF-audio-de-prueba", "audio.wav", "audio/wav")


class _Engine:
    """Un motor falso: contesta un texto o lanza el error que se le dé."""

    def __init__(self, name: str, error: Exception | None = None) -> None:
        self.name = name
        self.calls: list[tuple[str, ...]] = []
        self._error = error

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        del audio, on_diarizing
        self.calls.append(tuple(hints))
        if self._error is not None:
            raise self._error
        return Transcript((Segment("A", 0.0, 1.0, "texto inventado"),), "es", 1.0, self.name)


async def test_con_saldo_transcribe_el_principal_y_el_respaldo_no_se_toca() -> None:
    primary, backup = _Engine("principal"), _Engine("respaldo")
    result = await FallbackTranscriber(primary, backup).transcribe(AUDIO, ["clave"])
    assert result.engine == "principal"
    assert backup.calls == []


async def test_sin_saldo_transcribe_el_respaldo_con_las_mismas_pistas() -> None:
    primary = _Engine("principal", TranscriberNoCreditError(detail="sin saldo"))
    backup = _Engine("respaldo")
    motor = FallbackTranscriber(primary, backup)
    result = await motor.transcribe(AUDIO, ["clave"])
    # El texto guardado dice quién lo hizo de verdad.
    assert result.engine == "respaldo"
    assert backup.calls == [("clave",)]
    assert motor.name == "principal"


async def test_otra_falla_del_principal_no_usa_el_respaldo() -> None:
    primary = _Engine("principal", TranscriberUnavailableError(detail="red caída"))
    backup = _Engine("respaldo")
    with pytest.raises(TranscriberUnavailableError):
        await FallbackTranscriber(primary, backup).transcribe(AUDIO)
    assert backup.calls == []


async def test_cada_audio_pregunta_primero_al_principal() -> None:
    primary = _Engine("principal", TranscriberNoCreditError(detail="sin saldo"))
    motor = FallbackTranscriber(primary, _Engine("respaldo"))
    await motor.transcribe(AUDIO)
    await motor.transcribe(AUDIO)
    # No recuerda la falta de saldo: al recargar la cuenta vuelve solo.
    assert len(primary.calls) == 2


def test_openai_sin_saldo_se_traduce_al_error_que_activa_el_respaldo() -> None:
    assert isinstance(_translate(OpenAIError(OpenAIFailure.NO_CREDIT)), TranscriberNoCreditError)
    por_velocidad = _translate(OpenAIError(OpenAIFailure.RATE_LIMIT))
    assert not isinstance(por_velocidad, TranscriberNoCreditError)


def _settings(**values: Any) -> Settings:
    base: dict[str, Any] = {
        "transcriber": "fixture",
        "summarizer": "extractive",
        "openai_api_key": None,
        "fixture_transcripts_dir": None,
        "transcriber_fallback": "",
    }
    return Settings(postgres_password="x", auth_mode="dev", **{**base, **values})


def test_la_fabrica_envuelve_el_motor_solo_si_hay_respaldo() -> None:
    assert isinstance(build_transcriber(_settings()), FixtureTranscriber)
    con_respaldo = build_transcriber(_settings(transcriber_fallback="whisper_local"))
    assert isinstance(con_respaldo, FallbackTranscriber)
    # Si el respaldo es el mismo motor, no hay nada que envolver.
    mismo = _settings(transcriber="whisper_local", transcriber_fallback="whisper_local")
    assert isinstance(build_transcriber(mismo), WhisperLocalTranscriber)
