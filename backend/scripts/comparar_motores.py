"""Compara los motores de transcripción sobre los audios sintéticos (F2, ADR-0002).

``make comparar-motores`` lo corre. Pasa cada audio de
``tests/fixtures/audios/`` (los arma ``make audios-sinteticos``) por cada
motor pedido y mide, contra el guion:

- **WER** (tasa de error por palabra): cuántas palabras cambió, quitó o
  inventó, entre las que se dijeron. 0 % es perfecto.
- **Claves**: cuántas palabras clave del guion («el pollo», «derecho de
  piso») aparecen escritas tal cual. Es lo que más importa al analista.
- **Hablantes**: si separó a tantas personas como hablan.
- **Tiempo**: cuánto tardó y su relación con lo que dura el audio (0.5×
  es la mitad de lo que dura).
- **Costo**: por hora de audio, con el precio público de cada servicio.

Escribe la tabla en ``docs/comparacion-motores.md``.

Los motores en la nube solo se llaman con ``--nube`` y su llave en el
``.env``: cada llamada sale de la máquina y cuesta (CLAUDE.md §2.6). Sin
eso aparecen en la tabla como pendientes.

No hace: no guarda los audios ni el texto en la base, ni elige el motor
(eso lo decide Benji en el ADR-0002).

Uso (en la carpeta backend)::

    uv run --extra whisper python -m scripts.comparar_motores --hilos 4,0
"""

import argparse
import asyncio
import json
import os
import platform
import sys
import time
import wave
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2

from app.adapters.transcription import build_transcriber
from app.application.ports.transcriber import AudioInput, Transcriber
from app.core.config import Settings, get_settings
from app.domain.errors import DomainError
from app.domain.transcription import Transcript, phrase_found, word_error_rate
from scripts.armar_audios import AUDIOS_DIR, GUIONES_DIR, PHONE_SUFFIX

REPO_DIR = Path(__file__).resolve().parents[2]
OUTPUT = REPO_DIR / "docs" / "comparacion-motores.md"
ENGINES = ("fixture", "whisper_local", "assemblyai", "elevenlabs")
CLOUD_ENGINES = frozenset({"assemblyai", "elevenlabs"})
# Precio por hora de audio en USD, tal como lo anota el plan aprobado
# (docs/PLAN-PROPUESTO.md §2, 09/12/2026). VERIFICAR con la factura de la
# primera prueba real: los servicios cambian sus precios.
PRICE_PER_HOUR_USD = {"fixture": 0.0, "whisper_local": 0.0, "assemblyai": 0.15, "elevenlabs": 0.20}
# Horas de audio al mes que el plan usa para estimar (§2: «60 h ≈ 9 USD»).
MONTHLY_HOURS = 60
SECONDS_PER_HOUR = 3600
PERCENT = 100
MEXICO = ZoneInfo("America/Mexico_City")
VARIANTS = {"": "limpio", PHONE_SUFFIX: "teléfono"}


@dataclass(frozen=True, slots=True)
class Guion:
    """Lo que dice un guion: su texto, cuántos hablan y sus claves."""

    id: str
    title: str
    text: str
    speakers: int
    keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Sample:
    """Un audio que se compara contra su guion."""

    path: Path
    guion: Guion
    variant: str
    duration_seconds: float


@dataclass(slots=True)
class Result:
    """Lo que hizo un motor con un audio."""

    sample: Sample
    seconds: float
    wer: float = 0.0
    speakers: int = 0
    keywords_found: tuple[str, ...] = ()
    error: str | None = None

    @property
    def missing_keywords(self) -> tuple[str, ...]:
        """Las claves del guion que el motor no escribió tal cual."""
        return tuple(k for k in self.sample.guion.keywords if k not in self.keywords_found)


@dataclass(slots=True)
class EngineRun:
    """Una pasada de un motor por todos los audios."""

    engine: str
    label: str
    results: list[Result] = field(default_factory=list)
    warmup_seconds: float | None = None
    skipped: str | None = None


