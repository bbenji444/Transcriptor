"""Motores de transcripción con servidores falsos: nunca llaman a la nube.

Las respuestas siguen el formato documentado de AssemblyAI y ElevenLabs con
textos inventados (CLAUDE.md §7). Whisper se prueba con un modelo falso.
"""

import array
import io
import json
import math
import sys
import types
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any, ClassVar

import httpx2
import pytest

from app.adapters.transcription import (
    build_transcriber,
    transcriber_name,
    transcriber_separates_speakers,
    whisper_local,
)
from app.adapters.transcription.assemblyai import AssemblyAITranscriber
from app.adapters.transcription.cloud import CloudOptions
from app.adapters.transcription.elevenlabs import ElevenLabsTranscriber
from app.adapters.transcription.fixture import SIMULATED_TEXT, FixtureTranscriber, fingerprint
from app.adapters.transcription.openai import OpenAITranscriber
from app.adapters.transcription.whisper_local import WhisperLocalTranscriber, decode_audio
from app.application.ports.transcriber import AudioInput
from app.core.config import Settings
from app.domain.transcription import TranscriberUnavailableError, TranscriptionFailedError

pytestmark = pytest.mark.anyio

AUDIO = AudioInput(b"RIFF-audio-de-prueba", "audio.wav", "audio/wav")
KEY = "llave-de-prueba"
Handler = Callable[[httpx2.Request], httpx2.Response]


def client_with(handler: Handler) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(handler))


# --- fixture -------------------------------------------------------------------


async def test_fixture_lee_el_json_de_la_huella(tmp_path: Path) -> None:
    data = {
        "language": "es",
        "duration_seconds": 4.5,
        "segments": [
            {"speaker": "A", "start": 0, "end": 2, "text": "¿Ya está el pollo?"},
            {"speaker": "B", "start": 2.2, "end": 4.5, "text": "Mañana."},
        ],
    }
    (tmp_path / f"{fingerprint(AUDIO.content)}.json").write_text(json.dumps(data), "utf-8")

    transcript = await FixtureTranscriber(tmp_path).transcribe(AUDIO)

    assert transcript.text == "¿Ya está el pollo? Mañana."
    assert transcript.speakers == ("A", "B")
    assert transcript.duration_seconds == 4.5
    assert transcript.engine == "fixture"


async def test_fixture_sin_json_dice_que_es_simulacion(tmp_path: Path) -> None:
    transcript = await FixtureTranscriber(tmp_path).transcribe(AUDIO)

    assert transcript.text == SIMULATED_TEXT


async def test_fixture_rechaza_audio_vacio_y_json_roto(tmp_path: Path) -> None:
    with pytest.raises(TranscriptionFailedError):
        await FixtureTranscriber(tmp_path).transcribe(AudioInput(b"", "a.wav", "audio/wav"))
    (tmp_path / f"{fingerprint(AUDIO.content)}.json").write_text("{", "utf-8")
    with pytest.raises(TranscriptionFailedError):
        await FixtureTranscriber(tmp_path).transcribe(AUDIO)


# --- AssemblyAI ----------------------------------------------------------------


def assemblyai(handler: Handler) -> AssemblyAITranscriber:
    return AssemblyAITranscriber(
        client_with(handler),
        CloudOptions(KEY, "https://aai.test", "universal", "es", 30),
    )


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.adapters.transcription.assemblyai._POLL_SECONDS", 0)


def test_la_llave_no_sale_en_el_repr_de_las_opciones() -> None:
    options = CloudOptions("llave-inventada-123", "https://aai.test", "universal", "es", 30)

    assert "llave-inventada" not in repr(options)
    assert "aai.test" in repr(options)


