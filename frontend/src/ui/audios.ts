/**
 * Reglas de presentación de los audios que comparten varias pantallas
 * (F3): el nombre y el color de cada estado, la revisión del archivo antes
 * de subirlo, el color de cada hablante, el renglón que suena, la onda del
 * reproductor, el texto para copiar, y las duraciones, tamaños y fechas
 * cortas. F7: cuánto habla cada uno, sus turnos sobre la onda y la ayuda
 * de la cola (sin decir con qué se transcribe).
 *
 * Lo usan «Transcribir», «Audios» y «Casos». No hace: no pide nada al
 * servidor ni toca el DOM (medir la duración de un archivo está en
 * `ui/audioDuration.ts`).
 */
import type { ChipTone } from '../components/ui/HudChip';
import {
  ACTIVE_STATUSES,
  type AudioLimits,
  type AudioStatus,
  type Segment,
} from '../services/audios';
import { formatMexicoCity } from './dates';
import { formatElapsed } from './elapsed';
import { AGO_TEXTS, AUDIO_TEXTS, TRANSCRIBE_TEXTS } from './texts';

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
const MINUTES_PER_HOUR = 60;
const HOURS_PER_DAY = 24;
const BYTES_PER_KB = 1024;
const BYTES_PER_MB = BYTES_PER_KB * BYTES_PER_KB;

/**
 * Cuánto se sigue marcando un renglón después de que termina, si el
 * siguiente todavía no empieza (una pausa corta entre frases no apaga la
 * marca; un silencio largo, sí). Medido con los audios sintéticos: las
 * pausas entre frases son de 0.6 a 1 s.
 */
export const SEGMENT_TAIL_SECONDS = 1.5;

/**
 * Colores de los hablantes, mate como las cuentas de color (colores3d.css):
 * los dos primeros son los de la maqueta aprobada (azul acero y ocre).
 */
export const SPEAKER_COLORS: readonly string[] = [
  '#4a90b8',
  '#b8864a',
  '#6f9e6a',
  '#8f7bb8',
  '#b86a6a',
  '#7d9aa3',
];

/** El color de cada estado. */
export const STATUS_TONE: Readonly<Record<AudioStatus, ChipTone>> = {
  queued: 'slate',
  transcribing: 'cyan',
  diarizing: 'cyan',
  analyzing: 'cyan',
  done: 'green',
  failed: 'rose',
};

/** Si el audio sigue en la cola (en cola, transcribiendo, separando hablantes o analizando). */
export function isActive(status: AudioStatus): boolean {
  return ACTIVE_STATUSES.includes(status);
}

/** El nombre del estado en pantalla. */
export function statusLabel(status: AudioStatus): string {
  return AUDIO_TEXTS.status[status];
}

/**
 * La extensión de un nombre de archivo, en minúsculas y sin punto.
 *
 * @example extensionOf('Llamada 3.OPUS') // 'opus'
 * @example extensionOf('sin_extension') // ''
 */
export function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot <= 0 || dot === name.length - 1 ? '' : name.slice(dot + 1).toLowerCase();
}

/**
 * El nombre partido en lo que se puede cambiar y su extensión (al
 * renombrar, la extensión se queda: el servidor la necesita).
 *
 * @example splitName('llamada 3.opus') // { stem: 'llamada 3', extension: 'opus' }
 */
export function splitName(name: string): { stem: string; extension: string } {
  const extension = extensionOf(name);
  return extension === ''
    ? { stem: name, extension }
    : { stem: name.slice(0, name.length - extension.length - 1), extension };
}

/**
 * Revisa un archivo contra lo que acepta el servidor, antes de subirlo.
 *
 * @param file Su nombre y su tamaño.
 * @param limits Lo que da `audios/limits`.
 * @returns El motivo por el que no se puede subir, o `null` si se puede.
 */
