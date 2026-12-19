"""El audio para el reproductor del navegador (16/12/2026): qué se convierte y cómo.

Audios sintéticos armados en memoria (CLAUDE.md §7): un tono en WAV con
PCM, el mismo con µ-law (un códec de telefonía que se convierte, como el
GSM de la llamada que Benji no pudo escuchar) y un encabezado con el
formato 49 (GSM 6.10).
"""

import io
import struct

import av
import pytest

from app.adapters.media.playback import PlayableCache, needs_conversion
from app.adapters.media.pyav_probe import PyAvProbe
from tests.unit.adapters.test_recode import SOURCE_RATE, make_wav

pytestmark = pytest.mark.anyio

# El campo «format» del bloque «fmt » de un WAV armado con ``wave`` (byte 20).
_FORMAT_OFFSET = 20
_GSM = 49


def _with_format(content: bytes, code: int) -> bytes:
    return content[:_FORMAT_OFFSET] + struct.pack("<H", code) + content[_FORMAT_OFFSET + 2 :]


def _mulaw_wav() -> bytes:
    """El tono de ``make_wav`` en un WAV con µ-law (formato 7)."""
    source = make_wav()
    buffer = io.BytesIO()
    with (
        av.open(io.BytesIO(source), mode="r") as reader,
        av.open(buffer, mode="w", format="wav") as out,
    ):
        stream = out.add_stream("pcm_mulaw", rate=SOURCE_RATE)
        stream.layout = "mono"
        for frame in reader.decode(audio=0):
            frame.pts = None
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return buffer.getvalue()


def test_un_wav_con_pcm_va_tal_cual() -> None:
    assert needs_conversion(make_wav(), "audio/wav") is False


def test_un_wav_de_telefonia_se_convierte() -> None:
    assert needs_conversion(_with_format(make_wav(), _GSM), "audio/wav") is True
    assert needs_conversion(_mulaw_wav(), "audio/wav") is True


def test_amr_y_3gp_se_convierten_y_lo_demas_no() -> None:
    assert needs_conversion(b"x", "audio/amr") is True
    assert needs_conversion(b"x", "audio/3gpp") is True
    assert needs_conversion(b"x", "audio/mpeg") is False
    assert needs_conversion(b"x", "audio/ogg") is False


def test_un_wav_sin_encabezado_que_se_entienda_se_convierte() -> None:
    assert needs_conversion(b"RIFF\x00\x00\x00\x00WAVE", "audio/wav") is True


def test_convierte_a_mp3_que_dura_lo_mismo_y_lo_guarda_en_memoria() -> None:
    cache = PlayableCache(items=1)
    original = _mulaw_wav()
    content, mime_type = cache.playable(original, "audio/wav")
    assert mime_type == "audio/mpeg"
    with av.open(io.BytesIO(content), mode="r") as mp3:
        assert mp3.streams.audio[0].codec_context.name.startswith("mp3")
        assert mp3.duration is not None
        # 11 s del tono; el MP3 suma unos milisegundos de relleno.
        assert abs(mp3.duration / 1_000_000 - 11.0) < 0.2
    # El reproductor pide pedazos: la segunda vez sale de la memoria.
    again, _ = cache.playable(original, "audio/wav")
    assert again is content


def test_la_memoria_guarda_solo_los_ultimos() -> None:
    cache = PlayableCache(items=1)
    first = _mulaw_wav()
    second = _with_format(first, 7)[:-2] + b"\x00\x00"
    content, _ = cache.playable(first, "audio/wav")
    cache.playable(second, "audio/wav")
    assert cache.playable(first, "audio/wav")[0] is not content


def test_lo_que_no_se_puede_leer_va_tal_cual() -> None:
    assert PlayableCache().playable(b"no es audio", "audio/amr") == (b"no es audio", "audio/amr")


async def test_el_probe_lo_hace_en_un_hilo() -> None:
    original = _mulaw_wav()
    content, mime_type = await PyAvProbe().playable(original, "audio/wav")
    assert mime_type == "audio/mpeg"
    assert content != original
