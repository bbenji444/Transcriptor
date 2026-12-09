"""Junta los turnos de cada guion en una llamada y guarda su transcripción exacta.

Segundo paso de ``make audios-sinteticos`` (el primero,
``sintetizar_guiones.ps1``, deja un WAV por turno con las voces de Windows).
Por cada guion de ``tests/fixtures/guiones/`` arma dos audios en
``tests/fixtures/audios/``:

- ``<guion>.wav``: la llamada limpia, 16 kHz.
- ``<guion>-telefono.wav``: la misma con calidad de llamada telefónica:
  8 kHz, solo la banda de voz (300–3 400 Hz), ruido de fondo y el
  compresor μ-law de la telefonía (G.711). Es la que más se parece a lo que
  sube un analista.

Y por cada audio, en ``tests/fixtures/transcripciones/<huella>.json``, la
transcripción real (el guion con sus tiempos), que el motor ``fixture``
devuelve y la comparación de motores usa como verdad.

Solo usa la biblioteca estándar: corre igual en Windows, en Ubuntu y en la
VM. Los audios son sintéticos y no van a git (``.gitignore``); las
transcripciones sí, porque son texto inventado.

No hace: no genera voz ni llama a ningún motor.

Uso (en la carpeta backend)::

    uv run python -m scripts.armar_audios
"""

import argparse
import array
import hashlib
import io
import json
import math
import random
import sys
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures"
GUIONES_DIR = FIXTURES_DIR / "guiones"
AUDIOS_DIR = FIXTURES_DIR / "audios"
RAW_DIR = AUDIOS_DIR / "raw"
TRANSCRIPTS_DIR = FIXTURES_DIR / "transcripciones"
PHONE_SUFFIX = "-telefono"

# Formato de las voces de Windows (medido el 09/12/2026): mono, 16 bits, 16 kHz.
SAMPLE_WIDTH = 2
SOURCE_RATE = 16_000
PHONE_RATE = 8_000
MAX_SAMPLE = 32_767
# Por debajo de este nivel (≈ -50 dBFS) se considera silencio al recortar
# el principio y el final de cada turno.
SILENCE_LEVEL = 100
# Silencio antes del primer turno y después del último, en segundos.
EDGE_SECONDS = 0.5
# Pausa entre turnos: al azar (con semilla fija por guion) entre estos dos
# valores, como en una llamada real.
MIN_GAP_SECONDS = 0.25
MAX_GAP_SECONDS = 0.9
# Banda de la telefonía clásica (G.712): 300 a 3 400 Hz.
PHONE_LOW_HZ = 300.0
PHONE_HIGH_HZ = 3_400.0
# Coeficientes del filtro antes de bajar a 8 kHz (sinc con ventana de
# Hamming); 31 basta para que no se cuele lo de arriba de 4 kHz.
LOWPASS_TAPS = 31
# Ruido de fondo de la llamada: 25 dB por debajo de la voz, lo de una
# línea celular aceptable.
PHONE_SNR_DB = 25.0
# Constante de la ley μ de G.711.
MU = 255.0
# Los tiempos se guardan con centésimas de segundo.
TIME_DECIMALS = 2


@dataclass(frozen=True, slots=True)
class Turn:
    """Un turno del guion ya convertido en voz."""

    speaker: str
    text: str
    samples: array.array[int]