async def test_assemblyai_sube_pide_espera_y_borra(no_wait: None) -> None:
    calls: list[tuple[str, str]] = []
    polls = iter(["queued", "processing", "completed"])
    sent: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append((request.method, request.url.path))
        assert request.headers["authorization"] == KEY
        if request.url.path == "/v2/upload":
            assert request.content == AUDIO.content
            return httpx2.Response(200, json={"upload_url": "https://cdn.test/privado"})
        if request.method == "POST":
            sent.update(json.loads(request.content))
            return httpx2.Response(200, json={"id": "t1", "status": "queued"})
        if request.method == "DELETE":
            return httpx2.Response(200, json={"id": "t1"})
        status = next(polls)
        if status != "completed":
            return httpx2.Response(200, json={"id": "t1", "status": status})
        return httpx2.Response(
            200,
            json={
                "id": "t1",
                "status": "completed",
                "language_code": "es",
                "audio_duration": 6,
                "utterances": [
                    {"speaker": "B", "start": 0, "end": 2500, "text": "¿Ya llegó la merca?"},
                    {"speaker": "A", "start": 2600, "end": 6000, "text": "Mañana en la bodega."},
                ],
            },
        )

    transcript = await assemblyai(handler).transcribe(
        AUDIO, ["la merca", "frase de más de seis palabras aquí mismo"]
    )

    assert [s.speaker for s in transcript.segments] == ["A", "B"]
    assert transcript.segments[1].start == 2.6
    assert transcript.duration_seconds == 6
    assert transcript.engine == "assemblyai/universal"
    assert sent["speaker_labels"] is True
    assert sent["language_code"] == "es"
    assert sent["word_boost"] == ["la merca"]
    assert calls[-1] == ("DELETE", "/v2/transcript/t1")


async def test_assemblyai_sin_hablantes_usa_el_texto(no_wait: None) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/upload":
            return httpx2.Response(200, json={"upload_url": "u"})
        if request.method == "GET":
            return httpx2.Response(
                200,
                json={
                    "status": "completed",
                    "text": "Hola.",
                    "audio_duration": 1,
                    "utterances": None,
                },
            )
        return httpx2.Response(200, json={"id": "t2"})

    transcript = await assemblyai(handler).transcribe(AUDIO)

    assert transcript.text == "Hola."