export function checkAudioFile(
  file: { name: string; size: number },
  limits: AudioLimits,
): string | null {
  const extension = extensionOf(file.name);
  if (extension === '') return TRANSCRIBE_TEXTS.noExtension;
  if (!limits.extensions.includes(extension)) {
    return TRANSCRIBE_TEXTS.unsupported(extension, limits.extensions);
  }
  if (file.size === 0) return TRANSCRIBE_TEXTS.emptyFile;
  if (file.size > limits.maxMb * BYTES_PER_MB) return TRANSCRIBE_TEXTS.tooLarge(limits.maxMb);
  return null;
}

/**
 * Revisa la duración que se midió en el navegador.
 *
 * @returns El motivo por el que no se puede subir, o `null` si se puede.
 */
export function checkDuration(seconds: number, limits: AudioLimits): string | null {
  return seconds > limits.maxMinutes * SECONDS_PER_MINUTE
    ? TRANSCRIBE_TEXTS.tooLong(limits.maxMinutes)
    : null;
}

/**
 * Segundos como cronómetro: «0:07», «3:42», «1:02:03».
 */
export function formatSeconds(seconds: number): string {
  return formatElapsed(seconds * MS_PER_SECOND);
}

/** «850 KB» o «3.4 MB». */
export function formatSize(bytes: number): string {
  if (bytes < BYTES_PER_MB) {
    return `${Math.max(1, Math.round(bytes / BYTES_PER_KB)).toLocaleString('es-MX')} KB`;
  }
  return `${(bytes / BYTES_PER_MB).toLocaleString('es-MX', { maximumFractionDigits: 1 })} MB`;
}

/**
 * Solo la fecha, en la Ciudad de México: «09/03/2027». `formatMexicoCity`
 * da «dd/mm/aaaa, hh:mm»; la fecha es lo de antes de la coma.
 */
export function formatDate(iso: string): string {
  return formatMexicoCity(iso).split(',')[0] ?? '';
}

/**
 * Hace cuánto pasó algo: «hace un momento», «hace 5 min», «hace 3 h» o, de
 * un día para atrás, la fecha y hora.
 *
 * @param iso Cuándo pasó.
 * @param now Ahora, en milisegundos (`Date.now()`).
 */
export function ago(iso: string, now: number): string {
  const minutes = Math.floor((now - Date.parse(iso)) / (MS_PER_SECOND * SECONDS_PER_MINUTE));
  if (minutes < 1) return AGO_TEXTS.now;
  if (minutes < MINUTES_PER_HOUR) return AGO_TEXTS.minutes(minutes);
  const hours = Math.floor(minutes / MINUTES_PER_HOUR);
  return hours < HOURS_PER_DAY ? AGO_TEXTS.hours(hours) : formatMexicoCity(iso);
}

/** El nombre del idioma («Español»), o el código si no se conoce. */
export function languageName(code: string): string {
  return AUDIO_TEXTS.languages[code] ?? code.toUpperCase();
}

/**
 * El color de un hablante: «A» el primero, «B» el segundo… Uno que no sea
 * una letra toma un color fijo por su texto.
 */
export function speakerColor(speaker: string): string {
  const letter = speaker.trim().toUpperCase();
  const code = letter.length === 1 ? letter.charCodeAt(0) - 'A'.charCodeAt(0) : -1;
  let index = code;
  if (code < 0 || code >= SPEAKER_COLORS.length) {
    // Un color fijo por su texto: la suma de sus códigos.
    index = 0;
    for (let position = 0; position < letter.length; position += 1) {
      index += letter.charCodeAt(position);
    }
  }
  return SPEAKER_COLORS[index % SPEAKER_COLORS.length] ?? '#4a90b8';
}

/**
 * El renglón que suena en ese segundo: el último que ya empezó, mientras no
 * haya pasado un silencio largo desde que terminó (`SEGMENT_TAIL_SECONDS`).
 *
 * @param segments En orden de inicio (como los da la API).
 * @param seconds Dónde va el reproductor.
 * @returns Su posición, o -1 si en ese momento no habla nadie.
 */