def read_wav(path: Path) -> array.array[int]:
    """Las muestras de un WAV mono de 16 bits a 16 kHz.

    Args:
        path: El archivo.

    Returns:
        Las muestras.

    Raises:
        ValueError: Si el WAV tiene otro formato.
    """
    with wave.open(str(path), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (
            1,
            SAMPLE_WIDTH,
            SOURCE_RATE,
        ):
            msg = f"{path.name}: se esperaba mono, 16 bits y {SOURCE_RATE} Hz."
            raise ValueError(msg)
        samples = array.array("h")
        samples.frombytes(audio.readframes(audio.getnframes()))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def wav_bytes(samples: Sequence[int], rate: int) -> bytes:
    """Un WAV mono de 16 bits, en memoria.

    Args:
        samples: Las muestras.
        rate: Muestras por segundo.

    Returns:
        El archivo completo.
    """
    data = array.array("h", samples)
    if sys.byteorder == "big":
        data.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(SAMPLE_WIDTH)
        audio.setframerate(rate)
        audio.writeframes(data.tobytes())
    return buffer.getvalue()


def trim(samples: array.array[int]) -> array.array[int]:
    """Quita el silencio del principio y del final.

    Args:
        samples: Las muestras de un turno.

    Returns:
        Las muestras desde el primer sonido hasta el último.
    """
    loud = [i for i, value in enumerate(samples) if abs(value) > SILENCE_LEVEL]
    if not loud:
        return array.array("h")
    return samples[loud[0] : loud[-1] + 1]


def build_call(
    turns: Sequence[Turn], seed: str
) -> tuple[array.array[int], list[dict[str, object]]]:
    """Pone los turnos uno tras otro, con pausas, y anota cuándo habla cada quien.

    Args:
        turns: Los turnos, en orden.
        seed: Semilla de las pausas (el id del guion), para que el audio
            salga igual cada vez.

    Returns:
        Las muestras de la llamada y sus segmentos (hablante, inicio, fin y
        texto), con el formato del motor ``fixture``.
    """
    rng = random.Random(seed)  # noqa: S311 - pausas de prueba, no criptografía
    call = array.array("h", bytes(SAMPLE_WIDTH * int(EDGE_SECONDS * SOURCE_RATE)))
    segments: list[dict[str, object]] = []
    for index, turn in enumerate(turns):
        if index:
            gap = rng.uniform(MIN_GAP_SECONDS, MAX_GAP_SECONDS)
            call.extend(array.array("h", bytes(SAMPLE_WIDTH * int(gap * SOURCE_RATE))))
        start = len(call) / SOURCE_RATE
        call.extend(turn.samples)
        segments.append(
            {
                "speaker": turn.speaker,
                "start": round(start, TIME_DECIMALS),
                "end": round(len(call) / SOURCE_RATE, TIME_DECIMALS),
                "text": turn.text,
            }
        )
    call.extend(array.array("h", bytes(SAMPLE_WIDTH * int(EDGE_SECONDS * SOURCE_RATE))))
    return call, segments


def _lowpass_kernel() -> list[float]:
    cutoff = PHONE_HIGH_HZ / SOURCE_RATE
    middle = (LOWPASS_TAPS - 1) / 2
    kernel = []
    for n in range(LOWPASS_TAPS):
        x = n - middle
        sinc = 2 * cutoff if x == 0 else math.sin(2 * math.pi * cutoff * x) / (math.pi * x)
        hamming = 0.54 - 0.46 * math.cos(2 * math.pi * n / (LOWPASS_TAPS - 1))
        kernel.append(sinc * hamming)
    total = sum(kernel)
    return [value / total for value in kernel]


def _mu_law(value: float) -> float:
    """Comprime y descomprime con la ley μ (8 bits), como una central telefónica."""
    level = max(-1.0, min(1.0, value / MAX_SAMPLE))
    compressed = math.copysign(math.log1p(MU * abs(level)) / math.log1p(MU), level)
    quantized = round(compressed * 127) / 127
    return math.copysign((math.pow(1 + MU, abs(quantized)) - 1) / MU, quantized) * MAX_SAMPLE


def to_phone(samples: Sequence[int], seed: str) -> list[int]:
    """La llamada con calidad telefónica, a 8 kHz.

    Args:
        samples: La llamada limpia, a 16 kHz.
        seed: Semilla del ruido, para que salga igual cada vez.

    Returns:
        Las muestras a 8 kHz.
    """
    kernel = _lowpass_kernel()
    half = LOWPASS_TAPS // 2
    padded = [0] * half + list(samples) + [0] * half
    step = SOURCE_RATE // PHONE_RATE
    # Filtro y baja a 8 kHz en un paso: solo se calculan las muestras que se quedan.
    narrow = [
        sum(k * padded[i + j] for j, k in enumerate(kernel)) for i in range(0, len(samples), step)
    ]
    # Pasa-altas de primer orden: quita lo de abajo de 300 Hz.
    rc = 1 / (2 * math.pi * PHONE_LOW_HZ)
    alpha = rc / (rc + 1 / PHONE_RATE)
    filtered: list[float] = []
    previous_in = previous_out = 0.0
    for value in narrow:
        previous_out = alpha * (previous_out + value - previous_in)
        previous_in = value
        filtered.append(previous_out)
    speech = [value for value in filtered if abs(value) > SILENCE_LEVEL]
    rms = math.sqrt(sum(v * v for v in speech) / len(speech)) if speech else 0.0
    noise_rms = rms / (10 ** (PHONE_SNR_DB / 20))
    rng = random.Random(f"{seed}-ruido")  # noqa: S311 - ruido de prueba, no criptografía
    return [
        max(-MAX_SAMPLE, min(MAX_SAMPLE, round(_mu_law(value + rng.gauss(0, noise_rms)))))
        for value in filtered
    ]


def fingerprint(content: bytes) -> str:
    """La huella SHA-256 con la que el motor ``fixture`` encuentra el texto."""
    return hashlib.sha256(content).hexdigest()


def _write_transcript(
    directory: Path, content: bytes, guion_id: str, segments: list[dict[str, object]], rate: int
) -> None:
    samples = (len(content) - 44) // SAMPLE_WIDTH
    data = {
        "script": guion_id,
        "language": "es",
        "duration_seconds": round(samples / rate, TIME_DECIMALS),
        "segments": segments,
    }
    path = directory / f"{fingerprint(content)}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _forget_old(directory: Path, guion_id: str) -> None:
    """Borra las transcripciones de una versión anterior de los audios del guion."""
    for path in directory.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("script") == guion_id:
            path.unlink()


def build_guion(guion_path: Path, raw_dir: Path, audios_dir: Path, transcripts_dir: Path) -> str:
    """Arma los dos audios de un guion y sus transcripciones.

    Args:
        guion_path: El guion JSON.
        raw_dir: Donde están los WAV por turno (``<guion>/<nn>.wav``).
        audios_dir: Donde quedan las llamadas.
        transcripts_dir: Donde quedan las transcripciones del motor ``fixture``.

    Returns:
        Una línea con lo que hizo.

    Raises:
        FileNotFoundError: Si falta el WAV de algún turno.
    """
    guion = json.loads(guion_path.read_text(encoding="utf-8"))
    guion_id = str(guion["id"])
    turns = []
    for number, turn in enumerate(guion["turns"], start=1):
        path = raw_dir / guion_id / f"{number:02d}.wav"
        if not path.exists():
            msg = f"Falta {path}: corre antes scripts/sintetizar_guiones.ps1."
            raise FileNotFoundError(msg)
        turns.append(Turn(str(turn["speaker"]), str(turn["text"]), trim(read_wav(path))))
    call, segments = build_call(turns, guion_id)
    clean = wav_bytes(call, SOURCE_RATE)
    phone = wav_bytes(to_phone(call, guion_id), PHONE_RATE)
    audios_dir.mkdir(parents=True, exist_ok=True)
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    _forget_old(transcripts_dir, guion_id)
    (audios_dir / f"{guion_id}.wav").write_bytes(clean)
    (audios_dir / f"{guion_id}{PHONE_SUFFIX}.wav").write_bytes(phone)
    _write_transcript(transcripts_dir, clean, guion_id, segments, SOURCE_RATE)
    _write_transcript(transcripts_dir, phone, guion_id, segments, PHONE_RATE)
    seconds = len(call) / SOURCE_RATE
    return f"{guion_id}: {len(turns)} turnos, {seconds:.1f} s"


def main(argv: Sequence[str] | None = None) -> int:
    """Arma los audios de todos los guiones.

    Args:
        argv: Argumentos de la línea de comandos (``None``, los del proceso).

    Returns:
        0 si todo salió bien.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--guiones", type=Path, default=GUIONES_DIR)
    parser.add_argument("--raw", type=Path, default=RAW_DIR)
    parser.add_argument("--salida", type=Path, default=AUDIOS_DIR)
    parser.add_argument("--transcripciones", type=Path, default=TRANSCRIPTS_DIR)
    args = parser.parse_args(argv)
    for guion_path in sorted(args.guiones.glob("*.json")):
        print(build_guion(guion_path, args.raw, args.salida, args.transcripciones))  # noqa: T201 - salida del script
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
