"""Compara los motores de transcripción sobre los audios sintéticos (F2 y F7, ADR-0002 y ADR-0007).

``make comparar-motores`` lo corre. Pasa cada audio de
``tests/fixtures/audios/`` (los arma ``make audios-sinteticos``) por cada
motor pedido y mide, contra el guion:

- **WER** (tasa de error por palabra): cuántas palabras cambió, quitó o
  inventó, entre las que se dijeron. 0 % es perfecto.
- **Atribución**: qué parte de las palabras del guion quedó con su hablante
  correcto (``speaker_attribution``; las letras del motor no tienen que
  coincidir con las del guion).
- **Claves**: cuántas palabras clave del guion («el pollo», «derecho de
  piso») aparecen escritas tal cual. Es lo que más importa al analista.
- **Hablantes**: si separó a tantas personas como hablan.
- **Tiempo**: cuánto tardó y su relación con lo que dura el audio (0.5×
  es la mitad de lo que dura).
- **Costo**: por hora de audio, con el precio de cada servicio, y en OpenAI
  además el **medido** con el ``usage`` de cada respuesta
  (``scripts/costo_openai.py``).

OpenAI entra en sus tres modos (F7): ``openai`` (híbrido), ``openai_diarize``
y ``openai_texto``. Con ``--pistas`` se elige si el motor recibe las claves de
los guiones como pistas (``guiones``, lo de siempre) o ninguna (``ninguna``:
mide sin el sesgo de darle al motor las claves que luego se buscan); se
pueden pedir las dos («guiones,ninguna») y cada una es una pasada.

Escribe la tabla en ``docs/comparacion-motores.md``. Con ``--transcripciones``
guarda además lo que escribió cada motor (para ``scripts/evaluar_ia.py``).

Los motores en la nube solo se llaman con ``--nube`` y su llave en el
``.env``: cada llamada sale de la máquina y cuesta (CLAUDE.md §2.6). Sin
eso aparecen en la tabla como pendientes.

No hace: no guarda los audios ni el texto en la base, ni elige el motor
(eso lo decide Benji en los ADR). No imprime texto transcrito.

Uso (en la carpeta backend)::

    uv run --extra whisper python -m scripts.comparar_motores --hilos 4,0
"""

import argparse
import asyncio
import json
import os
import platform
import re
import sys
import time
import wave
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx2

from app.adapters.media.recode import decode
from app.adapters.transcription import build_transcriber
from app.application.ports.transcriber import AudioInput, Transcriber
from app.core.config import Settings, get_settings
from app.domain.alignment import speaker_attribution
from app.domain.audios import AUDIO_TYPES
from app.domain.errors import DomainError
from app.domain.transcription import (
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
    phrase_found,
    word_error_rate,
)
from scripts.armar_audios import AUDIOS_DIR, GUIONES_DIR, PHONE_SUFFIX
from scripts.costo_openai import UsageMeter

