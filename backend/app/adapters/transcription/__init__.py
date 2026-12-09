"""Motores de transcripción (especificación §7, ADR-0002).

``build_transcriber`` elige uno según ``TRANSCRIBER``:

- ``fixture``: transcripciones guardadas (pruebas y desarrollo sin llaves);
- ``whisper_local``: Whisper en la propia máquina (``uv sync --extra whisper``);
- ``assemblyai`` y ``elevenlabs``: en la nube, con su llave en el ``.env``.

No hace: nada fuera de elegir; cada motor vive en su archivo.
"""

from pathlib import Path

import httpx2
from pydantic import SecretStr

from app.adapters.transcription.assemblyai import AssemblyAITranscriber
from app.adapters.transcription.cloud import CloudOptions
from app.adapters.transcription.elevenlabs import ElevenLabsTranscriber
from app.adapters.transcription.fixture import FixtureTranscriber
from app.adapters.transcription.whisper_local import WhisperLocalTranscriber
from app.application.ports.transcriber import Transcriber
from app.core.config import Settings

# Las transcripciones de los audios sintéticos de las pruebas (F2).
DEFAULT_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "transcripciones"


def _key(value: SecretStr | None, name: str) -> str:
    # La configuración ya la exige (Settings._engine_keys); última defensa.
    if value is None or not value.get_secret_value():
        msg = f"Falta {name} en .env."
        raise ValueError(msg)
    return value.get_secret_value()


def build_transcriber(
    settings: Settings, client: httpx2.AsyncClient | None = None, *, engine: str | None = None
) -> Transcriber:
    """El motor que pide la configuración (o ``engine``, para comparar motores).

    Args:
        settings: Configuración del backend.
        client: Cliente HTTP para los motores en la nube.
        engine: Otro motor en lugar de ``TRANSCRIBER``.

    Returns:
        El motor listo para transcribir.

    Raises:
        ValueError: Si el motor no existe, le falta su llave o le falta el cliente.
    """
    chosen = engine or settings.transcriber
    if chosen == "fixture":
        directory = (
            Path(settings.fixture_transcripts_dir)
            if settings.fixture_transcripts_dir
            else DEFAULT_FIXTURE_DIR
        )
        return FixtureTranscriber(directory, settings.fixture_delay_seconds)
    if chosen == "whisper_local":
        return WhisperLocalTranscriber(
            settings.whisper_model,
            compute_type=settings.whisper_compute_type,
            language=settings.transcription_language,
            download_dir=settings.whisper_download_dir,
            threads=settings.whisper_threads,
        )
    if client is None:
        msg = f"El motor {chosen} necesita un cliente HTTP."
        raise ValueError(msg)
    if chosen == "assemblyai":
        return AssemblyAITranscriber(
            client,
            CloudOptions(
                api_key=_key(settings.assemblyai_api_key, "ASSEMBLYAI_API_KEY"),
                base_url=settings.assemblyai_base_url,
                model=settings.assemblyai_model,
                language=settings.transcription_language,
                timeout_seconds=settings.transcription_timeout_seconds,
            ),
        )
    if chosen == "elevenlabs":
        return ElevenLabsTranscriber(
            client,
            CloudOptions(
                api_key=_key(settings.elevenlabs_api_key, "ELEVENLABS_API_KEY"),
                base_url=settings.elevenlabs_base_url,
                model=settings.elevenlabs_model,
                language=settings.transcription_language,
                timeout_seconds=settings.transcription_timeout_seconds,
            ),
        )
    msg = f"Motor de transcripción desconocido: {chosen}."
    raise ValueError(msg)
