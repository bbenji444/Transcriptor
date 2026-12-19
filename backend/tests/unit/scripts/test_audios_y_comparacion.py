"""Pruebas de los scripts de la F2 y la F7: audios sintéticos, comparar motores y evaluar la IA.

Los turnos se fabrican con tonos (no hace falta la voz de Windows) y el
motor es ``fixture`` con las transcripciones que deja ``armar_audios``. OpenAI
se prueba con sus respuestas grabadas (``tests/fixtures/openai/``), sin llamar a
la nube.
"""

import array
import asyncio
import gzip
import io
import json
import math
import wave
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from app.adapters.media.recode import DecodedAudio
from app.adapters.transcription.fixture import FixtureTranscriber
from app.application.ports.transcriber import AudioInput, StageCallback
from app.core.config import Settings
from app.domain.analysis import InterestLabel
from app.domain.insight import (
    AiInsight,
    Confidence,
    ConversationSubject,
    CrimeCategory,
    SpeakerProfile,
    SpeakerRole,
)
from app.domain.transcription import Transcript, TranscriptionFailedError
from scripts import armar_audios, comparar_motores, evaluar_ia
from scripts.armar_audios import EDGE_SECONDS, PHONE_RATE, SOURCE_RATE, build_guion, read_wav
from scripts.comparar_motores import (
    EngineRun,
    compare,
    find_samples,
    load_guiones,
    render,
    run_engine,
)
from scripts.costo_openai import Spend, UsageMeter, analysis_spend, transcription_spend
from tests.unit.adapters.test_openai_analyst import BODEGA, cuota

GUION = {
    "id": "99-prueba",
    "title": "Prueba",
    "topic": "narcotráfico",
    "note": "Inventado.",
    "turns": [
        {"speaker": "A", "voice": "Pablo", "text": "¿Ya llegó el pollo?"},
        {"speaker": "B", "voice": "Laura", "text": "Ya está en la bodega."},
    ],
    "keywords": ["el pollo", "bodega"],
}


def tone(seconds: float, rate: int = SOURCE_RATE, silence: float = 0.2) -> bytes:
    """Un WAV con silencio, un tono de 440 Hz y silencio otra vez."""
    quiet = [0] * int(silence * rate)
    sound = [
        round(8000 * math.sin(2 * math.pi * 440 * n / rate)) for n in range(int(seconds * rate))
    ]
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(array.array("h", quiet + sound + quiet).tobytes())
    return buffer.getvalue()


def prepare(tmp_path: Path, guion: dict[str, Any] = GUION) -> dict[str, Path]:
    dirs = {name: tmp_path / name for name in ("guiones", "raw", "audios", "transcripciones")}
    for directory in dirs.values():
        directory.mkdir(exist_ok=True)
    (dirs["guiones"] / f"{guion['id']}.json").write_text(json.dumps(guion), encoding="utf-8")
    turns_dir = dirs["raw"] / guion["id"]
    turns_dir.mkdir(exist_ok=True)
    for number, _ in enumerate(guion["turns"], start=1):
        (turns_dir / f"{number:02d}.wav").write_bytes(tone(0.5))
    return dirs


def build(dirs: dict[str, Path]) -> None:
    for path in dirs["guiones"].glob("*.json"):
        build_guion(path, dirs["raw"], dirs["audios"], dirs["transcripciones"])


def settings(**values: Any) -> Settings:
    base: dict[str, Any] = {
        "transcriber": "fixture",
        "summarizer": "extractive",
        "assemblyai_api_key": None,
        "elevenlabs_api_key": None,
        "openai_api_key": None,
        "fixture_transcripts_dir": None,
    }
    return Settings(postgres_password="x", auth_mode="dev", **{**base, **values})


# --- armar_audios ---------------------------------------------------------------------


def test_arma_la_llamada_limpia_y_la_de_telefono_con_su_transcripcion(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)

    line = build_guion(
        dirs["guiones"] / "99-prueba.json", dirs["raw"], dirs["audios"], dirs["transcripciones"]
    )

    assert line.startswith("99-prueba: 2 turnos")
    with wave.open(str(dirs["audios"] / "99-prueba.wav"), "rb") as clean:
        assert clean.getframerate() == SOURCE_RATE
        clean_seconds = clean.getnframes() / SOURCE_RATE
    with wave.open(str(dirs["audios"] / "99-prueba-telefono.wav"), "rb") as phone:
        assert phone.getframerate() == PHONE_RATE
        assert phone.getnframes() / PHONE_RATE == pytest.approx(clean_seconds, abs=0.01)
    transcripts = [
        json.loads(p.read_text(encoding="utf-8")) for p in dirs["transcripciones"].glob("*.json")
    ]
    assert len(transcripts) == 2
    segments = transcripts[0]["segments"]
    assert [s["speaker"] for s in segments] == ["A", "B"]
    # El silencio de cada turno se recorta: el primero empieza justo tras la entrada.
    assert segments[0]["start"] == EDGE_SECONDS
    assert segments[0]["end"] == pytest.approx(EDGE_SECONDS + 0.5, abs=0.01)
    assert segments[1]["start"] > segments[0]["end"]