REPO_DIR = Path(__file__).resolve().parents[2]
OUTPUT = REPO_DIR / "docs" / "comparacion-motores.md"
ENGINES = (
    "fixture",
    "whisper_local",
    "assemblyai",
    "elevenlabs",
    "openai",
    "openai_diarize",
    "openai_texto",
)
CLOUD_ENGINES = frozenset({"assemblyai", "elevenlabs", "openai", "openai_diarize", "openai_texto"})
# Precio por hora de audio en USD. Los de AssemblyAI y ElevenLabs, como los
# anota el plan aprobado (docs/PLAN-PROPUESTO.md §2, 09/12/2026); los de
# OpenAI, medidos con `usage`, 14/12/2026 (diseño de la F7, A1). VERIFICAR
# con la factura: los servicios cambian sus precios.
PRICE_PER_HOUR_USD = {
    "fixture": 0.0,
    "whisper_local": 0.0,
    "assemblyai": 0.15,
    "elevenlabs": 0.20,
    "openai": 1.62,
    "openai_diarize": 1.35,
    "openai_texto": 0.27,
}
# Cada variante de OpenAI es el motor «openai» con otro modo (F7).
_VARIANT_SETTINGS: dict[str, tuple[str, dict[str, Any]]] = {
    "openai": ("openai", {}),
    "openai_diarize": ("openai", {"openai_transcribe_mode": "diarize"}),
    "openai_texto": ("openai", {"openai_transcribe_mode": "text"}),
}
# Dónde está la llave de cada servicio en Settings.
_KEY_FIELDS = {
    "assemblyai": "assemblyai_api_key",
    "elevenlabs": "elevenlabs_api_key",
    "openai": "openai_api_key",
}
# Qué pistas recibe el motor: las claves de los guiones (lo de siempre) o
# ninguna (sin el sesgo de buscar lo mismo que se le dio; diseño F7, H18).
HINTS_FROM_GUIONES = "guiones"
NO_HINTS = "ninguna"
HINT_SETS = (HINTS_FROM_GUIONES, NO_HINTS)
NO_HINTS_LABEL = " · sin pistas"
# Horas de audio al mes que el plan usa para estimar (§2: «60 h ≈ 9 USD»).
MONTHLY_HOURS = 60
SECONDS_PER_HOUR = 3600
PERCENT = 100
MEXICO = ZoneInfo("America/Mexico_City")
VARIANTS = {"": "limpio", PHONE_SUFFIX: "teléfono"}


@dataclass(frozen=True, slots=True)
class Guion:
    """Lo que dice un guion: su texto, quién dice qué, cuántos hablan y sus claves."""

    id: str
    title: str
    text: str
    speakers: int
    keywords: tuple[str, ...]
    turns: tuple[tuple[str, str], ...] = ()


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
    attribution: float | None = None
    cost_usd: float | None = None
    transcript: Transcript | None = None

    @property
    def missing_keywords(self) -> tuple[str, ...]:
        """Las claves del guion que el motor no escribió tal cual."""
        return tuple(k for k in self.sample.guion.keywords if k not in self.keywords_found)

    @property
    def speed(self) -> float:
        """Lo que tardó entre lo que dura el audio (0.5 es la mitad)."""
        return self.seconds / self.sample.duration_seconds if self.sample.duration_seconds else 0.0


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
        turns = tuple((str(turn["speaker"]), str(turn["text"])) for turn in data["turns"])
        guiones[str(data["id"])] = Guion(
            id=str(data["id"]),
            title=str(data["title"]),
            text=" ".join(text for _, text in turns),
            speakers=len({speaker for speaker, _ in turns}),
            keywords=tuple(str(k) for k in data.get("keywords", [])),
            turns=turns,
        )
    return guiones


def _duration(path: Path) -> float:
    if path.suffix.lower() == ".wav":
        with wave.open(str(path), "rb") as audio:
            return audio.getnframes() / audio.getframerate()
    return decode(path.read_bytes()).duration_seconds


def find_samples(directory: Path, guiones: dict[str, Guion]) -> list[Sample]:
    """Los audios que tienen guion, limpios primero y luego los de teléfono.

    Busca ``<id>.<extensión>`` (y ``<id>-telefono.<extensión>``) con cualquier
    tipo que el transcriptor acepte (``AUDIO_TYPES``), WAV primero.

    Args:
        directory: Carpeta de los audios.
        guiones: Los guiones por id.

    Returns:
        Los audios, en orden.
    """
    samples = []
    for suffix, variant in VARIANTS.items():
        for guion in guiones.values():
            path = next(
                (
                    candidate
                    for extension in AUDIO_TYPES
                    if (candidate := directory / f"{guion.id}{suffix}.{extension}").exists()
                ),
                None,
            )
            if path is not None:
                samples.append(Sample(path, guion, variant, _duration(path)))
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
        attribution=speaker_attribution(sample.guion.turns, transcript.segments),
        transcript=transcript,
    )


