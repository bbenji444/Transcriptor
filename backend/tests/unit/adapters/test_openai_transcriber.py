"""El motor OpenAI (F7) con un OpenAI falso: híbrido, diarize, texto, ventanas, pistas y errores.

Nunca llama a la nube: las respuestas son las grabadas de los audios
sintéticos (``tests/fixtures/openai``) o inventadas con su misma forma. El
diarize siempre contesta en stream (SSE): las respuestas grabadas sin stream
se mandan como sus eventos ``transcript.text.segment``. El audio es el tono
sintético de ``test_recode`` (11 s, silencios a los 3 y 8 s); para partir el
diarize se achican las constantes, como si el tono fuera largo.
"""

import asyncio
import json
import logging
import threading
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest

from app.adapters.media.recode import decode
from app.adapters.openai.client import FormFile, OpenAIClient, OpenAIOptions
from app.adapters.transcription import openai as engine
from app.adapters.transcription.openai import (
    TEXT_PROMPT,
    OpenAITranscribeOptions,
    OpenAITranscriber,
    TranscribeMode,
)
from app.application.ports.transcriber import AudioInput
from app.domain.alignment import merge_turns
from app.domain.speakers import doubtful_speakers
from app.domain.transcription import (
    AUDIO_TOO_HEAVY,
    SPEAKERS_FAILED,
    UNAVAILABLE_RETRYING,
    UNTRANSCRIBABLE_AUDIO,
    Segment,
    TranscriberUnavailableError,
    TranscriptionFailedError,
    word_error_rate,
)
from tests.unit.adapters.test_recode import make_wav

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
DIARIZE = "gpt-4o-transcribe-diarize"
TEXT = "gpt-transcribe"
WAV = make_wav()
AUDIO = AudioInput(WAV, "audio-7.wav", "audio/wav")
HINTS = ("el pollo", "la merca")
# Lo que muestra una ficha que solo trae parte de los bytes de una letra.
REPLACEMENT = chr(0xFFFD)


def recorded(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "openai" / name).read_text("utf-8"))
    return data


def script(audio: str) -> str:
    data = json.loads((FIXTURES / "guiones" / f"{audio}.json").read_text("utf-8"))
    return " ".join(turn["text"] for turn in data["turns"])


@dataclass
class Sent:
    """Una petición que recibió el OpenAI falso."""

    fields: list[tuple[str, str]]
    filename: str
    timeout: float
    content_type: str = ""
    content: bytes = b""

    def values(self, name: str) -> list[str]:
        return [value for key, value in self.fields if key == name]


def parse(request: httpx2.Request) -> Sent:
    boundary = request.headers["content-type"].split("boundary=")[1]
    fields: list[tuple[str, str]] = []
    filename = content_type = ""
    content = b""
    for part in request.content.split(b"--" + boundary.encode())[1:-1]:
        head, _, value = part.removeprefix(b"\r\n").partition(b"\r\n\r\n")
        value = value.removesuffix(b"\r\n")
        headers = head.decode("latin-1")
        name = headers.split('name="')[1].split('"')[0]
        if 'filename="' in headers:
            filename = headers.split('filename="')[1].split('"')[0]
            content_type = headers.lower().split("content-type:")[1].split()[0]
            content = value
        else:
            fields.append((name, value.decode("utf-8")))
    timeout = float(request.extensions["timeout"]["read"])
    return Sent(fields, filename, timeout, content_type, content)


Reply = httpx2.Response | Callable[[Sent], Awaitable[httpx2.Response]]


@dataclass
class FakeOpenAI:
    """Contesta según el modelo del formulario y guarda lo que recibió."""

    text: list[Reply] = field(default_factory=list)
    diarize: list[Reply] = field(default_factory=list)
    sent: list[Sent] = field(default_factory=list)

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        sent = parse(request)
        self.sent.append(sent)
        queue = self.diarize if sent.values("model") == [DIARIZE] else self.text
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        return reply if isinstance(reply, httpx2.Response) else await reply(sent)

    def of(self, model: str) -> list[Sent]:
        return [sent for sent in self.sent if sent.values("model") == [model]]


async def no_wait(seconds: float) -> None:
    del seconds


def transcriber(server: FakeOpenAI, **changes: Any) -> OpenAITranscriber:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(server))
    api = OpenAIClient(
        client, OpenAIOptions("llave", base_url="https://openai.test"), sleep=no_wait
    )
    values: dict[str, Any] = {
        "mode": TranscribeMode.HYBRID,
        "text_model": TEXT,
        "diarize_model": DIARIZE,
        "language": "es",
        "timeout_seconds": 30.0,
        "max_keywords": 50,
        "diarize_fallback": "text",
        "max_audio_seconds": 3600.0,
    }
    return OpenAITranscriber(api, OpenAITranscribeOptions(**{**values, **changes}))


def ok(body: dict[str, Any]) -> httpx2.Response:
    return httpx2.Response(200, json=body)


def sse(*events: dict[str, Any], done: bool = True) -> httpx2.Response:
    """Un stream del diarize: los eventos, el ``transcript.text.done`` y ``[DONE]``."""
    sent = [*events]
    if done:
        sent.append({"type": "transcript.text.done", "text": "", "usage": {"type": "tokens"}})
    lines = "".join(f"data: {json.dumps(event, ensure_ascii=False)}\n\n" for event in sent)
    return httpx2.Response(
        200,
        content=(lines + "data: [DONE]\n\n").encode(),
        headers={"content-type": "text/event-stream"},
    )


def streamed(body: dict[str, Any]) -> httpx2.Response:
    """Una respuesta grabada sin stream (``diarized_json``) como la manda el stream."""
    return sse(*body["segments"])


def segments(*phrases: tuple[str, float, float, str]) -> list[dict[str, Any]]:
    return [
        {"type": "transcript.text.segment", "speaker": s, "start": a, "end": b, "text": f" {t}"}
        for s, a, b, t in phrases
    ]


def diarized(*phrases: tuple[str, float, float, str]) -> httpx2.Response:
    return sse(*segments(*phrases))


# --- híbrido ---------------------------------------------------------------------