def load_guiones(directory: Path) -> dict[str, Guion]:
    """Lee los guiones.

    Args:
        directory: Carpeta con los ``<id>.json``.

    Returns:
        Los guiones por id.
    """
    guiones = {}
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        turns = data["turns"]
        guiones[str(data["id"])] = Guion(
            id=str(data["id"]),
            title=str(data["title"]),
            text=" ".join(str(turn["text"]) for turn in turns),
            speakers=len({str(turn["speaker"]) for turn in turns}),
            keywords=tuple(str(k) for k in data.get("keywords", [])),
        )
    return guiones


def find_samples(directory: Path, guiones: dict[str, Guion]) -> list[Sample]:
    """Los audios que tienen guion, limpios primero y luego los de teléfono.

    Args:
        directory: Carpeta de los audios.
        guiones: Los guiones por id.

    Returns:
        Los audios, en orden.
    """
    samples = []
    for suffix, variant in VARIANTS.items():
        for guion in guiones.values():
            path = directory / f"{guion.id}{suffix}.wav"
            if path.exists():
                with wave.open(str(path), "rb") as audio:
                    duration = audio.getnframes() / audio.getframerate()
                samples.append(Sample(path, guion, variant, duration))
    return samples


def score(sample: Sample, transcript: Transcript, seconds: float) -> Result:
    """Califica una transcripción contra su guion.

    Args:
        sample: El audio y su guion.
        transcript: Lo que escribió el motor.
        seconds: Lo que tardó.

    Returns:
        El resultado.
    """
    return Result(
        sample=sample,
        seconds=seconds,
        wer=word_error_rate(sample.guion.text, transcript.text),
        speakers=len(transcript.speakers),
        keywords_found=tuple(k for k in sample.guion.keywords if phrase_found(k, transcript.text)),
    )


async def run_engine(
    transcriber: Transcriber, samples: Sequence[Sample], hints: Sequence[str], *, warmup: bool
) -> EngineRun:
    """Pasa todos los audios por un motor.

    Args:
        transcriber: El motor.
        samples: Los audios.
        hints: Las palabras del diccionario que se le dan al motor.
        warmup: Si antes se hace una pasada sin contar (Whisper carga su
            modelo en la primera).

    Returns:
        Los resultados, uno por audio.
    """
    run = EngineRun(engine=transcriber.name, label=transcriber.name)
    if warmup and samples:
        shortest = min(samples, key=lambda s: s.duration_seconds)
        started = time.perf_counter()
        try:
            await transcriber.transcribe(_audio(shortest), hints)
        except DomainError as error:
            run.skipped = error.message
            return run
        run.warmup_seconds = time.perf_counter() - started
    for sample in samples:
        started = time.perf_counter()
        try:
            transcript = await transcriber.transcribe(_audio(sample), hints)
        except DomainError as error:
            run.results.append(Result(sample, time.perf_counter() - started, error=error.message))
            continue
        run.results.append(score(sample, transcript, time.perf_counter() - started))
    return run


def _audio(sample: Sample) -> AudioInput:
    return AudioInput(sample.path.read_bytes(), sample.path.name, "audio/wav")


def _pct(value: float) -> str:
    return f"{value * PERCENT:.1f} %"