@pytest.mark.anyio
async def test_el_motor_de_prueba_reconoce_los_audios_armados(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    transcriber = FixtureTranscriber(dirs["transcripciones"])

    for path in dirs["audios"].glob("*.wav"):
        transcript = await transcriber.transcribe(
            AudioInput(path.read_bytes(), "x.wav", "audio/wav")
        )
        assert transcript.text == "¿Ya llegó el pollo? Ya está en la bodega."


def test_al_rehacer_un_guion_borra_las_transcripciones_viejas(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    old = dirs["transcripciones"] / "vieja.json"
    old.write_text(json.dumps({"script": "99-prueba", "segments": []}), encoding="utf-8")
    other = dirs["transcripciones"] / "otra.json"
    other.write_text(json.dumps({"script": "01-otro", "segments": []}), encoding="utf-8")
    (dirs["transcripciones"] / "rota.json").write_text("{", encoding="utf-8")

    build(dirs)

    assert not old.exists()
    assert other.exists()
    assert len(list(dirs["transcripciones"].glob("*.json"))) == 4


def test_falta_un_turno(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    (dirs["raw"] / "99-prueba" / "02.wav").unlink()

    with pytest.raises(FileNotFoundError, match="sintetizar_guiones"):
        build(dirs)


def test_rechaza_un_wav_de_otro_formato(tmp_path: Path) -> None:
    path = tmp_path / "ocho.wav"
    path.write_bytes(tone(0.1, rate=PHONE_RATE))

    with pytest.raises(ValueError, match="16000"):
        read_wav(path)


def test_un_turno_en_silencio_queda_vacio() -> None:
    assert len(armar_audios.trim(array.array("h", [0, 5, -3]))) == 0


def test_el_script_arma_todos_los_guiones(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dirs = prepare(tmp_path)

    code = armar_audios.main(
        [
            "--guiones", str(dirs["guiones"]),
            "--raw", str(dirs["raw"]),
            "--salida", str(dirs["audios"]),
            "--transcripciones", str(dirs["transcripciones"]),
        ]
    )  # fmt: skip

    assert code == 0
    assert "99-prueba: 2 turnos" in capsys.readouterr().out


# --- comparar_motores -----------------------------------------------------------------


class BrokenTranscriber:
    name = "roto/1"

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        del audio, hints, on_diarizing
        msg = "No se pudo."
        raise TranscriptionFailedError(msg)


@pytest.mark.anyio
async def test_el_motor_de_prueba_saca_cero_errores(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))

    run = await run_engine(FixtureTranscriber(dirs["transcripciones"]), samples, [], warmup=True)

    assert [s.variant for s in samples] == ["limpio", "teléfono"]
    assert run.warmup_seconds is not None
    assert [r.wer for r in run.results] == [0.0, 0.0]
    assert all(r.keywords_found == ("el pollo", "bodega") for r in run.results)
    assert all(r.speakers == 2 for r in run.results)
    assert all(r.missing_keywords == () for r in run.results)


@pytest.mark.anyio
async def test_cuenta_los_errores_de_un_motor(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))

    failed = await run_engine(BrokenTranscriber(), samples, [], warmup=False)
    skipped = await run_engine(BrokenTranscriber(), samples, [], warmup=True)

    assert [r.error for r in failed.results] == ["No se pudo.", "No se pudo."]
    assert "todos los audios fallaron" in render([failed], {})
    assert skipped.skipped == "No se pudo."
    assert skipped.results == []


@pytest.mark.anyio
async def test_no_llama_a_la_nube_sin_llave_ni_permiso(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))
    config = settings(
        fixture_transcripts_dir=str(dirs["transcripciones"]),
        elevenlabs_api_key=SecretStr("llave-de-prueba"),
        transcriber="elevenlabs",
    )

    runs = await compare(
        ["fixture", "assemblyai", "elevenlabs"], samples, config, threads=[0], cloud=False
    )

    assert [run.label for run in runs] == ["fixture", "assemblyai", "elevenlabs"]
    assert runs[1].skipped == "Pendiente: falta ASSEMBLYAI_API_KEY en .env."
    assert runs[2].skipped is not None
    assert "--nube" in runs[2].skipped
    table = render(runs, {"Fecha": "hoy"})
    assert "- **Fecha:** hoy" in table
    assert "| fixture | 0.0 % | 0.0 % | 100.0 % | 100.0 % | 4/4 (100.0 %) | 2/2 |" in table
    assert "| 99-prueba (teléfono) |" in table


@pytest.mark.anyio
async def test_whisper_hace_una_pasada_por_cada_numero_de_hilos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))
    threads_seen: list[int] = []

    def fake_build(config: Settings, client: object, *, engine: str) -> FixtureTranscriber:
        del client, engine
        threads_seen.append(config.whisper_threads)
        return FixtureTranscriber(dirs["transcripciones"])

    monkeypatch.setattr(comparar_motores, "build_transcriber", fake_build)

    runs = await compare(["whisper_local"], samples, settings(), threads=[4, 0], cloud=False)

    assert threads_seen == [4, 0]
    assert [run.label for run in runs] == ["fixture (4 hilos)", "fixture (todos los hilos)"]
    assert all(run.engine == "whisper_local" for run in runs)
    assert all(run.warmup_seconds is not None for run in runs)