async def test_hibrido_usa_las_dos_respuestas_grabadas_y_avisa_diarizing() -> None:
    announced = asyncio.Event()
    stages: list[str] = []

    async def diarize_after_text(sent: Sent) -> httpx2.Response:
        del sent
        # El diarize solo contesta cuando ya se avisó la etapa: el aviso llega
        # mientras el diarize sigue corriendo.
        await asyncio.wait_for(announced.wait(), timeout=5)
        return streamed(recorded("diarize-02-cuota.json"))

    async def on_diarizing() -> None:
        stages.append("diarizing")
        announced.set()

    server = FakeOpenAI(
        text=[ok(recorded("transcribe-02-cuota-logprobs.json"))], diarize=[diarize_after_text]
    )

    transcript = await transcriber(server).transcribe(AUDIO, HINTS, on_diarizing=on_diarizing)

    assert stages == ["diarizing"]
    assert transcript.engine == f"openai/{TEXT}+{DIARIZE}"
    assert (transcript.language, transcript.speakers) == ("es", ("A", "B"))
    # El stream no dice cuánto dura el audio: vale lo que midió el motor al leerlo.
    assert transcript.duration_seconds == pytest.approx(11.0, abs=0.05)
    assert word_error_rate(script("02-cuota"), transcript.text) == 0.0
    # Frases juntas en turnos: la llamada de 21 frases queda en 7 renglones.
    assert len(transcript.segments) == 7
    assert transcript.segments == merge_turns(transcript.segments)
    [text_request] = server.of(TEXT)
    assert text_request.values("keywords[]") == list(HINTS)
    assert text_request.values("include[]") == ["logprobs"]
    assert text_request.values("languages[]") == ["es"]
    assert text_request.values("prompt") == [TEXT_PROMPT]
    [diarize_request] = server.of(DIARIZE)
    assert diarize_request.values("chunking_strategy") == ["auto"]
    assert diarize_request.values("response_format") == ["diarized_json"]
    assert diarize_request.values("stream") == ["true"]
    assert diarize_request.values("language") == ["es"]
    assert diarize_request.values("prompt") == []
    assert diarize_request.values("keywords[]") == []
    # El WAV chico va tal cual, con su nombre neutro.
    assert {text_request.filename, diarize_request.filename} == {"audio-7.wav"}


def test_hibrido_nombre_del_motor() -> None:
    server = FakeOpenAI()

    assert transcriber(server).name == "openai/gpt-transcribe+gpt-4o-transcribe-diarize"
    assert transcriber(server, mode=TranscribeMode.DIARIZE).name == f"openai/{DIARIZE}"
    assert transcriber(server, mode=TranscribeMode.TEXT).name == f"openai/{TEXT}"


async def test_hibrido_sin_huecos_en_las_letras_si_una_se_queda_sin_palabras() -> None:
    # Inventada: el diarize oye una muletilla de una voz al inicio («eh») que
    # gpt-transcribe no escribe. Esa frase se queda sin palabras y se quita:
    # las letras que quedan se nombran otra vez desde «A», sin hueco.
    phrases = (
        ("A", 0.0, 0.4, "eh"),
        ("B", 0.6, 2.5, "hola qué tal cómo estás"),
        ("C", 2.7, 5.0, "bien gracias y tú qué cuentas"),
        ("B", 5.2, 8.0, "pues aquí nada más trabajando"),
    )
    text = " ".join(p[3] for p in phrases[1:])
    server = FakeOpenAI(text=[ok({"text": text})], diarize=[diarized(*phrases)])

    transcript = await transcriber(server).transcribe(AUDIO)

    assert [(s.speaker, s.text) for s in transcript.segments] == [
        ("A", "hola qué tal cómo estás"),
        ("B", "bien gracias y tú qué cuentas"),
        ("A", "pues aquí nada más trabajando"),
    ]
    assert transcript.speakers == ("A", "B")


async def test_hibrido_reune_la_oracion_que_el_diarize_partio() -> None:
    # Inventada: el diarize pone «papeles» en la voz que contesta, aunque el
    # texto dice que cierra la pregunta de la otra (bordes de turno, 14/12/2026).
    phrases = (
        ("A", 0.5, 2.5, "oye ya tienes los"),
        ("B", 2.6, 6.0, "papeles sí ya los tengo"),
    )
    text = "Oye, ¿ya tienes los papeles? Sí, ya los tengo."
    server = FakeOpenAI(text=[ok({"text": text})], diarize=[diarized(*phrases)])

    transcript = await transcriber(server).transcribe(AUDIO)

    assert [(s.speaker, s.start, s.end, s.text) for s in transcript.segments] == [
        ("A", 0.5, 2.5, "Oye, ¿ya tienes los papeles?"),
        ("B", 2.6, 6.0, "Sí, ya los tengo."),
    ]


async def test_si_falla_el_aviso_sigue(caplog: pytest.LogCaptureFixture) -> None:
    async def broken() -> None:
        msg = "la base no respondió"
        raise RuntimeError(msg)

    async def slow_diarize(sent: Sent) -> httpx2.Response:
        del sent
        # Tarda más que el texto, como el de verdad (20 a 34 s contra 2 s).
        await asyncio.sleep(0.2)
        return diarized(("A", 0.5, 1.5, "ya llegó"))

    server = FakeOpenAI(text=[ok({"text": "Ya llegó."})], diarize=[slow_diarize])

    transcript = await transcriber(server).transcribe(AUDIO, on_diarizing=broken)

    assert transcript.text == "Ya llegó."
    assert "No se pudo avisar que faltan los hablantes" in caplog.text
    # Sin a quién avisar (los scripts de comparación), transcribe igual.
    assert (await transcriber(server).transcribe(AUDIO)).text == "Ya llegó."


async def test_si_el_texto_falla_queda_el_diarize(caplog: pytest.LogCaptureFixture) -> None:
    server = FakeOpenAI(
        text=[httpx2.Response(400, json={"error": {"type": "invalid_request_error"}})],
        diarize=[diarized(("A", 0.5, 1.5, "ya llegó"), ("B", 2.0, 3.0, "órale"))],
    )

    transcript = await transcriber(server).transcribe(AUDIO)

    assert [(s.speaker, s.text) for s in transcript.segments] == [("A", "ya llegó"), ("B", "órale")]
    assert transcript.engine == f"openai/{DIARIZE}"
    assert "El texto no está disponible" in caplog.text


async def test_falla_de_reintento_cancela_la_otra() -> None:
    cancelled = asyncio.Event()

    async def slow_diarize(sent: Sent) -> httpx2.Response:
        del sent
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ok({})  # pragma: no cover - la cancelan antes

    server = FakeOpenAI(text=[httpx2.Response(503)], diarize=[slow_diarize])

    with pytest.raises(TranscriberUnavailableError) as caught:
        await transcriber(server).transcribe(AUDIO)

    assert "falla" in caught.value.detail
    assert cancelled.is_set()