export function segmentAt(segments: readonly Segment[], seconds: number): number {
  // Búsqueda binaria: un audio de 30 minutos trae cientos de renglones y se
  // pregunta varias veces por segundo mientras suena.
  let low = 0;
  let high = segments.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    const segment = segments[middle];
    if (segment && segment.start <= seconds) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  const segment = segments[found];
  if (!segment) return -1;
  return seconds <= segment.end + SEGMENT_TAIL_SECONDS ? found : -1;
}

/**
 * El renglón por el que va la lectura en ese segundo (F8, ADR-0010): el
 * último que ya empezó, aunque ya haya terminado. A diferencia de
 * `segmentAt`, en un silencio largo no se apaga: la lectura se queda en lo
 * último que se dijo hasta que empieza lo siguiente.
 *
 * @param segments En orden de inicio (como los da la API).
 * @param seconds Dónde va el reproductor.
 * @returns Su posición, o -1 si todavía no empieza el primero.
 */
export function segmentStarted(segments: readonly Segment[], seconds: number): number {
  const sounding = segmentAt(segments, seconds);
  if (sounding >= 0) return sounding;
  let found = -1;
  for (let index = 0; index < segments.length; index += 1) {
    const segment = segments[index];
    if (!segment || segment.start > seconds) break;
    found = index;
  }
  return found;
}

/**
 * Los pasos de la cola: subir, transcribir, separar hablantes, analizar y
 * listo (F7; `TRANSCRIBE_TEXTS.stepNames`).
 */
export const QUEUE_STEP_COUNT = 5;

/**
 * Cuántos pasos de la cola ya se cumplieron: sirve para las rayitas de
 * avance de «En proceso». «Listo» solo se cumple al terminar.
 *
 * @returns `done` = pasos terminados; `current` = el que va (o -1 si no va
 *   ninguno: en cola esperando turno, listo o falló).
 */
export function queueSteps(status: AudioStatus): { done: number; current: number } {
  switch (status) {
    case 'queued':
      return { done: 1, current: -1 };
    case 'transcribing':
      return { done: 1, current: 1 };
    case 'diarizing':
      return { done: 2, current: 2 };
    case 'analyzing':
      return { done: 3, current: 3 };
    case 'done':
      return { done: QUEUE_STEP_COUNT, current: -1 };
    case 'failed':
      return { done: 1, current: -1 };
  }
}

/** De dónde a dónde llega el porcentaje en cada etapa (repartido a ojo según
 *  lo que tarda cada una con una llamada corta: transcribir es lo más largo). */
const STAGE_PERCENT: Record<
  'queued' | 'transcribing' | 'diarizing' | 'analyzing',
  [number, number]
> = {
  queued: [2, 8],
  transcribing: [8, 55],
  diarizing: [55, 78],
  analyzing: [78, 96],
};
/** Con audios muy cortos el avance no debe llenarse de golpe. */
const MIN_PACE_SECONDS = 15;
const FULL_PERCENT = 100;

/**
 * Un porcentaje **estimado** para lo que está en la cola: el servidor solo
 * avisa en qué etapa va, así que dentro de la etapa el número se acerca a su
 * tope conforme pasa el tiempo, sin alcanzarlo. Nunca retrocede: cada etapa
 * empieza donde acaba la anterior.
 *
 * @param status La etapa que se muestra.
 * @param elapsedSeconds Segundos desde que se subió.
 * @param durationSeconds Lo que dura el audio (marca el ritmo).
 * @returns Un entero de 0 a 100; 100 solo si está listo y 0 si falló.
 */
export function queuePercent(
  status: AudioStatus,
  elapsedSeconds: number,
  durationSeconds: number,
): number {
  if (status === 'done') return FULL_PERCENT;
  if (status === 'failed') return 0;
  const pace = Math.max(durationSeconds, MIN_PACE_SECONDS);
  return stagePercentAt(status, 1 - Math.exp(-Math.max(elapsedSeconds, 0) / pace));
}

/**
 * El porcentaje a cierta altura de una etapa: va de donde empieza la etapa
 * a un punto antes de donde acaba (el tope es de la etapa siguiente).
 *
 * @param status La etapa de la cola.
 * @param fraction Qué parte de la etapa ya pasó, de 0 a 1.
 * @returns Un entero dentro del tramo de la etapa.
 */