def test_el_script_escribe_la_tabla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    output = tmp_path / "comparacion.md"
    config = settings(fixture_transcripts_dir=str(dirs["transcripciones"]))
    monkeypatch.setattr(comparar_motores, "get_settings", lambda: config)

    code = comparar_motores.main(
        [
            "--motores", "fixture",
            "--audios", str(dirs["audios"]),
            "--guiones", str(dirs["guiones"]),
            "--salida", str(output),
        ]
    )  # fmt: skip

    assert code == 0
    assert "| fixture | 0.0 % | 0.0 % |" in output.read_text(encoding="utf-8")
    assert "Tabla en" in capsys.readouterr().out


def test_sin_audios_avisa(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dirs = prepare(tmp_path)

    code = comparar_motores.main(
        ["--audios", str(dirs["audios"]), "--guiones", str(dirs["guiones"])]
    )

    assert code == 1
    assert "audios-sinteticos" in capsys.readouterr().out


def test_rechaza_un_motor_desconocido() -> None:
    with pytest.raises(SystemExit):
        comparar_motores.main(["--motores", "fixture,otro"])


def test_un_motor_sin_resultados_no_tiene_detalle() -> None:
    table = render([EngineRun(engine="x", label="x", skipped="Pendiente.")], {})

    assert "| x | — | — | — | — | — | — | — | — | — | — | Pendiente. |" in table
    assert "### x" not in table


# --- OpenAI en comparar_motores (F7) ---------------------------------------------------

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"
OPENAI_FIXTURES = FIXTURES_DIR / "openai"
REAL_GUIONES = FIXTURES_DIR / "guiones"
REAL_TRANSCRIPTS = FIXTURES_DIR / "transcripciones"


def recorded(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((OPENAI_FIXTURES / name).read_text(encoding="utf-8"))
    return data


def as_stream(reply: dict[str, Any]) -> bytes:
    """Una respuesta grabada del diarize como llega en stream (SSE): frases, final y [DONE]."""
    events = [{**segment, "type": "transcript.text.segment"} for segment in reply["segments"]]
    events.append({"type": "transcript.text.done", "text": reply["text"], "usage": reply["usage"]})
    lines = [f"data: {json.dumps(event)}\n\n" for event in events] + ["data: [DONE]\n\n"]
    return "".join(lines).encode()


class HintsSeen:
    """Un motor de prueba que anota las pistas que recibe."""

    def __init__(self, inner: FixtureTranscriber, seen: list[tuple[str, ...]]) -> None:
        self._inner = inner
        self._seen = seen
        self.name = inner.name

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        self._seen.append(tuple(hints))
        return await self._inner.transcribe(audio, hints, on_diarizing=on_diarizing)


@pytest.mark.anyio
async def test_variantes_openai_y_su_llave(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))
    variants = ["openai", "openai_diarize", "openai_texto"]

    without_key = await compare(variants, samples, settings(), threads=[0], cloud=True)

    assert [run.skipped for run in without_key] == ["Pendiente: falta OPENAI_API_KEY en .env."] * 3
    built: list[tuple[str, str]] = []

    def fake_build(config: Settings, client: object, *, engine: str) -> FixtureTranscriber:
        del client
        built.append((engine, config.openai_transcribe_mode))
        return FixtureTranscriber(dirs["transcripciones"])

    monkeypatch.setattr(comparar_motores, "build_transcriber", fake_build)
    config = settings(openai_api_key=SecretStr("llave-de-prueba"))

    no_cloud = await compare(variants, samples, config, threads=[0], cloud=False)
    runs = await compare(variants, samples, config, threads=[0], cloud=True)

    assert all("--nube" in (run.skipped or "") for run in no_cloud)
    assert built == [("openai", "hybrid"), ("openai", "diarize"), ("openai", "text")]
    assert [run.label for run in runs] == variants
    table = render(runs, {})
    assert "| openai_diarize | 0.0 % |" in table
    assert "1.62 USD/h · 97 USD por 60 h" in table


@pytest.mark.anyio
async def test_atribucion_en_la_tabla(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))

    run = await run_engine(FixtureTranscriber(dirs["transcripciones"]), samples, [], warmup=False)
    table = render([run], {})

    assert [r.attribution for r in run.results] == [1.0, 1.0]
    assert "| fixture | 0.0 % | 0.0 % | 100.0 % | 100.0 % |" in table
    assert "| 0.0 % | 100.0 % | 2/2 | 2/2 |" in table
    # Sin hablantes solo acierta las palabras del que más habla («Ya está en la bodega»).
    first = run.results[0].transcript
    assert first is not None
    one_speaker = replace(first, segments=tuple(replace(s, speaker="A") for s in first.segments))
    assert comparar_motores.score(samples[0], one_speaker, 1.0).attribution == pytest.approx(5 / 9)


