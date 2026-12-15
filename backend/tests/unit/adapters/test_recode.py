"""El recodificador para OpenAI (F7): leer, pasar a MP3 mono de 16 kHz y cortar en silencios.

El audio es sintético: un tono armado en memoria con ``wave``, con silencios
a los 3 y a los 8 segundos (CLAUDE.md §7).
"""

import io
import math
import wave
from array import array

import av
import pytest

from app.adapters.media.recode import (
    SPEECH_RATE,
    AudioTooLongError,
    decode,
    encode_mp3,
    prepare,
    silence_cuts,
    slice_pcm,
)

SOURCE_RATE = 8000  # como una llamada telefónica
SECONDS = 11.0
SILENCES = ((3.0, 3.5), (8.0, 8.5))
BIG = 10 * 1024 * 1024


def _sample(n: int) -> int:
    second = n / SOURCE_RATE
    if any(start <= second < end for start, end in SILENCES):
        return 0
    return round(8000 * math.sin(2 * math.pi * 440 * second))


def make_wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SOURCE_RATE)
        samples = array("h", [_sample(n) for n in range(int(SECONDS * SOURCE_RATE))])
        audio.writeframes(samples.tobytes())
    return buffer.getvalue()


def make_aac(pcm: bytes) -> bytes:
    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format="adts") as container:
        stream = container.add_stream("aac", rate=SPEECH_RATE)
        stream.layout = "mono"
        frame = av.AudioFrame(format="s16", layout="mono", samples=len(pcm) // 2)
        frame.planes[0].update(pcm)
        frame.sample_rate = SPEECH_RATE
        frame.pts = 0
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return buffer.getvalue()


def make_video() -> bytes:
    # Un archivo que FFmpeg sí lee pero que no trae sonido: un cuadro de video.
    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format="avi") as container:
        stream = container.add_stream("mjpeg", rate=1)
        stream.width, stream.height, stream.pix_fmt = 8, 8, "yuvj420p"
        frame = av.VideoFrame(8, 8, "yuvj420p")
        frame.pts = 0
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return buffer.getvalue()


WAV = make_wav()


def test_lee_un_wav_a_pcm_mono_16k() -> None:
    decoded = decode(WAV)

    assert decoded.duration_seconds == pytest.approx(SECONDS, abs=0.05)
    assert len(decoded.pcm) == pytest.approx(SECONDS * SPEECH_RATE * 2, abs=2 * SPEECH_RATE * 0.05)
    loud = array("h", decoded.pcm[: 2 * SPEECH_RATE])
    assert max(loud) > 4000


def test_ilegible_da_valueerror() -> None:
    with pytest.raises(ValueError, match="ilegible"):
        decode(b"esto no es un audio")
    with pytest.raises(ValueError, match="ilegible"):
        decode(b"")
    with pytest.raises(ValueError, match="ilegible"):
        decode(make_video())


def test_deja_de_leer_en_cuanto_pasa_del_tope() -> None:
    with pytest.raises(AudioTooLongError):
        decode(WAV, max_seconds=SECONDS / 2)

    assert decode(WAV, max_seconds=SECONDS + 0.5).duration_seconds == pytest.approx(
        SECONDS, abs=0.05
    )


def test_mp3_mono_16k_se_vuelve_a_leer_con_la_misma_duracion() -> None:
    decoded = decode(WAV)

    encoded = encode_mp3(decoded.pcm)

    assert (encoded.mime_type, encoded.extension) == ("audio/mpeg", "mp3")
    with av.open(io.BytesIO(encoded.content)) as container:
        stream = container.streams.audio[0]
        assert (stream.rate, stream.channels) == (SPEECH_RATE, 1)
    assert decode(encoded.content).duration_seconds == pytest.approx(SECONDS, abs=0.15)
    # 48 kbps: 6 KB por segundo, unos 66 KB por los 11 s.
    assert len(encoded.content) < 80_000


def test_tipo_aceptado_y_chico_va_tal_cual() -> None:
    decoded = decode(WAV)

    same = prepare(WAV, "audio/wav", decoded, max_bytes=BIG)
    too_big = prepare(WAV, "audio/wav", decoded, max_bytes=len(WAV) - 1)

    assert (same.content, same.mime_type, same.extension) == (WAV, "audio/wav", "wav")
    assert (too_big.mime_type, too_big.extension) == ("audio/mpeg", "mp3")
    assert len(too_big.content) < len(WAV)


def test_amr_o_aac_se_recodifica() -> None:
    # PyAV no escribe AMR (no trae su codificador): AAC suelto tampoco está
    # en los tipos que OpenAI recibe, así que también se recodifica.
    aac = make_aac(decode(WAV).pcm)
    decoded = decode(aac)

    encoded = prepare(aac, "audio/aac", decoded, max_bytes=BIG)

    assert (encoded.mime_type, encoded.extension) == ("audio/mpeg", "mp3")
    assert decode(encoded.content).duration_seconds == pytest.approx(SECONDS, abs=0.2)
    with pytest.raises(ValueError, match="muy grande"):
        prepare(aac, "audio/aac", decoded, max_bytes=1000)


def test_cortes_caen_en_el_silencio() -> None:
    pcm = decode(WAV).pcm

    windows = silence_cuts(pcm, max_seconds=6)

    assert len(windows) == 3
    assert windows[0][0] == 0.0
    assert windows[-1][1] == pytest.approx(SECONDS, abs=0.05)
    first_cut, second_cut = windows[0][1], windows[1][1]
    assert SILENCES[0][0] <= first_cut <= SILENCES[0][1]
    assert SILENCES[1][0] <= second_cut <= SILENCES[1][1]
    assert all(end - start <= 6 for start, end in windows)
    # Seguidas y sin huecos.
    assert [start for start, _ in windows[1:]] == [end for _, end in windows[:-1]]
    # Un audio corto es una sola ventana; un pedazo mide lo que dice.
    assert silence_cuts(pcm, max_seconds=60) == [(0.0, pytest.approx(SECONDS, abs=0.05))]
    assert len(slice_pcm(pcm, 1.0, 2.5)) == int(1.5 * SPEECH_RATE) * 2