def _spent(meter: UsageMeter | None) -> float | None:
    if meter is None:
        return None
    spend = meter.take()
    return spend.usd if spend.requests else None


async def run_engine(
    transcriber: Transcriber,
    samples: Sequence[Sample],
    hints: Sequence[str],
    *,
    warmup: bool,
    meter: UsageMeter | None = None,
) -> EngineRun:
    """Pasa todos los audios por un motor.

    Args:
        transcriber: El motor.
        samples: Los audios.
        hints: Las palabras del diccionario que se le dan al motor.
        warmup: Si antes se hace una pasada sin contar (Whisper carga su
            modelo en la primera).
        meter: Lo que suma el ``usage`` de OpenAI (el costo medido de cada
            audio); ``None`` en los motores que no lo dan.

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
            run.skipped = _why(error)
            return run
        run.warmup_seconds = time.perf_counter() - started
    _spent(meter)  # lo de antes (la carga) no es de ningún audio
    for sample in samples:
        started = time.perf_counter()
        try:
            transcript = await transcriber.transcribe(_audio(sample), hints)
        except DomainError as error:
            run.results.append(
                Result(
                    sample,
                    time.perf_counter() - started,
                    error=_why(error),
                    cost_usd=_spent(meter),
                )
            )
            continue
        result = score(sample, transcript, time.perf_counter() - started)
        result.cost_usd = _spent(meter)
        run.results.append(result)
    return run


def _why(error: DomainError) -> str:
    """Por qué falló un motor, con lo técnico: esta comparación es para quien programa.

    El analista lee el mensaje neutro; aquí va ``detail`` (qué motor y qué
    respondió), si lo hay.
    """
    if isinstance(error, TranscriptionFailedError | TranscriberUnavailableError) and error.detail:
        return error.detail
    return error.message


def _audio(sample: Sample) -> AudioInput:
    mime_type = AUDIO_TYPES[sample.path.suffix.lstrip(".").lower()]
    return AudioInput(sample.path.read_bytes(), sample.path.name, mime_type)


def _pct(value: float) -> str:
    return f"{value * PERCENT:.1f} %"


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _cells(values: Sequence[float | None]) -> str:
    return " | ".join(_pct(v) if v is not None else "—" for v in values)


def _measured(done: Sequence[Result]) -> str:
    costs = [r.cost_usd for r in done if r.cost_usd is not None]
    if not costs:
        return "—"
    audio_hours = sum(r.sample.duration_seconds for r in done) / SECONDS_PER_HOUR
    return f"{sum(costs):.4f} USD · {sum(costs) / audio_hours:.2f} USD/h"


def _summary_row(run: EngineRun, price: float) -> str:
    done = [r for r in run.results if r.error is None]
    if run.skipped or not done:
        reason = run.skipped or "todos los audios fallaron"
        return f"| {run.label} | — | — | — | — | — | — | — | — | — | — | {reason} |"
    by_variant = {
        variant: [r for r in done if r.sample.variant == variant] for variant in VARIANTS.values()
    }
    wer = [_mean([r.wer for r in rows]) for rows in by_variant.values()]
    attribution = [
        _mean([r.attribution for r in rows if r.attribution is not None])
        for rows in by_variant.values()
    ]
    total_keywords = sum(len(r.sample.guion.keywords) for r in done)
    found = sum(len(r.keywords_found) for r in done)
    speakers_ok = sum(1 for r in done if r.speakers == r.sample.guion.speakers)
    audio_seconds = sum(r.sample.duration_seconds for r in done)
    seconds = sum(r.seconds for r in done)
    keywords = (
        f"{found}/{total_keywords} ({_pct(found / total_keywords)})" if total_keywords else "—"
    )
    monthly = price * MONTHLY_HOURS
    failures = len(run.results) - len(done)
    note = f"{failures} audio(s) fallaron" if failures else ""
    return (
        f"| {run.label} | {_cells(wer)} | {_cells(attribution)} | {keywords} "
        f"| {speakers_ok}/{len(done)} | {seconds:.1f} s ({seconds / audio_seconds:.2f}×) "
        f"| {max(r.speed for r in done):.2f}× "
        f"| {price:.2f} USD/h · {monthly:.0f} USD por {MONTHLY_HOURS} h | {_measured(done)} "
        f"| {note} |"
    )


def _detail(run: EngineRun) -> list[str]:
    lines = [f"### {run.label}", ""]
    if run.warmup_seconds is not None:
        lines += [f"Carga del modelo y primera pasada: {run.warmup_seconds:.1f} s.", ""]
    lines += [
        "| Audio | Duración | WER | Atribución | Claves | Hablantes | Tiempo | Costo "
        "| Claves que no escribió |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in run.results:
        name = f"{r.sample.guion.id} ({r.sample.variant})"
        cost = f"{r.cost_usd:.4f} USD" if r.cost_usd is not None else "—"
        if r.error:
            lines.append(
                f"| {name} | {r.sample.duration_seconds:.1f} s | falló: {r.error} "
                f"|||| {r.seconds:.1f} s | {cost} ||"
            )
            continue
        total = len(r.sample.guion.keywords)
        missing = ", ".join(f"«{k}»" for k in r.missing_keywords) or "—"
        attribution = _pct(r.attribution) if r.attribution is not None else "—"
        lines.append(
            f"| {name} | {r.sample.duration_seconds:.1f} s | {_pct(r.wer)} | {attribution} "
            f"| {len(r.keywords_found)}/{total} | {r.speakers}/{r.sample.guion.speakers} "
            f"| {r.seconds:.1f} s ({r.speed:.2f}×) | {cost} | {missing} |"
        )
    lines.append("")
    return lines


def render(runs: Sequence[EngineRun], meta: Mapping[str, str]) -> str:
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
        "No se edita a mano: se vuelve a generar. La decisión va en el ADR-0002 "
        "y, para OpenAI, en el ADR-0007.",
        "",
        *(f"- **{key}:** {value}" for key, value in meta.items()),
        "",
        "## Resumen",
        "",
        "| Motor | WER limpio | WER teléfono | Atribución limpio | Atribución teléfono "
        "| Claves escritas bien | Hablantes bien | Tiempo (× duración) | Más lento "
        "| Costo | Costo medido | Nota |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for run in runs:
        lines.append(_summary_row(run, PRICE_PER_HOUR_USD.get(run.engine, 0.0)))
    lines += [
        "",
        "- **WER**: palabras cambiadas, faltantes o inventadas entre las que se dijeron "
        "(sin contar mayúsculas, acentos ni puntuación). Menos es mejor.",
        "- **Atribución**: las palabras del guion que quedaron con su hablante "
        "(con el mejor emparejamiento de letras). Un motor sin hablantes pone todo "
        "en «A» y solo acierta las del que más habla.",
        "- **Claves**: las palabras clave del guion que el motor escribió tal cual; "
        "son las que luego busca el análisis (F4). Con pistas de los guiones el "
        "motor recibe esas mismas claves: el acierto sale optimista; «sin pistas» "
        "no lo tiene.",
        "- **Tiempo**: sin la carga inicial del modelo; 0.50× es la mitad de lo que "
        "duran los audios. **Más lento**: el audio que más tardó, contra su duración.",
        "- **Costo**: el precio por hora de audio; **costo medido**: lo que dijo "
        "OpenAI que costó cada respuesta (`usage`), en total y por hora de audio.",
        "",
        "## Por audio",
        "",
    ]
    for run in runs:
        if run.results:
            lines += _detail(run)
    return "\n".join(lines)


def _skipped(engine: str, reason: str) -> EngineRun:
    return EngineRun(engine=engine, label=engine, skipped=reason)


def _cloud_problem(engine: str, settings: Settings, *, cloud: bool) -> str | None:
    base = _VARIANT_SETTINGS.get(engine, (engine, {}))[0]
    key = getattr(settings, _KEY_FIELDS[base])
    if key is None or not key.get_secret_value():
        return f"Pendiente: falta {base.upper()}_API_KEY en .env."
    if not cloud:
        return "Pendiente: se llama solo con --nube (sale de la máquina y cuesta)."
    return None


def _label(engine: str, transcriber: Transcriber, count: int) -> str:
    if engine == "whisper_local":
        return f"{transcriber.name} ({count or 'todos los'} hilos)"
    if engine in _VARIANT_SETTINGS:
        return engine
    return transcriber.name


async def compare(  # noqa: PLR0913 - las opciones del script; con nombre se leen mejor
    engines: Sequence[str],
    samples: Sequence[Sample],
    settings: Settings,
    *,
    threads: Sequence[int],
    cloud: bool,
    hint_sets: Sequence[str] = (HINTS_FROM_GUIONES,),
    transport: httpx2.AsyncBaseTransport | None = None,
) -> list[EngineRun]:
    """Corre cada motor sobre los audios.

    Args:
        engines: Los motores pedidos.
        samples: Los audios.
        settings: Configuración (llaves y modelo de Whisper).
        threads: Hilos de CPU para Whisper; una pasada por cada valor.
        cloud: Si se permite llamar a los motores en la nube.
        hint_sets: Qué pistas recibe el motor, una pasada por cada una:
            ``guiones`` (las claves de los guiones) o ``ninguna``.
        transport: Otro transporte HTTP (las pruebas lo reemplazan).

    Returns:
        Las pasadas, en el orden pedido.
    """
    guion_hints = sorted({k for s in samples for k in s.guion.keywords})
    meter = UsageMeter()
    runs: list[EngineRun] = []
    async with httpx2.AsyncClient(
        transport=transport, event_hooks={"response": [meter.on_response]}
    ) as client:
        for engine in engines:
            if engine in CLOUD_ENGINES and (
                problem := _cloud_problem(engine, settings, cloud=cloud)
            ):
                runs.append(_skipped(engine, problem))
                continue
            base, overrides = _VARIANT_SETTINGS.get(engine, (engine, {}))
            for hint_set in hint_sets:
                hints = guion_hints if hint_set == HINTS_FROM_GUIONES else []
                for count in threads if engine == "whisper_local" else [0]:
                    config = settings.model_copy(update={**overrides, "whisper_threads": count})
                    transcriber = build_transcriber(config, client, engine=base)
                    run = await run_engine(
                        transcriber,
                        samples,
                        hints,
                        warmup=engine == "whisper_local",
                        meter=meter,
                    )
                    run.engine = engine
                    run.label = _label(engine, transcriber, count)
                    if hint_set == NO_HINTS:
                        run.label += NO_HINTS_LABEL
                    runs.append(run)
                    _say(f"{run.label}: {len(run.results)} audios {run.skipped or ''}".rstrip())
    return runs


def slug(label: str) -> str:
    """El nombre de carpeta de una pasada («openai · sin pistas» → «openai-sin-pistas»).

    Args:
        label: La etiqueta de la pasada.

    Returns:
        Solo letras, números y guiones.
    """
    return re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")


def save_transcripts(runs: Sequence[EngineRun], directory: Path) -> int:
    """Guarda lo que escribió cada motor, una carpeta por pasada.

    El formato es el del motor ``fixture`` más ``variant`` y ``engine``, así
    ``scripts/evaluar_ia.py`` las puede leer. Solo se usan con audios
    sintéticos: el texto es de guiones inventados.

    Args:
        runs: Las pasadas.
        directory: Dónde se guardan (``<directorio>/<pasada>/<audio>.json``).

    Returns:
        Cuántas transcripciones se guardaron.
    """
    saved = 0
    for run in runs:
        for result in run.results:
            transcript = result.transcript
            if transcript is None:
                continue
            folder = directory / slug(run.label)
            folder.mkdir(parents=True, exist_ok=True)
            data = {
                "script": result.sample.guion.id,
                "variant": result.sample.variant,
                "engine": transcript.engine,
                "language": transcript.language,
                "duration_seconds": transcript.duration_seconds,
                "segments": [
                    {"speaker": s.speaker, "start": s.start, "end": s.end, "text": s.text}
                    for s in transcript.segments
                ],
            }
            path = folder / f"{result.sample.path.stem}.json"
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            saved += 1
    return saved


def _say(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _choices(parser: argparse.ArgumentParser, value: str, allowed: Sequence[str]) -> list[str]:
    chosen = [item.strip() for item in value.split(",") if item.strip()]
    unknown = [item for item in chosen if item not in allowed]
    if unknown or not chosen:
        parser.error(f"Valores desconocidos: {', '.join(unknown) or value!r}.")
    return chosen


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
    parser.add_argument(
        "--pistas",
        default=HINTS_FROM_GUIONES,
        help="Pistas al motor: guiones, ninguna o las dos («guiones,ninguna»).",
    )
    parser.add_argument("--audios", type=Path, default=AUDIOS_DIR)
    parser.add_argument("--guiones", type=Path, default=GUIONES_DIR)
    parser.add_argument("--salida", type=Path, default=OUTPUT)
    parser.add_argument(
        "--transcripciones",
        type=Path,
        default=None,
        help="Carpeta donde guardar lo que escribió cada motor (fuera de git).",
    )
    args = parser.parse_args(argv)
    engines = [e.strip() for e in args.motores.split(",") if e.strip()]
    unknown = [e for e in engines if e not in ENGINES]
    if unknown:
        parser.error(f"Motores desconocidos: {', '.join(unknown)}.")
    hint_sets = _choices(parser, args.pistas, HINT_SETS)
    samples = find_samples(args.audios, load_guiones(args.guiones))
    if not samples:
        _say("No hay audios: corre antes `make audios-sinteticos`.")
        return 1
    settings = get_settings()
    threads = [int(t) for t in args.hilos.split(",") if t.strip()]
    runs = asyncio.run(
        compare(engines, samples, settings, threads=threads, cloud=args.nube, hint_sets=hint_sets)
    )
    audio_minutes = sum(s.duration_seconds for s in samples) / 60
    meta = {
        "Fecha": datetime.now(UTC).astimezone(MEXICO).strftime("%d/%m/%Y %H:%M"),
        "Equipo": f"{platform.system()} {platform.machine()}, {os.cpu_count()} núcleos lógicos",
        "Audios": (
            f"{len(samples)} sintéticos ({audio_minutes:.1f} min): cada guion limpio y con "
            "calidad de teléfono (8 kHz, μ-law, ruido)"
        ),
        "Idioma": settings.transcription_language,
        "Pistas": ", ".join(
            "las claves de los guiones" if h == HINTS_FROM_GUIONES else "ninguna («sin pistas»)"
            for h in hint_sets
        ),
    }
    if any(e in _VARIANT_SETTINGS for e in engines):
        meta["OpenAI"] = (
            f"texto {settings.openai_transcribe_model}, hablantes "
            f"{settings.openai_diarize_model}; hasta {settings.openai_max_keywords} pistas"
        )
    # Una sola línea vacía al final (render ya termina en salto de línea).
    args.salida.write_text(render(runs, meta).rstrip("\n") + "\n", encoding="utf-8")
    _say(f"Tabla en {args.salida}")
    if args.transcripciones is not None:
        saved = save_transcripts(runs, args.transcripciones)
        _say(f"{saved} transcripciones en {args.transcripciones}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