def _summary_row(run: EngineRun, price: float) -> str:
    done = [r for r in run.results if r.error is None]
    if run.skipped or not done:
        reason = run.skipped or "todos los audios fallaron"
        return f"| {run.label} | — | — | — | — | — | — | {reason} |"
    by_variant = {
        variant: [r for r in done if r.sample.variant == variant] for variant in VARIANTS.values()
    }
    wer = {
        variant: (sum(r.wer for r in rows) / len(rows) if rows else None)
        for variant, rows in by_variant.items()
    }
    total_keywords = sum(len(r.sample.guion.keywords) for r in done)
    found = sum(len(r.keywords_found) for r in done)
    speakers_ok = sum(1 for r in done if r.speakers == r.sample.guion.speakers)
    audio_seconds = sum(r.sample.duration_seconds for r in done)
    seconds = sum(r.seconds for r in done)
    wer_cells = " | ".join(_pct(v) if v is not None else "—" for v in wer.values())
    keywords = (
        f"{found}/{total_keywords} ({_pct(found / total_keywords)})" if total_keywords else "—"
    )
    monthly = price * MONTHLY_HOURS
    failures = len(run.results) - len(done)
    note = f"{failures} audio(s) fallaron" if failures else ""
    return (
        f"| {run.label} | {wer_cells} | {keywords} | {speakers_ok}/{len(done)} "
        f"| {seconds:.1f} s ({seconds / audio_seconds:.2f}×) "
        f"| {price:.2f} USD/h · {monthly:.0f} USD por {MONTHLY_HOURS} h | {note} |"
    )