@pytest.mark.parametrize(
    ("diarize", "fallback", "message"),
    [
        (sse(*segments(("A", 0.5, 2.5, "ya llegó")), done=False), "text", "no se entiende"),
        ("callado", "text", "dejó de contestar"),
        (
            httpx2.Response(404, json={"error": {"code": "model_not_found"}}),
            "fail",
            "OPENAI_DIARIZE",
        ),
    ],
    ids=["respuesta-rara", "no-contesta", "ya-no-existe-con-fail"],
)
async def test_si_el_diarize_falla_sin_caer_a_texto_no_espera_el_texto(
    diarize: httpx2.Response | str,
    fallback: str,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # El texto se descartaría siempre: esperarlo (y pagar sus ventanas que
    # aún no salen) no sirve. Se cancela en cuanto falla el diarize.
    monkeypatch.setattr(engine, "_STREAM_LATENCY_FACTOR", 0.0)
    monkeypatch.setattr(engine, "_STREAM_MARGIN_SECONDS", 0.2)
    text_sent = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow_text(sent: Sent) -> httpx2.Response:
        del sent
        text_sent.set()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return ok({})  # pragma: no cover - la cancelan antes

    async def failing_diarize(sent: Sent) -> httpx2.Response:
        del sent
        # El diarize falla con la petición del texto ya en camino.
        await asyncio.wait_for(text_sent.wait(), timeout=5)
        if isinstance(diarize, str):
            await asyncio.sleep(3600)  # nunca contesta: el tope corta
        return diarize if isinstance(diarize, httpx2.Response) else ok({})

    server = FakeOpenAI(text=[slow_text], diarize=[failing_diarize])

    with pytest.raises(TranscriberUnavailableError) as caught:
        await asyncio.wait_for(
            transcriber(server, diarize_fallback=fallback).transcribe(AUDIO), timeout=5
        )
    assert message in caught.value.detail

    assert cancelled.is_set()


# --- solo diarize y solo texto ------------------------------------------------------


async def test_diarize_solo_junta_turnos() -> None:
    body = recorded("diarize-01-bodega-telefono.json")
    server = FakeOpenAI(diarize=[streamed(body)])

    transcript = await transcriber(server, mode=TranscribeMode.DIARIZE).transcribe(AUDIO, HINTS)

    phrases = [
        Segment(s["speaker"], s["start"], s["end"], s["text"].strip()) for s in body["segments"]
    ]
    assert transcript.segments == merge_turns(phrases)
    assert len(transcript.segments) < len(phrases)
    assert transcript.engine == f"openai/{DIARIZE}"
    assert transcript.duration_seconds == pytest.approx(11.0, abs=0.05)
    assert server.of(TEXT) == []


# --- diarize en stream y en pedazos ----------------------------------------------------


async def test_diarize_va_en_stream_e_ignora_los_delta() -> None:
    # El stream grabado del guion sintético: un «delta» y 12 frases.
    sse_body = (FIXTURES / "openai" / "diarize-stream-corto-adaptado.sse").read_bytes()
    server = FakeOpenAI(diarize=[httpx2.Response(200, content=sse_body)])

    transcript = await transcriber(
        server, mode=TranscribeMode.DIARIZE, timeout_seconds=900
    ).transcribe(AUDIO)

    [sent] = server.of(DIARIZE)
    assert sent.values("stream") == ["true"]
    assert sent.values("chunking_strategy") == ["auto"]
    assert sent.values("response_format") == ["diarized_json"]
    # Cada lectura espera 120 s sin eventos; TRANSCRIPTION_TIMEOUT_SECONDS ya no manda aquí.
    assert sent.timeout == 120.0
    # El «delta» repite «Bueno,»: si no se ignorara saldría dos veces.
    assert transcript.text.count("Bueno,") == 1
    assert transcript.speakers == ("A", "B")
    # 12 frases en 5 turnos: A, B, A, B, A.
    assert len(transcript.segments) == 5
    assert transcript.segments[0].start == 0.0


async def test_diarize_hasta_1380_s_va_en_una_sola_peticion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (engine.DIARIZE_MAX_SECONDS, engine._DIARIZE_SINGLE_MAX_SECONDS) == (1400.0, 1380.0)
    # Pedazos de 6 s, pero el tono (11 s) no pasa del tope de una sola petición.
    monkeypatch.setattr(engine, "DIARIZE_PIECE_SECONDS", 6.0)
    monkeypatch.setattr(engine, "_DIARIZE_SINGLE_MAX_SECONDS", 11.5)
    server = FakeOpenAI(diarize=[diarized(("B", 0.5, 2.5, "ya llegó"), ("A", 3.6, 5.0, "órale"))])

    transcript = await transcriber(server, mode=TranscribeMode.DIARIZE).transcribe(AUDIO)

    assert [sent.filename for sent in server.of(DIARIZE)] == ["audio-7.wav"]
    # Las letras del diarize se vuelven a nombrar en orden de aparición.
    assert [(s.speaker, s.text) for s in transcript.segments] == [
        ("A", "ya llegó"),
        ("B", "órale"),
    ]


@pytest.fixture
def long_tone(monkeypatch: pytest.MonkeyPatch) -> tuple[float, float]:
    """El tono de 11 s como si fuera largo: dos pedazos con 6 s de traslape.

    Returns:
        El corte (en el silencio de los 8 s) y dónde empieza el pedazo 2.
    """
    monkeypatch.setattr(engine, "_DIARIZE_SINGLE_MAX_SECONDS", 10.0)
    monkeypatch.setattr(engine, "DIARIZE_PIECE_SECONDS", 6.0)
    monkeypatch.setattr(engine, "DIARIZE_OVERLAP_SECONDS", 6.0)
    # silence_cuts busca el silencio en todo el pedazo: el margen se achica igual.
    monkeypatch.setattr(engine, "_DIARIZE_CUT_SLACK_SECONDS", 3.0)
    pcm = decode(WAV).pcm
    [(_, cut), (start, end)] = engine._diarize_cuts(pcm, 11.0)
    assert 8.0 <= cut <= 8.5
    assert (start, end) == (cut, pytest.approx(11.0, abs=0.05))
    return cut, cut - 6.0


def by_piece(
    cut: float, second_start: float, new_voice: str
) -> Callable[[Sent], Awaitable[httpx2.Response]]:
    """El diarize falso de cada pedazo; el segundo pone las letras al revés."""
    # Tiempos del audio completo: voz 1, voz 2, voz 1 y, después del corte,
    # una frase de la voz 2 (o de una voz nueva).
    first = [("A", 0.2, 2.9, "Ya llegó el pollo."), ("B", 3.2, 5.4, "¿Cuánto?")]
    first.append(("A", 5.6, 7.9, "Diez kilos."))
    assert cut < 8.6
    second = [("A", 3.2, 5.4, "¿Cuánto?"), ("B", 5.6, 7.9, "Diez kilos.")]
    second.append((new_voice, 8.6, 10.5, "Mañana temprano."))

    async def answer(sent: Sent) -> httpx2.Response:
        if sent.filename == "audio-7-d1.mp3":
            return diarized(*first)
        assert sent.filename == "audio-7-d2.mp3"
        return diarized(*[(s, a - second_start, b - second_start, t) for s, a, b, t in second])

    return answer


@pytest.mark.parametrize(
    ("new_voice", "last"),
    [("A", "B"), ("C", "C")],
    ids=["letras-invertidas", "hablante-nuevo-en-el-pedazo-2"],
)
@pytest.mark.parametrize("mode", [TranscribeMode.DIARIZE, TranscribeMode.HYBRID])
async def test_audio_largo_parte_el_diarize_con_traslape(
    long_tone: tuple[float, float], mode: TranscribeMode, new_voice: str, last: str
) -> None:
    cut, second_start = long_tone
    text = "Ya llegó el pollo. ¿Cuánto? Diez kilos. Mañana temprano."
    server = FakeOpenAI(text=[ok({"text": text})], diarize=[by_piece(cut, second_start, new_voice)])

    transcript = await transcriber(server, mode=mode).transcribe(AUDIO)

    pieces = sorted(server.of(DIARIZE), key=lambda sent: sent.filename)
    assert [(s.filename, s.content_type) for s in pieces] == [
        ("audio-7-d1.mp3", "audio/mpeg"),
        ("audio-7-d2.mp3", "audio/mpeg"),
    ]
    assert all(s.values("stream") == ["true"] for s in pieces)
    # El pedazo 2 empieza 6 s antes del corte: se enciman de 2.4 a 8.4 s.
    first, second = (decode(s.content).duration_seconds for s in pieces)
    assert first == pytest.approx(cut, abs=0.15)
    assert second == pytest.approx(11.0 - second_start, abs=0.15)
    # Ninguna frase de la zona común sale dos veces y la voz 1 es siempre «A».
    assert [(s.speaker, s.text) for s in transcript.segments] == [
        ("A", "Ya llegó el pollo."),
        ("B", "¿Cuánto?"),
        ("A", "Diez kilos."),
        (last, "Mañana temprano."),
    ]
    assert transcript.segments[-1].start == pytest.approx(8.6)


async def test_tope_de_cada_peticion_del_diarize_escala_con_su_duracion(
    long_tone: tuple[float, float], monkeypatch: pytest.MonkeyPatch
) -> None:
    cut, _ = long_tone
    monkeypatch.setattr(engine, "DIARIZE_OVERLAP_SECONDS", 2.0)
    deadlines: dict[str, float] = {}
    original = OpenAIClient.stream_form

    def spy(
        self: OpenAIClient, path: str, fields: Any, file: FormFile, **options: float
    ) -> AsyncGenerator[dict[str, Any]]:
        deadlines[file.filename] = options["deadline"]
        return original(self, path, fields, file, **options)

    monkeypatch.setattr(OpenAIClient, "stream_form", spy)
    server = FakeOpenAI(diarize=[diarized(("A", 0.5, 2.5, "ya llegó"))])

    await transcriber(server, mode=TranscribeMode.DIARIZE, timeout_seconds=900).transcribe(AUDIO)

    # duración × 0.6 + 120 s por petición; TRANSCRIPTION_TIMEOUT_SECONDS (900) no cuenta.
    assert deadlines == {
        "audio-7-d1.mp3": pytest.approx(cut * 0.6 + 120),
        "audio-7-d2.mp3": pytest.approx((11.0 - (cut - 2.0)) * 0.6 + 120, abs=0.01),
    }
    monkeypatch.undo()
    deadlines.clear()
    monkeypatch.setattr(OpenAIClient, "stream_form", spy)

    await transcriber(server, mode=TranscribeMode.DIARIZE).transcribe(AUDIO)

    assert deadlines == {"audio-7.wav": pytest.approx(11.0 * 0.6 + 120, abs=0.05)}


@pytest.mark.parametrize("mode", [TranscribeMode.HYBRID, TranscribeMode.DIARIZE])
async def test_400_por_duracion_no_cae_a_texto_sin_avisar(
    mode: TranscribeMode, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No debería pasar (nada de más de 1400 s sale), pero si pasa no se
    # disfraza de «sin hablantes»: es un error claro. El tono (11 s) hace de
    # un audio que roza el tope.
    monkeypatch.setattr(engine, "_DIARIZE_NEAR_MAX_SECONDS", 10.0)
    too_long = httpx2.Response(400, json=recorded("error-400-duracion-1510s.json"))
    server = FakeOpenAI(text=[ok({"text": "Ya llegó."})], diarize=[too_long])

    with pytest.raises(TranscriptionFailedError) as caught:
        await transcriber(server, mode=mode).transcribe(AUDIO)
    assert "1400 s" in caught.value.detail
    assert caught.value.message == SPEAKERS_FAILED

    assert len(server.of(DIARIZE)) == 1
    assert "OpenAI rechazó la duración de un pedazo del diarize" in caplog.text
    assert "El diarize no está disponible" not in caplog.text


@pytest.mark.parametrize(
    "body",
    [
        "error-400-diarize-sin-chunking.json",
        "error-400-diarize-con-prompt.json",
        "error-400-language-y-languages.json",
        "error-400-duracion-1510s.json",
    ],
    ids=["param-chunking_strategy", "param-prompt", "sin-param", "duracion-lejos-del-tope"],
)
async def test_otro_400_invalid_value_del_diarize_cae_a_texto(
    body: str, caplog: pytest.LogCaptureFixture
) -> None:
    # Las respuestas grabadas: el diarize también contesta 400 invalid_value
    # por un parámetro (chunking_strategy, prompt), y gpt-transcribe sin param
    # por language y languages juntos. Lejos del tope de 1400 s ninguno es
    # «demasiado largo» (un sucesor del modelo podría rechazar así un
    # parámetro, o tener otro tope): con OPENAI_DIARIZE_FALLBACK=text sigue
    # sin hablantes, como cualquier rechazo del diarize.
    server = FakeOpenAI(
        text=[ok({"text": "Ya llegó."})], diarize=[httpx2.Response(400, json=recorded(body))]
    )

    transcript = await transcriber(server).transcribe(AUDIO)

    assert transcript.engine == f"openai/{TEXT}"
    assert transcript.text == "Ya llegó."
    assert "El diarize no está disponible" in caplog.text
    assert "OpenAI rechazó la duración" not in caplog.text


async def test_nada_de_mas_de_1400_s_sale_al_diarize(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine, "DIARIZE_MAX_SECONDS", 10.0)
    server = FakeOpenAI(diarize=[diarized(("A", 0.5, 2.5, "ya llegó"))])

    with pytest.raises(TranscriptionFailedError) as caught:
        await transcriber(server, mode=TranscribeMode.DIARIZE).transcribe(AUDIO)
    assert "1400 s" in caught.value.detail

    assert server.sent == []


async def test_diarize_que_no_contesta_no_se_reintenta(monkeypatch: pytest.MonkeyPatch) -> None:
    # Tope total de 0.2 s: el diarize falso nunca contesta.
    monkeypatch.setattr(engine, "_STREAM_LATENCY_FACTOR", 0.0)
    monkeypatch.setattr(engine, "_STREAM_MARGIN_SECONDS", 0.2)

    async def silent(sent: Sent) -> httpx2.Response:
        del sent
        await asyncio.sleep(3600)
        return ok({})  # pragma: no cover - el tope corta antes

    server = FakeOpenAI(text=[ok({"text": "Ya llegó."})], diarize=[silent])

    with pytest.raises(TranscriberUnavailableError) as caught:
        await transcriber(server).transcribe(AUDIO)
    assert "dejó de contestar" in caught.value.detail

    # Una sola petición: el trabajador lo reintenta con su propia espera.
    assert len(server.of(DIARIZE)) == 1


@pytest.mark.parametrize(
    "reply",
    [
        sse(*segments(("A", 0.5, 2.5, "ya llegó")), done=False),
        sse({"type": "transcript.text.segment", "speaker": "A"}),
    ],
    ids=["sin-done", "frase-sin-tiempos"],
)
async def test_stream_del_diarize_raro(reply: httpx2.Response) -> None:
    server = FakeOpenAI(diarize=[reply])

    with pytest.raises(TranscriberUnavailableError) as caught:
        await transcriber(server, mode=TranscribeMode.DIARIZE).transcribe(AUDIO)
    assert "no se entiende" in caught.value.detail


# --- voces dudosas ---------------------------------------------------------------------


@pytest.mark.parametrize("mode", [TranscribeMode.DIARIZE, TranscribeMode.HYBRID])
async def test_un_pedazo_de_una_voz_dudosa_entre_dos_de_otra_toma_su_letra(
    mode: TranscribeMode, caplog: pytest.LogCaptureFixture
) -> None:
    # Inventada: el diarize le pone otra letra a dos palabras en medio de A
    # (como en una llamada real del 14/12/2026), y esa letra no vuelve.
    phrases = (
        ("A", 0.0, 3.0, "uno dos tres cuatro"),
        ("B", 3.2, 6.0, "cinco seis siete ocho"),
        ("A", 6.2, 6.5, "nueve"),
        ("C", 6.5, 7.1, "diez once"),
        ("A", 7.2, 7.6, "doce"),
        ("B", 8.0, 11.0, "trece catorce quince dieciséis"),
    )
    text = " ".join(p[3] for p in phrases)
    server = FakeOpenAI(text=[ok({"text": text})], diarize=[diarized(*phrases)])
    caplog.set_level(logging.INFO)

    transcript = await transcriber(server, mode=mode).transcribe(AUDIO)

    assert [(s.speaker, s.text) for s in transcript.segments] == [
        ("A", "uno dos tres cuatro"),
        ("B", "cinco seis siete ocho"),
        ("A", "nueve diez once doce"),
        ("B", "trece catorce quince dieciséis"),
    ]
    # El log dice cuántos pedazos se suavizaron, sin su texto.
    [record] = [
        r for r in caplog.records if r.getMessage() == "Pedazos de voces dudosas suavizados"
    ]
    assert record.__dict__["pieces"] == 1
    assert "diez" not in str(record.__dict__)


@pytest.mark.parametrize("mode", [TranscribeMode.DIARIZE, TranscribeMode.HYBRID])
async def test_quien_contesta_y_pasa_el_telefono_conserva_su_letra(
    mode: TranscribeMode, caplog: pytest.LogCaptureFixture
) -> None:
    # Inventada: B contesta, habla poco con A y pasa el teléfono a C. B es
    # dudosa, pero su primer renglón abre la llamada: no todo lo suyo es un
    # pedazo entre dos de otra voz, así que es una persona y no se suaviza.
    # Con puntuación, como la escriben los dos modelos: sin ella cada renglón
    # seguiría la oración del anterior y el híbrido los reuniría.
    phrases = (
        ("B", 0.5, 1.0, "¿Bueno?"),
        ("A", 1.3, 3.0, "Buenas tardes, ¿se encuentra?"),
        ("B", 3.3, 4.0, "Sí, espéreme."),
        ("A", 4.2, 4.6, "Gracias."),
        ("C", 5.0, 6.0, "¿Quién habla?"),
        ("A", 6.2, 8.0, "Uno, dos, tres, cuatro."),
        ("C", 8.2, 10.0, "Cinco, seis, siete, ocho."),
    )
    text = " ".join(p[3] for p in phrases)
    server = FakeOpenAI(text=[ok({"text": text})], diarize=[diarized(*phrases)])

    transcript = await transcriber(server, mode=mode).transcribe(AUDIO)

    # Las letras se nombran en orden de aparición: B (quien contesta) es «A».
    letters = {"B": "A", "A": "B", "C": "C"}
    assert [(s.speaker, s.text) for s in transcript.segments] == [
        (letters[s], t) for s, _, _, t in phrases
    ]
    assert "suavizados" not in caplog.text


@pytest.mark.parametrize(
    ("words", "expected", "doubtful"),
    [
        (
            ("a las", "diez."),
            [("A", "¿Bueno?"), ("B", "Diez kilos de pollo. Mañana a las diez.")],
            frozenset[str](),
        ),
        (
            ("a las diez", "en punto."),
            [
                ("A", "¿Bueno?"),
                ("B", "Diez kilos de pollo. Mañana"),
                ("C", "a las diez"),
                ("B", "en punto."),
            ],
            frozenset({"C"}),
        ),
    ],
    ids=["dos-palabras-se-suavizan", "tres-palabras-quedan-dudosas"],
)
@pytest.mark.parametrize("mode", [TranscribeMode.DIARIZE, TranscribeMode.HYBRID])
async def test_voces_dudosas_se_juzgan_con_los_pedazos_del_diarize_ya_unidos(
    long_tone: tuple[float, float],
    mode: TranscribeMode,
    words: tuple[str, str],
    expected: list[tuple[str, str]],
    doubtful: frozenset[str],
) -> None:
    # La voz 2 solo habla antes del pedazo 2: en él solo hay dos letras (la
    # voz 1 y el pedacito de en medio) y, visto solo, nada es dudoso. Una
    # vez unidos los pedazos son tres letras y el pedacito sí es dudoso.
    cut, second_start = long_tone
    assert 1.8 < second_start < 2.6 and cut < 8.6
    middle, after = words
    first = [("A", 0.2, 1.8, "¿Bueno?"), ("B", 2.6, 7.6, "Diez kilos de pollo.")]
    # El pedazo 2 pone sus letras desde «A»: la voz 1 es «A» ahí.
    second = [
        ("A", 2.6, 7.6, "Diez kilos de pollo."),
        ("A", 8.6, 9.0, "Mañana"),
        ("B", 9.05, 9.6, middle),
        ("A", 9.7, 10.6, after),
    ]

    async def answer(sent: Sent) -> httpx2.Response:
        if sent.filename == "audio-7-d1.mp3":
            return diarized(*first)
        assert sent.filename == "audio-7-d2.mp3"
        return diarized(*[(s, a - second_start, b - second_start, t) for s, a, b, t in second])

    text = " ".join(phrase[3] for phrase in [first[0], *second])
    server = FakeOpenAI(text=[ok({"text": text})], diarize=[answer])

    transcript = await transcriber(server, mode=mode).transcribe(AUDIO)

    assert len(server.of(DIARIZE)) == 2
    assert [(s.speaker, s.text) for s in transcript.segments] == expected
    assert doubtful_speakers(transcript.segments) == doubtful


async def test_texto_solo_un_segmento_por_ventana() -> None:
    body = recorded("transcribe-02-cuota-logprobs.json")
    server = FakeOpenAI(text=[ok(body)])

    transcript = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    [segment] = transcript.segments
    assert (segment.speaker, segment.start) == ("A", 0.0)
    assert segment.end == pytest.approx(11.0, abs=0.05)
    assert segment.text == " ".join(body["text"].split())
    assert segment.doubts == ()
    assert transcript.duration_seconds == pytest.approx(11.0, abs=0.05)
    assert server.of(DIARIZE) == []


async def test_dudas_con_espacios_de_mas_y_una_letra_partida_en_dos_fichas(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Inventada con la forma de transcribe-01-bodega-telefono-logprobs.json:
    # el texto llega con espacios en las orillas (el motor los quita y las
    # fichas los conservan) y la «ó» viene en dos fichas de un byte cada una,
    # como OpenAI documenta el campo ``bytes``: la ficha sola no es texto.
    tokens = [
        {"token": " Ya", "logprob": -0.01, "bytes": list(b" Ya")},
        {"token": " lleg", "logprob": -0.02, "bytes": list(b" lleg")},
        {"token": REPLACEMENT, "logprob": -1.6, "bytes": [0xC3]},
        {"token": REPLACEMENT, "logprob": -0.01, "bytes": [0xB3]},
        {"token": " el", "logprob": -0.01, "bytes": list(b" el")},
        {"token": " pollo.", "logprob": -0.9, "bytes": list(b" pollo.")},
    ]
    server = FakeOpenAI(text=[ok({"text": " Ya llegó el pollo. ", "logprobs": tokens})])

    transcript = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    [segment] = transcript.segments
    assert segment.text == "Ya llegó el pollo."
    # «llegó» toma la ficha menos segura de las suyas, aunque esté partida.
    assert [(segment.text[d.start : d.end], round(d.probability, 2)) for d in segment.doubts] == [
        ("llegó", 0.2),
        ("pollo.", 0.41),
    ]
    assert "Palabras sin seguridad" not in caplog.text


async def test_ficha_de_espacio_y_primer_byte_de_una_letra_pasa_su_duda_a_la_palabra() -> None:
    # Inventada: una ficha trae el espacio y el primer byte de la «Ó»
    # (bytes [0x20, 0xC3]) y la siguiente, el segundo. El espacio sale solo
    # de la primera, pero su seguridad es también la del principio de la
    # palabra: antes se quedaba en el espacio y «Óscar» salía limpia.
    tokens = [
        {"token": "Ya", "logprob": -0.01, "bytes": list(b"Ya")},
        {"token": " " + REPLACEMENT, "logprob": -3.0, "bytes": [0x20, 0xC3]},
        {"token": REPLACEMENT, "logprob": -0.01, "bytes": [0x93]},
        {"token": "scar", "logprob": -0.01, "bytes": list(b"scar")},
        {"token": " llegó.", "logprob": -0.01, "bytes": list(" llegó.".encode())},
    ]
    server = FakeOpenAI(text=[ok({"text": "Ya Óscar llegó.", "logprobs": tokens})])

    transcript = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    [segment] = transcript.segments
    assert segment.text == "Ya Óscar llegó."
    assert [(segment.text[d.start : d.end], round(d.probability, 2)) for d in segment.doubts] == [
        ("Óscar", 0.05)
    ]


async def test_respuesta_grabada_con_bytes_deja_todas_las_palabras_con_seguridad(
    caplog: pytest.LogCaptureFixture,
) -> None:
    body = recorded("transcribe-01-bodega-telefono-logprobs.json")
    assert all("bytes" in item for item in body["logprobs"])
    server = FakeOpenAI(text=[ok(body)])

    transcript = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    assert transcript.text == body["text"]
    assert "Palabras sin seguridad" not in caplog.text


async def test_ficha_sin_bytes_usa_su_texto() -> None:
    tokens = [{"token": "Hola", "logprob": -0.01}, {"token": " güey", "logprob": -2.0}]
    server = FakeOpenAI(text=[ok({"text": "Hola güey", "logprobs": tokens})])

    transcript = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    [segment] = transcript.segments
    assert [segment.text[d.start : d.end] for d in segment.doubts] == ["güey"]


async def test_audio_largo_parte_el_texto_y_el_diarize_va_entero_hasta_su_tope(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Ventanas de texto de 6 s; el diarize va entero mientras no pase de 1380 s.
    monkeypatch.setattr(engine, "TEXT_WINDOW_SECONDS", 6.0)
    pieces: dict[str, dict[str, Any]] = {
        "audio-7-p1.mp3": {
            "text": "Ya llegó",
            "logprobs": [{"token": "Ya", "logprob": -0.01}, {"token": " llegó", "logprob": -2}],
        },
        "audio-7-p2.mp3": {"text": "el pollo.", "languages": [{"code": "es"}]},
        "audio-7-p3.mp3": {"text": "Órale."},
    }

    async def by_piece(sent: Sent) -> httpx2.Response:
        return ok(pieces[sent.filename])

    server = FakeOpenAI(
        text=[by_piece],
        diarize=[diarized(("A", 0.5, 7.0, "ya llegó el pollo"), ("B", 8.6, 10.0, "órale"))],
    )

    transcript = await transcriber(server).transcribe(AUDIO)

    assert sorted(sent.filename for sent in server.of(TEXT)) == list(pieces)
    assert [sent.filename for sent in server.of(DIARIZE)] == ["audio-7.wav"]
    assert [(s.speaker, s.text) for s in transcript.segments] == [
        ("A", "Ya llegó el pollo."),
        ("B", "Órale."),
    ]
    # Dos ventanas sin logprobs no borran las dudas de la que sí los trajo
    # (antes la llamada entera salía sin ninguna duda, 14/12/2026).
    [doubt] = transcript.segments[0].doubts
    assert transcript.segments[0].text[doubt.start : doubt.end] == "llegó"
    # El log dice cuántas palabras quedaron sin seguridad, sin decir cuáles.
    [unrated] = [r for r in caplog.records if r.getMessage() == "Palabras sin seguridad"]
    assert unrated.levelno == logging.WARNING
    counts = ("words", "unrated", "windows_without_logprobs")
    assert [unrated.__dict__[key] for key in counts] == [5, 3, 2]
    assert "llegó" not in str(unrated.__dict__)

    text_only = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    assert [s.text for s in text_only.segments] == ["Ya llegó", "el pollo.", "Órale."]
    assert text_only.segments[0].doubts[0].start == 3
    starts = [s.start for s in text_only.segments]
    assert starts[0] == 0.0
    assert 3.0 <= starts[1] <= 3.5
    assert 8.0 <= starts[2] <= 8.5


async def test_buscar_silencios_y_cortar_no_detienen_el_ciclo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Recorrer el PCM es lento en Python (B.4): va en un hilo, no en el ciclo.
    monkeypatch.setattr(engine, "TEXT_WINDOW_SECONDS", 6.0)
    loop_thread = threading.get_ident()
    threads: dict[str, set[int]] = {"silence_cuts": set(), "slice_pcm": set()}

    def spy(name: str, original: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any) -> Any:
            threads[name].add(threading.get_ident())
            return original(*args)

        return wrapper

    for name in threads:
        monkeypatch.setattr(engine, name, spy(name, getattr(engine, name)))
    server = FakeOpenAI(text=[ok({"text": "hola"})])

    await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    assert len(server.of(TEXT)) == 3
    assert all(seen and loop_thread not in seen for seen in threads.values())


# --- pistas -----------------------------------------------------------------------


async def test_pistas_hasta_el_tope_y_recortadas() -> None:
    server = FakeOpenAI(text=[ok({"text": "hola"})])
    hints = ["  el pollo ", "x" * 100, "   ", "tercera"]

    await transcriber(server, mode=TranscribeMode.TEXT, max_keywords=2).transcribe(AUDIO, hints)

    assert server.of(TEXT)[0].values("keywords[]") == ["el pollo", "x" * 80]


async def test_si_rechaza_keywords_reintenta_sin_ellas(caplog: pytest.LogCaptureFixture) -> None:
    rejected = {"error": {"type": "invalid_request_error", "param": "keywords[0]"}}
    server = FakeOpenAI(text=[httpx2.Response(400, json=rejected), ok({"text": "hola"})])

    transcript = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO, HINTS)

    first, second = server.of(TEXT)
    assert first.values("keywords[]") == list(HINTS)
    assert (second.values("keywords[]"), second.values("prompt")) == ([], [])
    assert transcript.text == "hola"
    assert "OpenAI rechazó las pistas" in caplog.text


async def test_otro_400_no_reintenta_sin_pistas() -> None:
    other = {"error": {"type": "invalid_request_error", "param": "file"}}
    server = FakeOpenAI(text=[httpx2.Response(400, json=other)])

    with pytest.raises(TranscriptionFailedError) as caught:
        await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO, HINTS)
    assert "no pudo transcribir" in caught.value.detail

    assert len(server.of(TEXT)) == 1


async def test_modelo_gpt4o_usa_language_y_no_keywords() -> None:
    server = FakeOpenAI(text=[ok({"text": "hola"})])

    await transcriber(server, mode=TranscribeMode.TEXT, text_model="gpt-4o-transcribe").transcribe(
        AUDIO, HINTS
    )

    [sent] = server.sent
    assert sent.values("language") == ["es"]
    assert sent.values("languages[]") == []
    assert sent.values("keywords[]") == []
    assert sent.values("include[]") == ["logprobs"]


# --- sin diarize, sin voz y errores ----------------------------------------------------


@pytest.mark.parametrize(
    "gone",
    [
        httpx2.Response(404, json={"error": {"code": "model_not_found"}}),
        # El diarize rechaza este audio (400): también sigue sin hablantes.
        httpx2.Response(400, json={"error": {"type": "invalid_request_error", "param": "file"}}),
    ],
    ids=["404", "400"],
)
async def test_diarize_que_ya_no_existe_cae_a_texto(
    gone: httpx2.Response, caplog: pytest.LogCaptureFixture
) -> None:
    server = FakeOpenAI(
        text=[ok({"text": "Ya llegó.", "languages": [{"code": "es"}]})], diarize=[gone]
    )

    transcript = await transcriber(server).transcribe(AUDIO)

    assert [(s.speaker, s.text) for s in transcript.segments] == [("A", "Ya llegó.")]
    assert transcript.engine == f"openai/{TEXT}"
    assert "El diarize no está disponible" in caplog.text


async def test_diarize_que_ya_no_existe_con_fail_falla() -> None:
    server = FakeOpenAI(
        text=[ok({"text": "Ya llegó."})],
        diarize=[httpx2.Response(404, json={"error": {"code": "model_not_found"}})],
    )

    with pytest.raises(TranscriberUnavailableError) as caught:
        await transcriber(server, diarize_fallback="fail").transcribe(AUDIO)
    assert "OPENAI_DIARIZE_MODEL" in caught.value.detail


@pytest.mark.parametrize(
    ("status", "name", "message"),
    [(401, "error-401.json", "rechazó la llave"), (429, "error-429-quota.json", "no tiene saldo")],
    ids=["llave", "sin-saldo"],
)
async def test_diarize_sin_llave_o_sin_saldo_no_cae_a_texto(
    status: int, name: str, message: str
) -> None:
    # Caer a texto ocultaría una llave rechazada o la falta de saldo.
    server = FakeOpenAI(
        text=[ok({"text": "Ya llegó."})], diarize=[httpx2.Response(status, json=recorded(name))]
    )

    with pytest.raises(TranscriberUnavailableError) as caught:
        await transcriber(server).transcribe(AUDIO)
    assert message in caught.value.detail


async def test_audio_que_no_cabe_se_manda_como_mp3_a_los_dos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Entre el MP3 del tono (~66 KB) y su WAV (~176 KB): hay que recodificar.
    monkeypatch.setattr(engine, "MAX_UPLOAD_BYTES", 100_000)
    assert len(WAV) > engine.MAX_UPLOAD_BYTES
    server = FakeOpenAI(
        text=[ok({"text": "Ya llegó."})], diarize=[diarized(("A", 0.5, 7.0, "ya llegó"))]
    )

    await transcriber(server).transcribe(AUDIO)

    sent = server.of(TEXT) + server.of(DIARIZE)
    assert len(sent) == 2
    assert {(s.filename, s.content_type) for s in sent} == {("audio-7.mp3", "audio/mpeg")}


async def test_silencio_es_transcripcion_vacia() -> None:
    server = FakeOpenAI(text=[ok({"text": ""})], diarize=[sse()])

    transcript = await transcriber(server).transcribe(AUDIO)
    text_only = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    assert transcript.segments == ()
    assert text_only.segments == ()
    assert transcript.duration_seconds == pytest.approx(11.0, abs=0.05)


async def test_diarize_vacio_con_texto_cubre_el_audio() -> None:
    server = FakeOpenAI(
        text=[ok({"text": "Ya llegó.", "languages": [{"code": "es"}]})],
        diarize=[sse()],
    )

    transcript = await transcriber(server).transcribe(AUDIO)

    [segment] = transcript.segments
    assert (segment.speaker, segment.text, segment.start) == ("A", "Ya llegó.", 0.0)
    # El renglón dura lo que el audio: cuenta como tiempo de habla y se puede saltar a él.
    assert segment.end == pytest.approx(11.0, abs=0.05)
    assert transcript.engine == f"openai/{TEXT}+{DIARIZE}"


async def test_audio_ilegible_o_enorme(monkeypatch: pytest.MonkeyPatch) -> None:
    server = FakeOpenAI(text=[ok({"text": "hola"})])

    with pytest.raises(TranscriptionFailedError, match="leer el audio"):
        await transcriber(server).transcribe(AudioInput(b"roto", "audio-7.wav", "audio/wav"))
    monkeypatch.setattr(engine, "MAX_UPLOAD_BYTES", 1000)
    with pytest.raises(TranscriptionFailedError, match="pesa demasiado"):
        await transcriber(server).transcribe(AUDIO)
    assert server.sent == []


async def test_audio_mas_largo_que_el_tope_no_sale_aunque_el_metadato_diga_menos() -> None:
    # Al subir se revisó la duración del metadato; aquí se mide al leerlo.
    # El tono dura 11 s: con tope de 9 s (más el 10 %) no se manda a OpenAI.
    server = FakeOpenAI(text=[ok({"text": "hola"})])

    with pytest.raises(TranscriptionFailedError, match="dura más de lo permitido"):
        await transcriber(server, mode=TranscribeMode.TEXT, max_audio_seconds=9.0).transcribe(AUDIO)
    assert server.sent == []

    # Con 10.5 s de tope cabe por el margen: el metadato y la lectura
    # difieren unas décimas.
    transcript = await transcriber(
        server, mode=TranscribeMode.TEXT, max_audio_seconds=10.5
    ).transcribe(AUDIO)
    assert transcript.text == "hola"


async def test_diarize_que_responde_raro() -> None:
    server = FakeOpenAI(
        text=[ok({"text": "hola", "logprobs": [{"token": "hola"}]})],
        diarize=[sse({"type": "transcript.text.segment", "speaker": "A"})],
    )

    with pytest.raises(TranscriberUnavailableError) as caught:
        await transcriber(server, mode=TranscribeMode.DIARIZE).transcribe(AUDIO)
    assert "no se entiende" in caught.value.detail
    # Unos logprobs mal formados no tumban el texto: solo no hay dudas.
    text_only = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)
    assert [(s.text, s.doubts) for s in text_only.segments] == [("hola", ())]
    bad_bytes = {"text": "hola", "logprobs": [{"token": "hola", "logprob": -2, "bytes": [999]}]}
    server = FakeOpenAI(text=[ok(bad_bytes)])
    text_only = await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)
    assert [(s.text, s.doubts) for s in text_only.segments] == [("hola", ())]


