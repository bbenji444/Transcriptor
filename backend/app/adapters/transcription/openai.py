"""Motor OpenAI: transcripción en la nube, con los hablantes separados (F7, ADR-0007).

Usa ``POST /v1/audio/transcriptions`` (multipart) en tres modos
(``OPENAI_TRANSCRIBE_MODE``):

- ``hybrid`` (por omisión): en paralelo, gpt-transcribe escribe el texto
  (con las claves del diccionario como ``keywords[]``) y
  gpt-4o-transcribe-diarize separa a los hablantes con sus tiempos; el texto
  se reparte en las frases del diarize palabra por palabra
  (``domain/alignment.py``). En la llamada telefónica medida baja el WER de
  7.9 % a 2.3 %. Cuando el texto llega y solo falta el diarize, avisa con
  ``on_diarizing`` (etapa «Separando hablantes»).
- ``diarize``: solo el diarize, con las frases juntas en turnos.
- ``text``: solo gpt-transcribe, sin hablantes (un segmento por ventana).

Además:

- **Recodifica** a MP3 mono de 16 kHz (``adapters/media/recode.py``) lo que
  OpenAI no recibe tal cual o pesa más de 24 MiB.
- **Parte el texto** de un audio largo en ventanas de hasta 10 min cortadas en
  silencios; el diarize **nunca** se parte (las letras de los hablantes
  cambiarían a la mitad).
- **Pistas**: si OpenAI rechaza ``keywords[]``, reintenta una vez sin ellas.
- **Dudas**: pide ``include[]=logprobs`` y marca las palabras con menos de
  50 % de seguridad.
- **Voces dudosas**: un pedazo de hasta 1 s y 2 palabras de una letra que
  habla muy poco, entre dos frases de otra letra, toma esa letra
  (``domain/speakers.py``).
- Si el diarize ya no existe o rechaza el audio, con
  ``OPENAI_DIARIZE_FALLBACK=text`` sigue sin hablantes.

No hace: no guarda nada ni registra texto, nombres de archivo ni cuerpos de
respuesta (solo conteos, modelos y códigos).
"""

import asyncio
import logging
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from app.adapters.media.recode import (
    AudioTooLongError,
    DecodedAudio,
    EncodedAudio,
    decode,
    encode_mp3,
    prepare,
    silence_cuts,
    slice_pcm,
)
from app.adapters.openai.client import FormFile, OpenAIClient, OpenAIError, OpenAIFailure
from app.application.ports.transcriber import AudioInput, StageCallback
from app.domain.alignment import join_words, merge_hybrid, merge_turns, text_words
from app.domain.errors import DomainError
from app.domain.speakers import smooth_doubtful
from app.domain.transcription import (
    Segment,
    TranscriberUnavailableError,
    Transcript,
    TranscriptionFailedError,
    relabel_speakers,
)

logger = logging.getLogger(__name__)

TRANSCRIPTIONS_PATH = "/v1/audio/transcriptions"
# OpenAI documenta 25 MB y no lo hace cumplir (aceptó y cobró un WAV de
# 26 MiB): el tope lo pone el backend, con margen.
MAX_UPLOAD_BYTES = 24 * 1024 * 1024  # VERIFICAR: OpenAI documenta 25 MB y no lo hace cumplir
TEXT_WINDOW_SECONDS = 600.0  # VERIFICAR: hasta dónde gpt-transcribe no corta (G.1.4)
# El diarize tardó de 0.55 a 0.9 veces la duración del audio (medido): cada
# petición espera 1.5 veces la duración más un minuto, con tope de una hora.
_LATENCY_FACTOR = 1.5
_LATENCY_MARGIN_SECONDS = 60.0
_MAX_REQUEST_SECONDS = 3600.0
_MAX_KEYWORD_CHARS = 80  # MAX_TERM_CHARS del diccionario
TEXT_PROMPT = "Llamada telefónica o nota de voz en español de México, con jerga y apodos."
# Qué acepta cada modelo de texto (medido 14/12/2026): gpt-transcribe usa
# languages[] y keywords[]; los gpt-4o-* usan language y no aceptan keywords.
_KEYWORD_MODELS_PREFIX = "gpt-transcribe"
# Lo que dice que el diarize ya no sirve para este audio o esta cuenta.
_DIARIZE_GONE = frozenset({OpenAIFailure.NOT_FOUND, OpenAIFailure.BAD_REQUEST})
_ONLY_SPEAKER = "A"
# La duración real puede pasar unas décimas la del metadato que se revisó al
# subir; con 10 % de margen no se rechaza un audio que sí cabía, y uno que
# miente sobre su duración no llega a OpenAI (que cobra lo que dure).
_DURATION_MARGIN = 1.1