def render(runs: Sequence[EngineRun], meta: dict[str, str]) -> str:
    """La tabla de resultados en Markdown.

    Args:
        runs: Las pasadas de cada motor.
        meta: Datos de la corrida (fecha, equipo, audios).

    Returns:
        El documento completo.
    """
    lines = [
        "# Comparación de motores de transcripción",
        "",
        "Generado por `make comparar-motores` (`backend/scripts/comparar_motores.py`).",
        "No se edita a mano: se vuelve a generar. La decisión va en el ADR-0002.",
        "",
        *(f"- **{key}:** {value}" for key, value in meta.items()),
        "",
        "## Resumen",
        "",
        "| Motor | WER limpio | WER teléfono | Claves escritas bien | Hablantes bien "
        "| Tiempo (× duración) | Costo | Nota |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        lines.append(_summary_row(run, PRICE_PER_HOUR_USD.get(run.engine.split("/")[0], 0.0)))
    lines += [
        "",
        "- **WER**: palabras cambiadas, faltantes o inventadas entre las que se dijeron "
        "(sin contar mayúsculas, acentos ni puntuación). Menos es mejor.",
        "- **Claves**: las palabras clave del guion que el motor escribió tal cual; "
        "son las que luego busca el análisis (F4).",
        "- **Tiempo**: sin la carga inicial del modelo; 0.50× es la mitad de lo que "
        "duran los audios.",
        "",
        "## Por audio",
        "",
    ]
    for run in runs:
        if not run.results:
            continue
        lines += [f"### {run.label}", ""]
        if run.warmup_seconds is not None:
            lines += [f"Carga del modelo y primera pasada: {run.warmup_seconds:.1f} s.", ""]
        lines += [
            "| Audio | Duración | WER | Claves | Hablantes | Tiempo | Claves que no escribió |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in run.results:
            name = f"{r.sample.guion.id} ({r.sample.variant})"
            if r.error:
                lines.append(
                    f"| {name} | {r.sample.duration_seconds:.1f} s | falló: {r.error} |||||"
                )
                continue
            total = len(r.sample.guion.keywords)
            missing = ", ".join(f"«{k}»" for k in r.missing_keywords) or "—"
            lines.append(
                f"| {name} | {r.sample.duration_seconds:.1f} s | {_pct(r.wer)} "
                f"| {len(r.keywords_found)}/{total} | {r.speakers}/{r.sample.guion.speakers} "
                f"| {r.seconds:.1f} s | {missing} |"
            )
        lines.append("")
    return "\n".join(lines)


def _skipped(engine: str, reason: str) -> EngineRun:
    return EngineRun(engine=engine, label=engine, skipped=reason)


def _cloud_problem(engine: str, settings: Settings, *, cloud: bool) -> str | None:
    key = settings.assemblyai_api_key if engine == "assemblyai" else settings.elevenlabs_api_key
    if key is None or not key.get_secret_value():
        return f"Pendiente: falta {engine.upper()}_API_KEY en .env."
    if not cloud:
        return "Pendiente: se llama solo con --nube (sale de la máquina y cuesta)."
    return None


async def compare(
    engines: Sequence[str],
    samples: Sequence[Sample],
    settings: Settings,
    *,
    threads: Sequence[int],
    cloud: bool,
) -> list[EngineRun]:
    """Corre cada motor sobre los audios.

    Args:
        engines: Los motores pedidos.
        samples: Los audios.
        settings: Configuración (llaves y modelo de Whisper).
        threads: Hilos de CPU para Whisper; una pasada por cada valor.
        cloud: Si se permite llamar a los motores en la nube.

    Returns:
        Las pasadas, en el orden pedido.
    """
    hints = sorted({k for s in samples for k in s.guion.keywords})
    runs: list[EngineRun] = []
    async with httpx2.AsyncClient() as client:
        for engine in engines:
            if engine in CLOUD_ENGINES and (
                problem := _cloud_problem(engine, settings, cloud=cloud)
            ):
                runs.append(_skipped(engine, problem))
                continue
            for count in threads if engine == "whisper_local" else [0]:
                config = settings.model_copy(update={"whisper_threads": count})
                transcriber = build_transcriber(config, client, engine=engine)
                run = await run_engine(
                    transcriber, samples, hints, warmup=engine == "whisper_local"
                )
                run.engine = engine
                if engine == "whisper_local":
                    run.label = f"{transcriber.name} ({count or 'todos los'} hilos)"
                runs.append(run)
                _say(f"{run.label}: {len(run.results)} audios {run.skipped or ''}".rstrip())
    return runs


def _say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def main(argv: Sequence[str] | None = None) -> int:
    """Corre la comparación y escribe la tabla.

    Args:
        argv: Argumentos de la línea de comandos (``None``, los del proceso).

    Returns:
        0 si se escribió la tabla; 1 si no hay audios.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--motores", default="fixture,whisper_local,assemblyai,elevenlabs")
    parser.add_argument("--hilos", default="0", help="Hilos para Whisper, separados por coma.")
    parser.add_argument(
        "--nube", action="store_true", help="Permite llamar a los motores en la nube."
    )
    parser.add_argument("--audios", type=Path, default=AUDIOS_DIR)
    parser.add_argument("--guiones", type=Path, default=GUIONES_DIR)
    parser.add_argument("--salida", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    engines = [e.strip() for e in args.motores.split(",") if e.strip()]
    unknown = [e for e in engines if e not in ENGINES]
    if unknown:
        parser.error(f"Motores desconocidos: {', '.join(unknown)}.")
    samples = find_samples(args.audios, load_guiones(args.guiones))
    if not samples:
        _say("No hay audios: corre antes `make audios-sinteticos`.")
        return 1
    settings = get_settings()
    threads = [int(t) for t in args.hilos.split(",") if t.strip()]
    runs = asyncio.run(compare(engines, samples, settings, threads=threads, cloud=args.nube))
    audio_minutes = sum(s.duration_seconds for s in samples) / 60
    meta = {
        "Fecha": datetime.now(UTC).astimezone(MEXICO).strftime("%d/%m/%Y %H:%M"),
        "Equipo": f"{platform.system()} {platform.machine()}, {os.cpu_count()} núcleos lógicos",
        "Audios": (
            f"{len(samples)} sintéticos ({audio_minutes:.1f} min): cada guion limpio y con "
            "calidad de teléfono (8 kHz, μ-law, ruido)"
        ),
        "Idioma": settings.transcription_language,
    }
    # Una sola línea vacía al final (render ya termina en salto de línea).
    args.salida.write_text(render(runs, meta).rstrip("\n") + "\n", encoding="utf-8")
    _say(f"Tabla en {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