@pytest.mark.anyio
async def test_pistas_ninguna(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))
    seen: list[tuple[str, ...]] = []

    def fake_build(config: Settings, client: object, *, engine: str) -> HintsSeen:
        del config, client, engine
        return HintsSeen(FixtureTranscriber(dirs["transcripciones"]), seen)

    monkeypatch.setattr(comparar_motores, "build_transcriber", fake_build)

    runs = await compare(
        ["fixture"], samples, settings(), threads=[0], cloud=False, hint_sets=["guiones", "ninguna"]
    )

    assert [run.label for run in runs] == ["fixture", "fixture · sin pistas"]
    assert seen == [("bodega", "el pollo"), ("bodega", "el pollo"), (), ()]
    with pytest.raises(SystemExit):
        comparar_motores.main(["--motores", "fixture", "--pistas", "guiones,otras"])


@pytest.mark.anyio
async def test_openai_mide_el_costo_con_usage(tmp_path: Path) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))[:1]
    diarize = recorded("diarize-01-bodega-telefono.json")
    text = recorded("transcribe-01-bodega-telefono.json")

    def handler(request: httpx2.Request) -> httpx2.Response:
        if b"gpt-4o-transcribe-diarize" in request.content:
            return httpx2.Response(200, content=as_stream(diarize))
        return httpx2.Response(200, json=text)

    config = settings(openai_api_key=SecretStr("llave-de-prueba"))
    runs = await compare(
        ["openai"],
        samples,
        config,
        threads=[0],
        cloud=True,
        transport=httpx2.MockTransport(handler),
    )

    expected = (transcription_spend(diarize["usage"]).usd or 0) + (
        transcription_spend(text["usage"]).usd or 0
    )
    result = runs[0].results[0]
    assert result.error is None
    assert result.cost_usd == pytest.approx(expected)
    assert result.speakers == 2
    assert f"| {expected:.4f} USD |" in render(runs, {})


@pytest.mark.anyio
async def test_un_audio_que_falla_tambien_anota_su_costo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))[:1]
    text = recorded("transcribe-01-bodega-telefono.json")
    # El híbrido cancela el texto en cuanto el diarize falla sin caída a texto
    # (esperarlo sería pagarlo de balde): el diarize falla cuando el texto ya
    # se cobró, para que haya un costo que anotar.
    measured = asyncio.Event()
    measure = UsageMeter._measure

    def measuring(meter: UsageMeter, path: str, body: bytes) -> None:
        measure(meter, path, body)
        measured.set()

    monkeypatch.setattr(UsageMeter, "_measure", measuring)

    async def handler(request: httpx2.Request) -> httpx2.Response:
        if b"gpt-4o-transcribe-diarize" in request.content:
            await asyncio.wait_for(measured.wait(), timeout=5)
            return httpx2.Response(401, json=recorded("error-401.json"))
        return httpx2.Response(200, json=text)

    config = settings(openai_api_key=SecretStr("llave-de-prueba"))
    runs = await compare(
        ["openai"],
        samples,
        config,
        threads=[0],
        cloud=True,
        transport=httpx2.MockTransport(handler),
    )

    result = runs[0].results[0]
    assert result.error == "OpenAI rechazó la llave (OPENAI_API_KEY)."
    assert result.cost_usd == pytest.approx(transcription_spend(text["usage"]).usd or 0)
    assert "| 99-prueba (limpio) |" in render(runs, {})
    assert "falló: OpenAI rechazó la llave" in render(runs, {})