export function stagePercentAt(status: keyof typeof STAGE_PERCENT, fraction: number): number {
  const [from, to] = STAGE_PERCENT[status];
  const within = Math.min(Math.max(fraction, 0), 1);
  return Math.min(to - 1, Math.floor(from + (to - from) * within));
}

/**
 * La etapa que se muestra: la del servidor, salvo que un aviso en vivo ya
 * dijo que avanzó dentro de la cola (de «en cola» a «transcribiendo», por
 * ejemplo) y la lista todavía no se vuelve a pedir. Un aviso de «listo» o
 * «falló» no se adelanta: el resto de los datos (el motivo, el costo) llega
 * con la lista.
 */
export function shownStatus(server: AudioStatus, live: string | undefined): AudioStatus {
  if (!isActive(server) || live === undefined) return server;
  const order = ACTIVE_STATUSES as readonly string[];
  return order.indexOf(live) > order.indexOf(server) ? (live as AudioStatus) : server;
}

/** Alto de una rayita de la onda donde nadie habla (fracción del alto). */
const WAVE_QUIET = 0.12;
/** Alto mínimo de una rayita donde alguien habla. */
const WAVE_SPEECH_MIN = 0.35;
// Constantes del ruido de siempre (el «hash» de seno clásico de los shaders):
// dan alturas que parecen al azar pero salen iguales en cada dibujo.
const NOISE_SCALE = 12.9898;
const NOISE_SPREAD = 43758.5453;

/** Un número entre 0 y 1 que siempre sale igual para el mismo `n`. */
function noise(n: number): number {
  const value = Math.sin(n * NOISE_SCALE) * NOISE_SPREAD;
  return value - Math.floor(value);
}

/**
 * Las alturas de la onda del reproductor, de 0 a 1.
 *
 * No es el volumen del audio (eso exigiría bajar y decodificar el archivo
 * entero solo para dibujar): marca dónde hay habla según los renglones del
 * texto, y ahí las rayitas suben con una altura que cambia de una a otra.
 * Mientras no hay texto (en cola, o falló), toda la onda queda baja.
 *
 * @param segments En orden de inicio.
 * @param duration Lo que dura el audio, en segundos.
 * @param bars Cuántas rayitas.
 * @param seed Para que cada audio tenga su propio dibujo (su id).
 */
export function waveHeights(
  segments: readonly Segment[],
  duration: number,
  bars: number,
  seed: number,
): number[] {
  const step = duration > 0 ? duration / bars : 0;
  let next = 0;
  return Array.from({ length: bars }, (_, index) => {
    const from = index * step;
    const to = from + step;
    // Los renglones van en orden: se salta lo que ya terminó antes de esta rayita.
    while (next < segments.length && (segments[next]?.end ?? 0) <= from) next += 1;
    const segment = segments[next];
    const speech = segment !== undefined && segment.start <= to;
    return speech ? WAVE_SPEECH_MIN + (1 - WAVE_SPEECH_MIN) * noise(seed + index) : WAVE_QUIET;
  });
}

/** Lo que pesa en porcentaje una fracción (para `--x` y `--w`). */
const PERCENT = 100;

/** Qué parte del tiempo con habla dice un hablante. */
export interface SpeakerShare {
  speaker: string;
  /** De 0 a 1. */
  share: number;
}

/** Un turno de un hablante sobre la onda, en porcentaje de lo que dura el audio. */
export interface SpeakerStrip {
  speaker: string;
  /** Dónde empieza (`--x`), de 0 a 100. */
  x: number;
  /** Lo ancho (`--w`), de 0 a 100. */
  w: number;
}

/**
 * Qué parte del tiempo habla cada uno (F7), de 0 a 1, en el orden en que
 * aparecen. Se cuenta sobre el tiempo con habla (la suma de los renglones),
 * no sobre lo que dura el audio: los silencios no cuentan para nadie.
 *
 * @param segments Los renglones, en orden de inicio.
 * @returns Un elemento por hablante; si nadie habla, todos con 0.
 */