AUTH = httpx2.Response(401, json=recorded("error-401.json"))


@pytest.mark.parametrize(
    ("reply", "error", "message"),
    [
        (httpx2.ConnectError("sin red"), TranscriberUnavailableError, "No se pudo conectar"),
        (AUTH, TranscriberUnavailableError, "rechazó la llave"),
        (
            httpx2.Response(429, json=recorded("error-429-quota.json")),
            TranscriberUnavailableError,
            "no tiene saldo",
        ),
        (
            httpx2.Response(429, json=recorded("error-429-rate.json")),
            TranscriberUnavailableError,
            "saturado",
        ),
        (httpx2.Response(500), TranscriberUnavailableError, "tuvo una falla"),
        (httpx2.Response(404), TranscriberUnavailableError, "ya no tiene el modelo"),
        (httpx2.Response(200, text="<html>"), TranscriberUnavailableError, "no se entiende"),
        (httpx2.Response(413), TranscriptionFailedError, "pesa demasiado"),
        (httpx2.Response(400), TranscriptionFailedError, "no pudo transcribir"),
    ],
)
async def test_errores_se_traducen(
    reply: httpx2.Response | Exception,
    error: type[TranscriberUnavailableError | TranscriptionFailedError],
    message: str,
) -> None:
    async def answer(sent: Sent) -> httpx2.Response:
        del sent
        if isinstance(reply, Exception):
            raise reply
        # Una respuesta nueva por intento: el cliente reintenta las de reintento.
        return httpx2.Response(reply.status_code, content=reply.content, headers=reply.headers)

    server = FakeOpenAI(text=[answer])

    with pytest.raises(error) as caught:
        await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)

    # Lo técnico, para el log; el analista lee uno que no dice con qué.
    raised = caught.value
    assert isinstance(raised, TranscriberUnavailableError | TranscriptionFailedError)
    assert message in raised.detail
    shown = {413: AUDIO_TOO_HEAVY, 400: UNTRANSCRIBABLE_AUDIO}
    status = reply.status_code if isinstance(reply, httpx2.Response) else 0
    assert raised.message == shown.get(status, UNAVAILABLE_RETRYING)
    assert "OpenAI" not in raised.message
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


