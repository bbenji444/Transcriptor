"""Motores de transcripción (especificación §7, ADR-0002).

``build_transcriber`` elige uno según ``TRANSCRIBER``:

- ``fixture``: transcripciones guardadas (pruebas y desarrollo sin llaves);
- ``whisper_local``: Whisper en la propia máquina (``uv sync --extra whisper``);
- ``assemblyai``, ``elevenlabs`` y ``openai`` (F7, ADR-0007): en la nube, con
  su llave en el ``.env``.

Con ``TRANSCRIBER_FALLBACK`` el motor va envuelto en ``FallbackTranscriber``:
si el principal se queda sin saldo, transcribe el de respaldo (ADR-0015).

``transcriber_name`` dice cómo se llamará el motor sin construirlo y
``transcriber_separates_speakers`` si separa hablantes (para la pantalla).

No hace: nada fuera de elegir; cada motor vive en su archivo.
"""

from pathlib import Path

import httpx2
from pydantic import SecretStr

from app.adapters.openai.client import OpenAIClient, OpenAIOptions
from app.adapters.transcription.assemblyai import AssemblyAITranscriber
from app.adapters.transcription.cloud import CloudOptions
from app.adapters.transcription.elevenlabs import ElevenLabsTranscriber
from app.adapters.transcription.fallback import FallbackTranscriber
from app.adapters.transcription.fixture import ENGINE as FIXTURE_ENGINE
from app.adapters.transcription.fixture import FixtureTranscriber
from app.adapters.transcription.openai import (
    OpenAITranscribeOptions,
    OpenAITranscriber,
    TranscribeMode,
    mode_name,
)
from app.adapters.transcription.whisper_local import WhisperLocalTranscriber
from app.application.ports.transcriber import Transcriber
from app.core.config import Settings

# Las transcripciones de los audios sintéticos de las pruebas (F2).
DEFAULT_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "transcripciones"
_SECONDS_PER_MINUTE = 60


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
    backup = settings.transcriber_fallback
    if engine is None and backup and backup != settings.transcriber:
        return FallbackTranscriber(
            build_transcriber(settings, client, engine=settings.transcriber),
            build_transcriber(settings, client, engine=backup),
        )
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
    if chosen == "openai":
        api = OpenAIClient(
            client,
            OpenAIOptions(
                api_key=_key(settings.openai_api_key, "OPENAI_API_KEY"),
                base_url=settings.openai_base_url,
                max_concurrency=settings.openai_max_concurrency,
            ),
        )
        return OpenAITranscriber(
            api,
            OpenAITranscribeOptions(
                mode=TranscribeMode(settings.openai_transcribe_mode),
                text_model=settings.openai_transcribe_model,
                diarize_model=settings.openai_diarize_model,
                language=settings.transcription_language,
                timeout_seconds=settings.transcription_timeout_seconds,
                max_keywords=settings.openai_max_keywords,
                diarize_fallback=settings.openai_diarize_fallback,
                max_audio_seconds=settings.audio_max_minutes * _SECONDS_PER_MINUTE,
            ),
        )
    msg = f"Motor de transcripción desconocido: {chosen}."
    raise ValueError(msg)


def transcriber_name(settings: Settings) -> str:
    """El nombre que tendrá el motor de ``TRANSCRIBER`` (para la pantalla).

    No construye el motor ni necesita cliente ni llave.

    Args:
        settings: Configuración del backend.

    Returns:
        Lo mismo que dará ``name`` del motor («openai/gpt-transcribe+…»).
    """
    chosen = settings.transcriber
    if chosen == "whisper_local":
        return f"whisper/{settings.whisper_model}"
    if chosen == "assemblyai":
        return f"assemblyai/{settings.assemblyai_model}"
    if chosen == "elevenlabs":
        return f"elevenlabs/{settings.elevenlabs_model}"
    if chosen == "openai":
        return mode_name(
            TranscribeMode(settings.openai_transcribe_mode),
            settings.openai_transcribe_model,
            settings.openai_diarize_model,
        )
    return FIXTURE_ENGINE


def transcriber_separates_speakers(settings: Settings) -> bool:
    """Si el motor de ``TRANSCRIBER`` separa hablantes (para la pantalla).

    Whisper no los separa y el motor de prueba repite lo grabado. OpenAI en
    modo ``text`` tampoco; en ``hybrid`` y ``diarize`` sí, salvo que el
    diarize ya no exista y se caiga a texto (``OPENAI_DIARIZE_FALLBACK``).

    Args:
        settings: Configuración del backend.

    Returns:
        ``True`` si cada audio sale con sus hablantes.
    """
    chosen = settings.transcriber
    if chosen == "openai":
        return TranscribeMode(settings.openai_transcribe_mode) is not TranscribeMode.TEXT
    return chosen in {"assemblyai", "elevenlabs"}