_MESSAGES: dict[OpenAIFailure, tuple[type[DomainError], str]] = {
    OpenAIFailure.NETWORK: (
        TranscriberUnavailableError,
        "No se pudo conectar con OpenAI. Se reintenta solo.",
    ),
    OpenAIFailure.AUTH: (TranscriberUnavailableError, "OpenAI rechazó la llave (OPENAI_API_KEY)."),
    OpenAIFailure.NO_CREDIT: (
        TranscriberUnavailableError,
        "La cuenta de OpenAI no tiene saldo. Avísale al administrador.",
    ),
    OpenAIFailure.RATE_LIMIT: (
        TranscriberUnavailableError,
        "OpenAI está saturado. Se reintenta solo.",
    ),
    OpenAIFailure.SERVER: (
        TranscriberUnavailableError,
        "OpenAI tuvo una falla. Se reintenta solo.",
    ),
    OpenAIFailure.NOT_FOUND: (
        TranscriberUnavailableError,
        "OpenAI ya no tiene el modelo configurado "
        "(OPENAI_TRANSCRIBE_MODEL u OPENAI_DIARIZE_MODEL).",
    ),
    OpenAIFailure.BAD_RESPONSE: (
        TranscriberUnavailableError,
        "OpenAI respondió algo que no se entiende.",
    ),
    OpenAIFailure.TOO_LARGE: (
        TranscriptionFailedError,
        "El audio pesa demasiado para OpenAI aun comprimido.",
    ),
    OpenAIFailure.BAD_REQUEST: (
        TranscriptionFailedError,
        "OpenAI no pudo transcribir este audio (¿está dañado o no tiene voz?).",
    ),
}
_UNREADABLE = "No se pudo leer el audio (¿está dañado?)."
_TOO_LONG = "El audio dura más de lo permitido (AUDIO_MAX_MINUTES), aunque su archivo decía menos."


class TranscribeMode(StrEnum):
    """Cómo transcribe (``OPENAI_TRANSCRIBE_MODE``)."""

    HYBRID = "hybrid"
    DIARIZE = "diarize"
    TEXT = "text"


@dataclass(frozen=True, slots=True)
class OpenAITranscribeOptions:
    """Configuración del motor.

    Attributes:
        mode: Híbrido, solo diarize o solo texto.
        text_model: El modelo del texto (``OPENAI_TRANSCRIBE_MODEL``).
        diarize_model: El que separa hablantes (``OPENAI_DIARIZE_MODEL``).
        language: Idioma del audio (ISO 639-1, «es»).
        timeout_seconds: Lo mínimo que se espera cada petición.
        max_keywords: Cuántas pistas se mandan como mucho (0 = ninguna).
        diarize_fallback: Qué hacer si el diarize ya no sirve: seguir sin
            hablantes (``text``) o fallar (``fail``).
        max_audio_seconds: Lo más que puede durar el audio
            (``AUDIO_MAX_MINUTES``); se mide al leerlo, no con el metadato.
    """

    mode: TranscribeMode
    text_model: str
    diarize_model: str
    language: str
    timeout_seconds: float
    max_keywords: int
    diarize_fallback: Literal["text", "fail"]
    max_audio_seconds: float


@dataclass(frozen=True, slots=True)
class _Window:
    """El texto de una ventana del audio (o del audio completo)."""

    start: float
    end: float
    text: str
    tokens: tuple[tuple[str, float], ...] | None


@dataclass(frozen=True, slots=True)
class _TextResult:
    windows: tuple[_Window, ...]
    language: str

    @property
    def text(self) -> str:
        return " ".join(window.text for window in self.windows)

    @property
    def tokens(self) -> tuple[tuple[str, float], ...]:
        """Las fichas de todas las ventanas, o ninguna si alguna no las trajo."""
        if any(window.tokens is None for window in self.windows):
            return ()
        joined: list[tuple[str, float]] = []
        for index, window in enumerate(self.windows):
            if index:
                joined.append((" ", 0.0))
            joined.extend(window.tokens or ())
        return tuple(joined)