async def test_nunca_registra_texto_ni_nombre(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    rejected = {"error": {"type": "invalid_request_error", "param": "keywords"}}
    server = FakeOpenAI(
        text=[
            httpx2.Response(400, json=rejected),
            ok(recorded("transcribe-02-cuota-logprobs.json")),
        ],
        diarize=[streamed(recorded("diarize-02-cuota.json"))],
    )

    await transcriber(server).transcribe(AudioInput(WAV, "audio-7.wav", "audio/wav"), HINTS)

    assert "Híbrido armado" in caplog.text
    for record in caplog.records:
        extras = {k: v for k, v in record.__dict__.items() if k != "taskName"}
        logged = f"{record.getMessage()} {extras}".casefold()
        for secret in ("cuota", "señora", "pollo", "merca", "audio-7", "llave"):
            assert secret not in logged


async def test_timeout_crece_con_la_duracion() -> None:
    server = FakeOpenAI(text=[ok({"text": "hola"})])

    await transcriber(server, mode=TranscribeMode.TEXT).transcribe(AUDIO)
    await transcriber(server, mode=TranscribeMode.TEXT, timeout_seconds=900).transcribe(AUDIO)

    # 11 s de audio: 1.5 × 11 + 60 = 76.5 s, más que los 30 configurados.
    assert server.sent[0].timeout == pytest.approx(76.5, abs=0.2)
    assert server.sent[1].timeout == 900