export function speakerShares(segments: readonly Segment[]): SpeakerShare[] {
  const seconds = new Map<string, number>();
  let total = 0;
  for (const segment of segments) {
    // Un renglón con el fin antes del inicio (dato raro) no resta.
    const length = Math.max(0, segment.end - segment.start);
    seconds.set(segment.speaker, (seconds.get(segment.speaker) ?? 0) + length);
    total += length;
  }
  return [...seconds].map(([speaker, spoken]) => ({
    speaker,
    share: total > 0 ? spoken / total : 0,
  }));
}

/**
 * Los tramos de cada hablante sobre la onda (F7), en porcentaje de lo que
 * dura el audio (`--x` es dónde empieza y `--w` lo ancho). Los renglones
 * seguidos del mismo hablante se juntan en un tramo, así la tira muestra los
 * turnos y no cada frase.
 *
 * @param segments Los renglones, en orden de inicio.
 * @param total Lo que dura el audio, en segundos.
 * @returns Los tramos en orden; vacío si no se sabe lo que dura.
 */
export function speakerStrips(segments: readonly Segment[], total: number): SpeakerStrip[] {
  if (!(total > 0)) return [];
  const clamp = (seconds: number) => Math.min(Math.max(0, seconds), total);
  const turns: { speaker: string; start: number; end: number }[] = [];
  for (const segment of segments) {
    const last = turns[turns.length - 1];
    if (last?.speaker === segment.speaker) {
      last.end = Math.max(last.end, clamp(segment.end));
    } else {
      turns.push({
        speaker: segment.speaker,
        start: clamp(segment.start),
        end: clamp(segment.end),
      });
    }
  }
  return turns
    .filter((turn) => turn.end > turn.start)
    .map((turn) => ({
      speaker: turn.speaker,
      x: (turn.start * PERCENT) / total,
      w: ((turn.end - turn.start) * PERCENT) / total,
    }));
}

/**
 * Cómo empieza `AudioLimits.engine` cuando el servicio de hoy tarda menos de
 * lo que dura el audio (`TRANSCRIBER=openai`, ADR-0007). Solo elige la
 * ayuda de la cola: el nombre no se pinta (regla de Benji, 11-12/12/2026).
 */
const FAST_ENGINE_PREFIX = 'openai/';

/**
 * La ayuda de la cola: con el servicio rápido tarda un poco menos de lo que
 * dura el audio; con los demás, casi lo mismo. Ninguna dice cuál es.
 *
 * @param engine El servicio de hoy (`AudioLimits.engine`), o vacío.
 */
export function queueHintFor(engine: string): string {
  return engine.startsWith(FAST_ENGINE_PREFIX)
    ? TRANSCRIBE_TEXTS.queueHintFast
    : TRANSCRIBE_TEXTS.queueHint;
}

/**
 * El texto para copiar: un renglón por frase, con su tiempo y su hablante
 * («[0:07] Hablante A: …»).
 */
export function transcriptText(segments: readonly Segment[]): string {
  return segments
    .map(
      (segment) =>
        `[${formatSeconds(segment.start)}] ${AUDIO_TEXTS.speaker(segment.speaker)}: ${segment.text}`,
    )
    .join('\n');
}

/** Alto mínimo de una rayita de la mini onda (fracción del alto). */
const MINI_WAVE_MIN = 0.2;

/**
 * La mini onda de un renglón de la lista («Cabina», como la maqueta). Es
 * adorno: la lista no trae el sonido de cada audio, así que el dibujo sale
 * de su id y siempre es el mismo para el mismo audio. No dice nada del
 * contenido.
 *
 * @param seed El id del audio.
 * @param bars Cuántas rayitas.
 * @returns Alturas de 0.2 a 1.
 */
export function miniWave(seed: number, bars: number): number[] {
  return Array.from(
    { length: bars },
    (_, bar) => MINI_WAVE_MIN + (1 - MINI_WAVE_MIN) * noise(seed * bars + bar + 1),
  );
}