def test_guarda_las_transcripciones_para_evaluar_ia(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    saved = tmp_path / "guardadas"
    config = settings(fixture_transcripts_dir=str(dirs["transcripciones"]))
    monkeypatch.setattr(comparar_motores, "get_settings", lambda: config)

    code = comparar_motores.main(
        [
            "--motores", "fixture",
            "--pistas", "ninguna",
            "--audios", str(dirs["audios"]),
            "--guiones", str(dirs["guiones"]),
            "--salida", str(tmp_path / "tabla.md"),
            "--transcripciones", str(saved),
        ]
    )  # fmt: skip

    assert code == 0
    assert "2 transcripciones" in capsys.readouterr().out
    assert "- **Pistas:** ninguna («sin pistas»)" in (tmp_path / "tabla.md").read_text("utf-8")
    items = evaluar_ia.load_transcripts(saved / "fixture-sin-pistas", load_guiones(dirs["guiones"]))
    assert [item.name for item in items] == ["99-prueba (limpio)", "99-prueba (teléfono)"]
    assert items[0].segments[0].text == "¿Ya llegó el pollo?"


def test_la_tabla_dice_los_modelos_de_openai(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dirs = prepare(tmp_path)
    build(dirs)
    output = tmp_path / "tabla.md"
    monkeypatch.setattr(comparar_motores, "get_settings", settings)

    code = comparar_motores.main(
        [
            "--motores", "openai",
            "--audios", str(dirs["audios"]),
            "--guiones", str(dirs["guiones"]),
            "--salida", str(output),
        ]
    )  # fmt: skip

    assert code == 0
    table = output.read_text(encoding="utf-8")
    assert "- **OpenAI:** texto gpt-transcribe, hablantes gpt-4o-transcribe-diarize" in table
    assert "Pendiente: falta OPENAI_API_KEY en .env." in table


def test_busca_audios_de_otro_tipo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dirs = prepare(tmp_path)
    (dirs["audios"] / "99-prueba.mp3").write_bytes(b"mp3")
    monkeypatch.setattr(comparar_motores, "decode", lambda content: DecodedAudio(content, 2.5))

    samples = find_samples(dirs["audios"], load_guiones(dirs["guiones"]))

    assert [(s.path.name, s.duration_seconds) for s in samples] == [("99-prueba.mp3", 2.5)]
    assert comparar_motores._audio(samples[0]).mime_type == "audio/mpeg"


def test_nombre_de_carpeta_de_una_pasada() -> None:
    assert comparar_motores.slug("whisper/large-v3-turbo (4 hilos)") == (
        "whisper-large-v3-turbo-4-hilos"
    )


# --- costo_openai -----------------------------------------------------------------------


def test_costo_de_transcripcion_por_duracion_y_por_fichas() -> None:
    by_time = transcription_spend({"type": "duration", "seconds": 60})
    by_tokens = transcription_spend(
        {
            "type": "tokens",
            "input_tokens": 484,
            "input_token_details": {"text_tokens": 23, "audio_tokens": 461},
            "output_tokens": 1187,
        }
    )

    assert by_time.usd == pytest.approx(0.0045)
    assert by_time.billed_seconds == 60
    # El diarize de 02-cuota (39 s): ~0.022 USD por minuto, como dice el diseño (A1).
    assert by_tokens.usd == pytest.approx((461 * 6 + 23 * 2.5 + 1187 * 10) / 1e6)
    assert (by_tokens.input_tokens, by_tokens.output_tokens) == (484, 1187)
    assert transcription_spend({"type": "otro"}).usd is None


def test_costo_del_analisis_con_cache_y_modelo_desconocido() -> None:
    usage = {
        "input_tokens": 1000,
        "input_tokens_details": {"cached_tokens": 400},
        "output_tokens": 2000,
        "output_tokens_details": {"reasoning_tokens": 300},
    }

    spend = analysis_spend("gpt-6-luna-2026-11-20", usage)

    assert spend.usd == pytest.approx((600 * 0.10 + 400 * 0.01 + 2000 * 0.50) / 1e6)
    assert spend.reasoning_tokens == 300
    assert analysis_spend("otro-modelo", usage).usd is None


def test_la_suma_sin_precio_queda_sin_precio() -> None:
    total = Spend()
    total.add(Spend(1, 0.5, input_tokens=3))
    total.add(Spend(1, None, output_tokens=4))

    assert (total.requests, total.usd, total.input_tokens, total.output_tokens) == (2, None, 3, 4)


@pytest.mark.anyio
async def test_el_medidor_solo_lee_usage_de_respuestas_buenas_de_openai() -> None:
    transcriptions, responses = "/v1/audio/transcriptions", "/v1/responses"
    duration = {"usage": {"type": "duration", "seconds": 30}}
    replies = {
        "a": (transcriptions, httpx2.Response(200, json=duration)),
        "b": (
            responses,
            httpx2.Response(
                200,
                json={"model": "gpt-6-luna", "usage": {"input_tokens": 10, "output_tokens": 20}},
            ),
        ),
        "c": ("/v1/models", httpx2.Response(200, json=duration)),
        "d": (transcriptions, httpx2.Response(200, content=b"no es json")),
        "e": (transcriptions, httpx2.Response(200, json=[1])),
        "f": (transcriptions, httpx2.Response(429, json=duration)),
        "g": (responses, httpx2.Response(200, json={"model": "gpt-6-luna"})),
    }
    meter = UsageMeter()

    def handler(request: httpx2.Request) -> httpx2.Response:
        return replies[request.url.host.split(".")[0]][1]

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler), event_hooks={"response": [meter.on_response]}
    ) as client:
        for host, (path, _) in replies.items():
            await client.post(f"https://{host}.openai.test{path}")

    spend = meter.take()
    assert spend.requests == 2
    assert spend.billed_seconds == 30
    assert spend.usd == pytest.approx(30 / 60 * 0.0045 + (10 * 0.10 + 20 * 0.50) / 1e6)
    assert meter.take().requests == 0