@dataclass(frozen=True, slots=True)
class _Diarized:
    phrases: tuple[Segment, ...]
    duration: float | None


def mode_name(mode: TranscribeMode, text_model: str, diarize_model: str) -> str:
    """El nombre del motor según el modo («openai/gpt-transcribe+gpt-4o-transcribe-diarize»).

    Args:
        mode: El modo.
        text_model: El modelo del texto.
        diarize_model: El que separa hablantes.

    Returns:
        ``openai/<modelos>``, como se guarda en ``audios.engine``.
    """
    if mode is TranscribeMode.HYBRID:
        return f"openai/{text_model}+{diarize_model}"
    if mode is TranscribeMode.DIARIZE:
        return f"openai/{diarize_model}"
    return f"openai/{text_model}"


def _translate(error: OpenAIError) -> DomainError:
    kind, message = _MESSAGES[error.failure]
    return kind(message)


def _tokens(data: dict[str, Any]) -> tuple[tuple[str, float], ...] | None:
    items = data.get("logprobs")
    if not isinstance(items, list):
        return None
    try:
        return tuple((str(item["token"]), float(item["logprob"])) for item in items)
    except (KeyError, TypeError, ValueError):
        return None


def _language(data: dict[str, Any]) -> str | None:
    languages = data.get("languages")
    if isinstance(languages, list) and languages and isinstance(languages[0], dict):
        code = languages[0].get("code")
        return str(code) if code else None
    return None