async def test_assemblyai_error_del_audio_y_aun_asi_borra(no_wait: None) -> None:
    deleted: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/upload":
            return httpx2.Response(200, json={"upload_url": "u"})
        if request.method == "DELETE":
            deleted.append(request.url.path)
            return httpx2.Response(500)
        if request.method == "GET":
            return httpx2.Response(
                200, json={"status": "error", "error": "File does not appear to contain audio"}
            )
        return httpx2.Response(200, json={"id": "t3"})

    with pytest.raises(TranscriptionFailedError):
        await assemblyai(handler).transcribe(AUDIO)
    assert deleted == ["/v2/transcript/t3"]


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, TranscriberUnavailableError),
        (503, TranscriberUnavailableError),
        (400, TranscriptionFailedError),
    ],
)
async def test_assemblyai_traduce_los_codigos(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        await assemblyai(lambda _: httpx2.Response(status)).transcribe(AUDIO)


async def test_assemblyai_sin_conexion_o_respuesta_rara() -> None:
    def offline(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("sin red", request=request)

    with pytest.raises(TranscriberUnavailableError):
        await assemblyai(offline).transcribe(AUDIO)
    with pytest.raises(TranscriberUnavailableError):
        await assemblyai(lambda _: httpx2.Response(200, text="no es json")).transcribe(AUDIO)
    with pytest.raises(TranscriberUnavailableError):
        await assemblyai(lambda _: httpx2.Response(200, json=[1])).transcribe(AUDIO)


async def test_assemblyai_se_rinde_al_pasar_el_tiempo(
    no_wait: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v2/upload":
            return httpx2.Response(200, json={"upload_url": "u"})
        if request.method == "GET":
            return httpx2.Response(200, json={"status": "processing"})
        return httpx2.Response(200, json={"id": "t4"})

    engine = assemblyai(handler)
    monkeypatch.setattr(engine, "_timeout", 0)
    with pytest.raises(TranscriberUnavailableError):
        await engine.transcribe(AUDIO)


# --- ElevenLabs ----------------------------------------------------------------


def elevenlabs(handler: Handler) -> ElevenLabsTranscriber:
    return ElevenLabsTranscriber(
        client_with(handler),
        CloudOptions(KEY, "https://el.test", "scribe_v1", "es", 30),
    )


async def test_elevenlabs_junta_palabras_por_hablante() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.headers["xi-api-key"] == KEY
        body = request.content.decode("latin-1")
        assert 'name="model_id"' in body and "scribe_v1" in body
        assert 'name="language_code"' in body and "spa" in body
        assert 'name="diarize"' in body
        words = [
            {"text": "¿Traes", "start": 0.0, "end": 0.4, "type": "word", "speaker_id": "speaker_1"},
            {"text": " ", "start": 0.4, "end": 0.45, "type": "spacing", "speaker_id": "speaker_1"},
            {
                "text": "cuernos?",
                "start": 0.45,
                "end": 1.0,
                "type": "word",
                "speaker_id": "speaker_1",
            },
            {
                "text": "(risas)",
                "start": 1.0,
                "end": 1.2,
                "type": "audio_event",
                "speaker_id": "speaker_1",
            },
            {"text": "Dos.", "start": 1.3, "end": 1.6, "type": "word", "speaker_id": "speaker_0"},
        ]
        return httpx2.Response(200, json={"language_code": "spa", "text": "x", "words": words})

    transcript = await elevenlabs(handler).transcribe(AUDIO, ["ignorada"])

    assert [(s.speaker, s.text) for s in transcript.segments] == [
        ("A", "¿Traes cuernos?"),
        ("B", "Dos."),
    ]
    assert transcript.duration_seconds == 1.6
    assert transcript.engine == "elevenlabs/scribe_v1"


async def test_elevenlabs_sin_palabras_usa_el_texto() -> None:
    transcript = await elevenlabs(
        lambda _: httpx2.Response(200, json={"text": " Hola. "})
    ).transcribe(AUDIO)

    assert transcript.text == "Hola."


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (403, TranscriberUnavailableError),
        (502, TranscriberUnavailableError),
        (422, TranscriptionFailedError),
    ],
)
async def test_elevenlabs_traduce_los_codigos(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        await elevenlabs(lambda _: httpx2.Response(status)).transcribe(AUDIO)


async def test_elevenlabs_sin_conexion_o_respuesta_rara() -> None:
    def offline(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("lento", request=request)

    with pytest.raises(TranscriberUnavailableError):
        await elevenlabs(offline).transcribe(AUDIO)
    with pytest.raises(TranscriberUnavailableError):
        await elevenlabs(lambda _: httpx2.Response(200, text="<html>")).transcribe(AUDIO)


# --- Whisper local -------------------------------------------------------------


class FakePiece:
    def __init__(self, start: float, end: float, text: str) -> None:
        self.start, self.end, self.text = start, end, text


class FakeWhisperModel:
    created: ClassVar[list[dict[str, Any]]] = []
    prompts: ClassVar[list[str | None]] = []

    def __init__(self, name: str, **options: Any) -> None:
        self.created.append({"name": name, **options})

    def transcribe(self, audio: Any, **options: Any) -> tuple[list[FakePiece], Any]:
        self.prompts.append(options.get("initial_prompt"))
        if audio == b"roto":
            raise RuntimeError("Whisper falló")
        pieces = [FakePiece(0, 1.5, " Ya llegó la merca. "), FakePiece(1.5, 2, "  ")]
        return pieces, types.SimpleNamespace(language="es", duration=2.0)


@pytest.fixture
def fake_whisper(monkeypatch: pytest.MonkeyPatch) -> type[FakeWhisperModel]:
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeWhisperModel  # type: ignore[attr-defined]  # módulo falso armado a mano
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    # Sin decodificar: el modelo falso recibe los bytes tal cual.
    monkeypatch.setattr(whisper_local, "decode_audio", lambda content: content)
    FakeWhisperModel.created = []
    FakeWhisperModel.prompts = []
    return FakeWhisperModel


def whisper() -> WhisperLocalTranscriber:
    return WhisperLocalTranscriber("small", compute_type="int8", language="es", download_dir=None)


async def test_whisper_un_hablante_y_el_modelo_se_carga_una_vez(
    fake_whisper: type[FakeWhisperModel],
) -> None:
    engine = whisper()

    first = await engine.transcribe(AUDIO, ["la merca", "el pollo"])
    await engine.transcribe(AUDIO)

    assert [(s.speaker, s.text) for s in first.segments] == [("A", "Ya llegó la merca.")]
    assert first.duration_seconds == 2.0
    assert first.engine == "whisper/small"
    assert len(fake_whisper.created) == 1
    assert fake_whisper.created[0]["device"] == "cpu"
    assert fake_whisper.prompts == ["la merca, el pollo", None]


async def test_whisper_audio_danado(fake_whisper: type[FakeWhisperModel]) -> None:
    with pytest.raises(TranscriptionFailedError):
        await whisper().transcribe(AudioInput(b"roto", "a.wav", "audio/wav"))


async def test_whisper_archivo_que_no_se_decodifica(
    fake_whisper: type[FakeWhisperModel], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(content: bytes) -> Any:
        raise ValueError(content.decode())

    monkeypatch.setattr(whisper_local, "decode_audio", broken)

    with pytest.raises(TranscriptionFailedError, match="dañado"):
        await whisper().transcribe(AUDIO)


def test_whisper_decodifica_a_16_khz_mono() -> None:
    # Necesita numpy, que viene con el extra «whisper» (make comparar-motores).
    pytest.importorskip("numpy")
    rate = 8000
    samples = [round(8000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(rate)]
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(array.array("h", [v for s in samples for v in (s, s)]).tobytes())

    decoded = decode_audio(buffer.getvalue())

    assert decoded.dtype.name == "float32"
    assert abs(len(decoded) - 16_000) < 100
    assert float(abs(decoded).max()) <= 1.0
    with pytest.raises(ValueError, match="decodificar"):
        decode_audio(b"esto no es audio")


async def test_whisper_sin_instalar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "faster_whisper", None)

    with pytest.raises(TranscriberUnavailableError) as caught:
        await whisper().transcribe(AUDIO)
    assert "no está instalado" in caught.value.detail


async def test_whisper_modelo_que_no_carga(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: object, **__: object) -> None:
        raise OSError("sin espacio")

    module = types.ModuleType("faster_whisper")
    module.WhisperModel = broken  # type: ignore[attr-defined]  # módulo falso armado a mano
    monkeypatch.setitem(sys.modules, "faster_whisper", module)

    with pytest.raises(TranscriberUnavailableError) as caught:
        await whisper().transcribe(AUDIO)
    assert "No se pudo cargar" in caught.value.detail


# --- elegir el motor -------------------------------------------------------------


def settings(**values: Any) -> Settings:
    # Explícito: el .env de la máquina puede pedir otro motor o traer llaves.
    base: dict[str, Any] = {
        "transcriber": "fixture",
        "summarizer": "extractive",
        "assemblyai_api_key": None,
        "elevenlabs_api_key": None,
        "openai_api_key": None,
        "fixture_transcripts_dir": None,
        "transcriber_fallback": "",
    }
    return Settings(postgres_password="x", auth_mode="dev", **{**base, **values})


def test_elige_el_motor_de_la_configuracion(tmp_path: Path) -> None:
    client = client_with(lambda _: httpx2.Response(200))

    assert isinstance(build_transcriber(settings()), FixtureTranscriber)
    assert isinstance(
        build_transcriber(settings(fixture_transcripts_dir=str(tmp_path))), FixtureTranscriber
    )
    assert isinstance(
        build_transcriber(settings(transcriber="whisper_local")), WhisperLocalTranscriber
    )
    assert isinstance(
        build_transcriber(settings(transcriber="assemblyai", assemblyai_api_key=KEY), client),
        AssemblyAITranscriber,
    )
    assert isinstance(
        build_transcriber(settings(transcriber="elevenlabs", elevenlabs_api_key=KEY), client),
        ElevenLabsTranscriber,
    )
    assert isinstance(
        build_transcriber(settings(), engine="whisper_local"), WhisperLocalTranscriber
    )


def test_motor_en_la_nube_sin_llave_o_sin_cliente() -> None:
    with pytest.raises(ValueError, match="ASSEMBLYAI_API_KEY"):
        settings(transcriber="assemblyai")
    with pytest.raises(ValueError, match="ELEVENLABS_API_KEY"):
        build_transcriber(
            settings(), client_with(lambda _: httpx2.Response(200)), engine="elevenlabs"
        )
    with pytest.raises(ValueError, match="cliente HTTP"):
        build_transcriber(settings(), engine="assemblyai")
    with pytest.raises(ValueError, match="desconocido"):
        build_transcriber(settings(), client_with(lambda _: httpx2.Response(200)), engine="otro")


def test_fabrica_openai() -> None:
    client = client_with(lambda _: httpx2.Response(200))

    engine = build_transcriber(
        settings(transcriber="openai", openai_api_key=KEY, openai_transcribe_mode="diarize"),
        client,
    )

    assert isinstance(engine, OpenAITranscriber)
    assert engine.name == "openai/gpt-4o-transcribe-diarize"
    with pytest.raises(ValueError, match="cliente HTTP"):
        build_transcriber(settings(transcriber="openai", openai_api_key=KEY))


@pytest.mark.parametrize(
    "values",
    [
        {"transcriber": "fixture"},
        {"transcriber": "whisper_local", "whisper_model": "small"},
        {"transcriber": "assemblyai", "assemblyai_api_key": KEY},
        {"transcriber": "elevenlabs", "elevenlabs_api_key": KEY},
        {"transcriber": "openai", "openai_api_key": KEY},
        {"transcriber": "openai", "openai_api_key": KEY, "openai_transcribe_mode": "diarize"},
        {"transcriber": "openai", "openai_api_key": KEY, "openai_transcribe_mode": "text"},
    ],
)
def test_transcriber_name_igual_al_del_motor(values: dict[str, Any]) -> None:
    configured = settings(**values)
    client = client_with(lambda _: httpx2.Response(200))

    assert transcriber_name(configured) == build_transcriber(configured, client).name


@pytest.mark.parametrize(
    ("values", "separates"),
    [
        ({"transcriber": "fixture"}, False),
        ({"transcriber": "whisper_local"}, False),
        ({"transcriber": "assemblyai", "assemblyai_api_key": KEY}, True),
        ({"transcriber": "elevenlabs", "elevenlabs_api_key": KEY}, True),
        ({"transcriber": "openai", "openai_api_key": KEY}, True),
        (
            {"transcriber": "openai", "openai_api_key": KEY, "openai_transcribe_mode": "diarize"},
            True,
        ),
        ({"transcriber": "openai", "openai_api_key": KEY, "openai_transcribe_mode": "text"}, False),
    ],
)
def test_que_motores_separan_hablantes(values: dict[str, Any], separates: bool) -> None:
    assert transcriber_separates_speakers(settings(**values)) is separates


def test_fabrica_openai_sin_llave_no_arranca() -> None:
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        settings(transcriber="openai")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        build_transcriber(settings(), client_with(lambda _: httpx2.Response(200)), engine="openai")