DIARIZE_USAGE: dict[str, Any] = {
    "type": "tokens",
    "input_tokens": 30,
    "input_token_details": {"audio_tokens": 20, "text_tokens": 10},
    "output_tokens": 5,
}


@pytest.mark.anyio
async def test_el_medidor_no_lee_el_stream_antes_que_quien_llama() -> None:
    # El diarize va en stream: leer el cuerpo en el gancho detendría la
    # petición hasta que OpenAI terminara. Su usage llega en el último evento.
    segment = {"speaker": "A", "start": 0.0, "end": 1.0, "text": "Va."}
    events: list[dict[str, Any]] = [
        {"type": "transcript.text.segment", **segment},
        {"type": "transcript.text.done", "usage": DIARIZE_USAGE},
    ]
    sent: list[str] = []
    never = asyncio.Event()

    async def body() -> AsyncIterator[bytes]:
        for event in events:
            sent.append(str(event["type"]))
            yield f"data: {json.dumps(event)}\n\n".encode()
        yield b"data: [DONE]\n\n"
        # Quien llama corta en [DONE]: lo que sigue nunca se lee.
        await never.wait()

    meter = UsageMeter()
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, content=body()))
    async with (
        asyncio.timeout(5),
        httpx2.AsyncClient(
            transport=transport, event_hooks={"response": [meter.on_response]}
        ) as client,
    ):
        request = client.build_request("POST", "https://api.openai.test/v1/audio/transcriptions")
        response = await client.send(request, stream=True)
        assert sent == []
        async for line in response.aiter_lines():
            if line == "data: [DONE]":
                break
        await response.aclose()

    spend = meter.take()
    assert sent == ["transcript.text.segment", "transcript.text.done"]
    assert spend.requests == 1
    assert spend.usd == pytest.approx(transcription_spend(DIARIZE_USAGE).usd)


@pytest.mark.anyio
async def test_el_medidor_lee_cuerpos_comprimidos_que_llegan_en_pedazos() -> None:
    packed = gzip.compress(json.dumps({"usage": {"type": "duration", "seconds": 30}}).encode())

    async def body() -> AsyncIterator[bytes]:
        yield packed[:10]
        yield packed[10:]

    meter = UsageMeter()
    transport = httpx2.MockTransport(
        lambda request: httpx2.Response(
            200,
            headers={"content-encoding": "gzip", "content-type": "application/json"},
            content=body(),
        )
    )
    async with httpx2.AsyncClient(
        transport=transport, event_hooks={"response": [meter.on_response]}
    ) as client:
        reply = await client.post("https://api.openai.test/v1/audio/transcriptions")

    assert reply.json()["usage"]["seconds"] == 30
    assert meter.take().billed_seconds == 30


# --- evaluar_ia ---------------------------------------------------------------------------