async def _all[T](coroutines: Sequence[Coroutine[Any, Any, T]]) -> list[T]:
    """Corre las peticiones en paralelo; si una falla, cancela las demás."""
    tasks = [asyncio.create_task(coroutine) for coroutine in coroutines]
    try:
        return list(await asyncio.gather(*tasks))
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class OpenAITranscriber:
    """``Transcriber`` con OpenAI.

    Args:
        api: El cliente de OpenAI (llave, reintentos y tope de simultáneas).
        options: Modo, modelos, idioma, espera, pistas y qué hacer sin diarize.
    """

    def __init__(self, api: OpenAIClient, options: OpenAITranscribeOptions) -> None:
        self._api = api
        self._options = options

    @property
    def name(self) -> str:
        """``openai/<modelo>`` (los dos modelos, unidos con «+», en el híbrido)."""
        options = self._options
        return mode_name(options.mode, options.text_model, options.diarize_model)

    async def transcribe(
        self,
        audio: AudioInput,
        hints: Sequence[str] = (),
        *,
        on_diarizing: StageCallback | None = None,
    ) -> Transcript:
        """Manda el audio a OpenAI y arma los segmentos por hablante.

        Args:
            audio: El archivo, con su nombre neutro.
            hints: Claves del diccionario, como ``keywords[]`` (solo el modelo
                del texto las acepta).
            on_diarizing: Se llama cuando el texto ya llegó y solo falta el
                diarize (modo híbrido).

        Returns:
            La transcripción; vacía si el audio no tiene voz.

        Raises:
            TranscriptionFailedError: Si el audio no se pudo leer, dura o pesa
                de más, u OpenAI no pudo con él.
            TranscriberUnavailableError: Si OpenAI no respondió, rechazó la
                llave, no tiene saldo o ya no tiene el modelo.
        """
        try:
            decoded = await asyncio.to_thread(
                decode,
                audio.content,
                max_seconds=self._options.max_audio_seconds * _DURATION_MARGIN,
            )
        except AudioTooLongError:
            raise TranscriptionFailedError(_TOO_LONG) from None
        except ValueError:
            raise TranscriptionFailedError(_UNREADABLE) from None
        try:
            encoded = await asyncio.to_thread(
                prepare, audio.content, audio.mime_type, decoded, max_bytes=MAX_UPLOAD_BYTES
            )
        except ValueError:
            raise TranscriptionFailedError(_MESSAGES[OpenAIFailure.TOO_LARGE][1]) from None
        filename = Path(audio.filename).with_suffix("." + encoded.extension).name
        timeout = min(
            _MAX_REQUEST_SECONDS,
            max(
                self._options.timeout_seconds,
                decoded.duration_seconds * _LATENCY_FACTOR + _LATENCY_MARGIN_SECONDS,
            ),
        )
        file = FormFile(filename, encoded.content, encoded.mime_type)
        try:
            if self._options.mode is TranscribeMode.TEXT:
                text = await self._text(file, decoded, hints, timeout)
                return self._text_only(text, decoded, self.name)
            if self._options.mode is TranscribeMode.DIARIZE:
                diarized = await self._diarize(file, timeout)
                return self._diarize_only(diarized, decoded, self.name)
            return await self._hybrid(file, decoded, hints, timeout, on_diarizing)
        except OpenAIError as error:
            raise _translate(error) from None

    async def _hybrid(
        self,
        file: FormFile,
        decoded: DecodedAudio,
        hints: Sequence[str],
        timeout: float,
        on_diarizing: StageCallback | None,
    ) -> Transcript:
        text_task = asyncio.create_task(self._text(file, decoded, hints, timeout))
        diar_task = asyncio.create_task(self._diarize(file, timeout))
        tasks: set[asyncio.Task[Any]] = {text_task, diar_task}
        try:
            pending = set(tasks)
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    error = task.exception()
                    if error is not None and not (
                        isinstance(error, OpenAIError) and not error.retryable
                    ):
                        raise error
                if text_task in done and text_task.exception() is None and pending:
                    await _announce(on_diarizing)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        text_error = text_task.exception()
        diar_error = diar_task.exception()
        if isinstance(diar_error, OpenAIError):
            fallback = self._options.diarize_fallback == "text"
            if text_error is None and fallback and diar_error.failure in _DIARIZE_GONE:
                logger.warning(
                    "El diarize no está disponible; queda sin hablantes",
                    extra={"failure": str(diar_error.failure), "code": diar_error.code},
                )
                text_name = mode_name(TranscribeMode.TEXT, self._options.text_model, "")
                return self._text_only(text_task.result(), decoded, text_name)
            raise diar_error
        if isinstance(text_error, OpenAIError):
            logger.warning(
                "El texto no está disponible; queda solo el diarize",
                extra={"failure": str(text_error.failure), "code": text_error.code},
            )
            diar_name = mode_name(TranscribeMode.DIARIZE, "", self._options.diarize_model)
            return self._diarize_only(diar_task.result(), decoded, diar_name)
        text: _TextResult = text_task.result()
        diarized: _Diarized = diar_task.result()
        if not diarized.phrases:
            # El diarize no separó nada (una nota de voz corta): el texto con
            # los tiempos de sus ventanas, como en el modo «text», y no un
            # renglón de 0 a 0 s sin tiempo de habla ni lugar en la tira.
            return self._text_only(text, decoded, self.name)
        result = merge_hybrid(diarized.phrases, text_words(text.text, text.tokens))
        segments = merge_turns(result.segments)
        logger.info(
            "Híbrido armado",
            extra={
                "matched_ratio": round(result.matched_ratio, 3),
                "orphan_words": result.orphan_words,
                "segments": len(segments),
            },
        )
        return Transcript(
            segments=segments,
            language=text.language,
            duration_seconds=diarized.duration or decoded.duration_seconds,
            engine=self.name,
        )

    def _text_only(self, text: _TextResult, decoded: DecodedAudio, engine: str) -> Transcript:
        segments: list[Segment] = []
        for window in text.windows:
            joined, doubts = join_words(text_words(window.text, window.tokens or ()))
            if joined:
                segments.append(Segment(_ONLY_SPEAKER, window.start, window.end, joined, doubts))
        return Transcript(tuple(segments), text.language, decoded.duration_seconds, engine)

    def _diarize_only(self, diarized: _Diarized, decoded: DecodedAudio, engine: str) -> Transcript:
        return Transcript(
            segments=merge_turns(diarized.phrases),
            language=self._options.language,
            duration_seconds=diarized.duration or decoded.duration_seconds,
            engine=engine,
        )

    async def _text(
        self, file: FormFile, decoded: DecodedAudio, hints: Sequence[str], timeout: float
    ) -> _TextResult:
        # Un audio corto va en el mismo archivo que el diarize; uno largo se
        # recodifica por ventana. Buscar silencios recorre las muestras en
        # Python: va en un hilo para no detener el ciclo (ni al diarize).
        windows = await asyncio.to_thread(silence_cuts, decoded.pcm, TEXT_WINDOW_SECONDS)
        if len(windows) == 1:
            files = [file]
        else:
            stem = Path(file.filename).stem
            files = []
            for number, (start, end) in enumerate(windows, start=1):
                piece = await asyncio.to_thread(_encode_window, decoded.pcm, start, end)
                files.append(
                    FormFile(f"{stem}-p{number}.{piece.extension}", piece.content, piece.mime_type)
                )
        replies = await _all([self._text_one(piece, hints, timeout) for piece in files])
        language = next((lang for _, _, lang in replies if lang), self._options.language)
        return _TextResult(
            tuple(
                _Window(start, end, text, tokens)
                for (start, end), (text, tokens, _) in zip(windows, replies, strict=True)
            ),
            language,
        )

    def _text_fields(self, keywords: Sequence[str], *, prompt: bool) -> list[tuple[str, str]]:
        options = self._options
        fields = [("model", options.text_model), ("response_format", "json")]
        if options.text_model.startswith(_KEYWORD_MODELS_PREFIX):
            fields.append(("languages[]", options.language))
        else:
            fields.append(("language", options.language))
        if prompt:
            fields.append(("prompt", TEXT_PROMPT))
        fields.append(("include[]", "logprobs"))
        fields.extend(("keywords[]", keyword) for keyword in keywords)
        return fields

    async def _text_one(
        self, file: FormFile, hints: Sequence[str], timeout: float
    ) -> tuple[str, tuple[tuple[str, float], ...] | None, str | None]:
        keywords: list[str] = []
        if self._options.text_model.startswith(_KEYWORD_MODELS_PREFIX):
            cleaned = (hint.strip()[:_MAX_KEYWORD_CHARS] for hint in hints)
            keywords = [hint for hint in cleaned if hint][: self._options.max_keywords]
        try:
            data = await self._api.post_form(
                TRANSCRIPTIONS_PATH, self._text_fields(keywords, prompt=True), file, timeout=timeout
            )
        except OpenAIError as error:
            if not (
                keywords
                and error.failure is OpenAIFailure.BAD_REQUEST
                and error.param.startswith("keywords")
            ):
                raise
            logger.warning("OpenAI rechazó las pistas", extra={"count": len(keywords)})
            data = await self._api.post_form(
                TRANSCRIPTIONS_PATH, self._text_fields((), prompt=False), file, timeout=timeout
            )
        text = data.get("text")
        return (text.strip() if isinstance(text, str) else ""), _tokens(data), _language(data)

    async def _diarize(self, file: FormFile, timeout: float) -> _Diarized:
        fields = [
            ("model", self._options.diarize_model),
            ("response_format", "diarized_json"),
            # Arriba de 30 s es obligatorio (medido). Sin prompt: este modelo lo rechaza.
            ("chunking_strategy", "auto"),
            ("language", self._options.language),
        ]
        data = await self._api.post_form(TRANSCRIPTIONS_PATH, fields, file, timeout=timeout)
        try:
            raw = [
                (str(s["speaker"]), float(s["start"]), float(s["end"]), str(s["text"]).strip())
                for s in data.get("segments") or []
            ]
            duration = float(data["duration"]) if data.get("duration") else None
        except (KeyError, TypeError, ValueError):
            raise OpenAIError(OpenAIFailure.BAD_RESPONSE) from None
        spoken = [item for item in raw if item[3]]
        labels = relabel_speakers([speaker for speaker, _, _, _ in spoken])
        phrases = tuple(
            Segment(label, start, end, text)
            for label, (_, start, end, text) in zip(labels, spoken, strict=True)
        )
        # Antes de unir turnos: un pedazo corto de una voz dudosa entre dos de
        # otra toma su letra (ADR-0007, cambios del 14/12/2026).
        return _Diarized(smooth_doubtful(phrases), duration)


def _encode_window(pcm: bytes, start: float, end: float) -> EncodedAudio:
    """El MP3 de una ventana (corta y codifica en el mismo hilo)."""
    return encode_mp3(slice_pcm(pcm, start, end))


async def _announce(on_diarizing: StageCallback | None) -> None:
    """Avisa la etapa «Separando hablantes»; un error al avisar no detiene nada."""
    if on_diarizing is None:
        return
    try:
        await on_diarizing()
    except Exception:
        # El aviso es opcional: la transcripción sigue aunque no se anote la etapa.
        logger.warning("No se pudo avisar que faltan los hablantes")
