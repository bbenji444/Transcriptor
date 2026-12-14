"""Pruebas de los scripts de la F2: armar los audios sintéticos y comparar motores.

Los turnos se fabrican con tonos (no hace falta la voz de Windows) y el
motor es ``fixture`` con las transcripciones que deja ``armar_audios``.
"""

import array
import io
import json
import math
import wave
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.adapters.transcription.fixture import FixtureTranscriber
from app.application.ports.transcriber import AudioInput, StageCallback
from app.core.config import Settings
from app.domain.transcription import Transcript, TranscriptionFailedError
from scripts import armar_audios, comparar_motores
from scripts.armar_audios import EDGE_SECONDS, PHONE_RATE, SOURCE_RATE, build_guion, read_wav
from scripts.comparar_motores import (
    EngineRun,
    compare,
    find_samples,
    load_guiones,
    render,
    run_engine,
)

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
        "assemblyai_api_key": None,
        "elevenlabs_api_key": None,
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
    assert "| fixture | 0.0 % | 0.0 % | 4/4 (100.0 %) | 2/2 |" in table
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

    assert "| x | — | — | — | — | — | — | Pendiente. |" in table
    assert "### x" not in table