def test_evaluar_ia_sin_nube_no_llama(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        msg = f"Nadie debía llamar a {request.url.path}."
        raise AssertionError(msg)

    output = tmp_path / "evaluacion.md"
    with_key = settings(openai_api_key=SecretStr("llave-de-prueba"))
    monkeypatch.setattr(evaluar_ia, "get_settings", lambda: with_key)

    code = evaluar_ia.main(["--salida", str(output)], transport=httpx2.MockTransport(handler))

    assert code == 1
    assert "--nube" in capsys.readouterr().out
    assert not output.exists()
    monkeypatch.setattr(evaluar_ia, "get_settings", settings)
    assert evaluar_ia.main(["--salida", str(output), "--nube"]) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().out
    assert evaluar_ia.main(["--transcripciones", str(tmp_path)]) == 1
    assert "No hay transcripciones" in capsys.readouterr().out
    assert not output.exists()


def test_evaluar_ia_mide_con_la_respuesta_grabada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    reply = recorded("responses-01-bodega-low.json")
    paths: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        paths.append(request.url.path)
        assert json.loads(request.content)["store"] is False
        return httpx2.Response(200, json=reply)

    output = tmp_path / "evaluacion.md"
    config = settings(openai_api_key=SecretStr("llave-de-prueba"))
    monkeypatch.setattr(evaluar_ia, "get_settings", lambda: config)

    code = evaluar_ia.main(
        ["--salida", str(output), "--nube", "--guiones", str(REAL_GUIONES)],
        transport=httpx2.MockTransport(handler),
    )

    assert code == 0
    # Las 14 transcripciones del motor de prueba son 7 distintas (limpio y
    # teléfono iguales), más los 8 guiones que todavía no tienen audio.
    assert paths == ["/v1/responses"] * 15
    doc = output.read_text(encoding="utf-8")
    assert "- **Modelo:** gpt-6-luna" in doc
    assert "- **Transcripciones:** 7 de `transcripciones` y 8 guiones sin audio" in doc
    assert "| 01-bodega | drug_trafficking (sí; esperada drug_trafficking) |" in doc
    assert "| 06-tienda | drug_trafficking (no; esperada none) |" in doc
    assert "| 08-cruce (guion) | drug_trafficking (no; esperada human_trafficking) |" in doc
    # 01, 09 y 13 (detención: cualquier delito) y 10 (halconeo) aceptan narcotráfico.
    assert "- **Categoría correcta:** 4/15 (27 %)." in doc
    # La respuesta grabada dice «high»: fallan los dos que no tienen nada (06 y 11).
    assert "- **Valoración esperada:** 13/15 (87 %)." in doc
    assert "- **Con señales y en «none»** (categoría o valoración): 0 de 13." in doc
    # A contesta y B llama: al revés en 02-cuota, bien en los ocho nuevos.
    assert "- **Papeles correctos:** 16/18 (89 %)." in doc
    # Sus apodos no están en el texto de los guiones: se quitan y faltan 7.
    assert "- **Apodos bien puestos:** 17/24 (71 %); **apodos de más o en otra letra:** 0." in doc
    assert "- **Sugerencias que ya estaban en el diccionario:** 0." in doc
    assert "| Descartado | Ecos del reloj | Claves del guion |" in doc
    assert "| Valoración IA | Papeles | Apodos (de más) |" in doc
    assert "| high (sí) | 2/2 | 1/2 (0) |" in doc
    assert "766/1184 (97)" in doc
    assert "Tabla en" in capsys.readouterr().out
    # Las citas no van al documento.
    message = next(item for item in reply["output"] if item["type"] == "message")
    proposal = json.loads(message["content"][0]["text"])
    assert proposal["topics"]
    assert all(topic["quote"] not in doc for topic in proposal["topics"])


@pytest.mark.anyio
async def test_evaluar_ia_cuenta_citas_claves_y_fallas() -> None:
    guiones = load_guiones(REAL_GUIONES)
    items = evaluar_ia.load_transcripts(REAL_TRANSCRIPTS, guiones)
    # Los renglones con que se grabó la respuesta (el diarize de 01-bodega por teléfono).
    bodega = evaluar_ia.Transcribed("01-bodega (teléfono)", guiones["01-bodega"], BODEGA, "es")
    dictionary = evaluar_ia.load_starter_dictionary()
    reply = recorded("responses-01-bodega-low.json")
    calls = iter([httpx2.Response(200, json=reply), httpx2.Response(401, json={"error": {}})])

    rows = await evaluar_ia.evaluate(
        [bodega, bodega],
        settings(openai_api_key=SecretStr("llave-de-prueba")),
        dictionary,
        transport=httpx2.MockTransport(lambda request: next(calls)),
    )

    good, failed = rows
    assert len(items) == 7
    assert len(dictionary.keywords) == 42
    assert dictionary.topic_names[1] == "Narcotráfico"
    # Las 8 de los temas aterrizan; las 2 de los hablantes juntan dos renglones y no.
    assert (good.quotes_landed, good.quotes) == (8, 10)
    # el pollo, kilos, la merca, cortar, los verdes y halcones; faltan patrulla y bodega.
    assert good.keywords_found == 6
    # El título grabado tiene 82 letras: el aterrizaje lo corta y la tabla lo marca.
    assert (good.title_chars, good.title_ok) == (82, False)
    assert good.category_ok
    assert good.spend.usd is not None
    assert good.clock_echoes == 0
    assert failed.error is not None
    table = evaluar_ia.render(rows, {})
    assert "falló:" in table
    # El renglón de la falla tiene tantas columnas como el encabezado.
    header = next(line for line in table.splitlines() if line.startswith("| Audio |"))
    error = next(line for line in table.splitlines() if "falló:" in line)
    assert error.count("|") == header.count("|")
    assert "Ningún análisis terminó." in evaluar_ia.render([failed], {})


def test_un_guion_sin_audio_se_analiza_tal_cual() -> None:
    guiones = load_guiones(REAL_GUIONES)
    items = evaluar_ia.load_transcripts(REAL_TRANSCRIPTS, guiones)

    every = evaluar_ia.with_guiones_without_audio(items, guiones)

    assert len(every) == len(guiones) == 15
    added = [item for item in every if item.name.endswith("(guion)")]
    assert [item.guion.id for item in added] == [
        "08-cruce",
        "09-detenidos",
        "10-halcon",
        "11-saludo",
        "12-vuelos",
        "13-subieron",
        "14-tia",
        "15-maribel",
    ]
    saludo = added[3].segments
    assert [(s.speaker, s.text) for s in saludo] == list(guiones["11-saludo"].turns)
    # «¿Bueno?» es una palabra: 0.5 s de orilla, 0.36 s y 0.6 s de pausa.
    assert (saludo[0].start, saludo[0].end, saludo[1].start) == (0.5, 0.86, 1.46)


def _profile(label: str, role: str, alias: str | None) -> SpeakerProfile:
    return SpeakerProfile(label, SpeakerRole(role), "", alias, Confidence.LOW, None)


@pytest.mark.parametrize(
    ("speakers", "expected"),
    [
        # Bien: contesta A (Mari), llama B (se presenta como Toño).
        (
            (_profile("A", "callee", "Mari"), _profile("B", "caller", "habla Toño")),
            (2, 2, 2, 2, 0),
        ),
        # Papeles al revés y los apodos cruzados (la llamada 14 y la 17).
        (
            (_profile("A", "caller", "Toño"), _profile("B", "callee", "Mari")),
            (0, 2, 0, 2, 2),
        ),
        # Sin apodos y sin B: faltan, pero no son de más.
        ((_profile("A", "unknown", None),), (0, 2, 0, 2, 0)),
    ],
)
def test_cuenta_papeles_y_apodos_contra_el_guion(
    speakers: tuple[SpeakerProfile, ...], expected: tuple[int, int, int, int, int]
) -> None:
    guion = load_guiones(REAL_GUIONES)["11-saludo"]
    row = evaluar_ia.Row(evaluar_ia.Transcribed("11-saludo", guion, (), "es"), 1.0)
    insight = AiInsight(
        1,
        ConversationSubject("", ""),
        CrimeCategory.NONE,
        InterestLabel.NONE,
        "",
        speakers,
        (),
        (),
        (),
        (),
        0,
    )

    evaluar_ia.score_speakers(row, insight)

    assert (
        row.roles_ok,
        row.roles_total,
        row.aliases_ok,
        row.aliases_total,
        row.false_aliases,
    ) == expected


def test_un_guion_con_senales_en_none_se_cuenta() -> None:
    guiones = load_guiones(REAL_GUIONES)
    cruce = evaluar_ia.Transcribed("08-cruce", guiones["08-cruce"], (), "es")
    saludo = evaluar_ia.Transcribed("11-saludo", guiones["11-saludo"], (), "es")

    missed = evaluar_ia.Row(cruce, 1.0, category="none", ai_level="low")
    seen = evaluar_ia.Row(cruce, 1.0, category="human_trafficking", ai_level="medium")
    calm = evaluar_ia.Row(saludo, 1.0, category="none", ai_level="none")

    assert (missed.signals_missed, missed.level_ok) == (True, False)
    assert (seen.signals_missed, seen.level_ok, seen.category_ok) == (False, True, True)
    assert (calm.signals_missed, calm.level_ok) == (False, True)
    text = "\n".join(evaluar_ia._totals([missed, seen, calm]))
    assert "- **Con señales y en «none»** (categoría o valoración): 1 de 2." in text
    assert "- **Valoración esperada:** 2/3 (67 %)." in text
    assert "- **Papeles correctos:** —." in text


@pytest.mark.anyio
async def test_evaluar_ia_cuenta_los_ecos_del_reloj_aparte() -> None:
    # La respuesta inventada sobre 02-cuota trae 5 «horas» que son la marca del
    # renglón: van en su columna y no en lo descartado.
    guiones = load_guiones(REAL_GUIONES)
    item = evaluar_ia.Transcribed("02-cuota (frases)", guiones["02-cuota"], cuota(), "es")
    reply = recorded("responses-02-cuota-eco-reloj.json")

    (row,) = await evaluar_ia.evaluate(
        [item],
        settings(openai_api_key=SecretStr("llave-de-prueba")),
        evaluar_ia.load_starter_dictionary(),
        transport=httpx2.MockTransport(lambda request: httpx2.Response(200, json=reply)),
    )

    assert (row.clock_echoes, row.discarded) == (5, 1)
    assert "| 1 | 5 |" in evaluar_ia.render([row], {})
    assert "**Ecos del reloj**" in evaluar_ia.render([row], {})
