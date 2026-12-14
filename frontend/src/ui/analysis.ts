/**
 * Reglas de presentación del análisis (F4) que comparten varias pantallas:
 * el color de cada tema, el nivel de interés en palabras y su color, el
 * texto partido para resaltar los hallazgos (y, desde la F7, subrayar las
 * palabras dudosas), la nota del resumen y si un audio se está volviendo a
 * analizar.
 *
 * Lo usan el audio abierto («Transcribir» y «Audios»), la tabla de
 * «Audios», el «Diccionario» y la bitácora. No hace: no pide nada al
 * servidor ni toca el DOM.
 */
import type { CSSProperties } from 'react';

import type { ChipTone } from '../components/ui/HudChip';
import type { Audio, Doubt, Finding, InterestLabel, Segment } from '../services/audios';
import type { AudioStage } from '../services/events';
import { ANALYSIS_TEXTS } from './texts';

/**
 * El color de pantalla de cada color del diccionario (la paleta de estados
 * de Oráculo, hud.css): narcotráfico violeta, extorsión ámbar, homicidio
 * rojo, lavado verde, los temas propios cian y el gris para lo demás.
 */
export const TOPIC_COLOR_VARS: Readonly<Record<string, string>> = {
  violet: 'var(--hud-violet)',
  amber: 'var(--hud-amber)',
  red: 'var(--hud-rose)',
  green: 'var(--hud-green)',
  cyan: 'var(--hud-cyan)',
  slate: 'var(--hud-muted)',
};

/** Un color que no se conoce (de un servidor más nuevo) se ve cian, como los temas propios. */
const UNKNOWN_TOPIC_COLOR = 'var(--hud-cyan)';

/**
 * Cortes del nivel de interés (los de `domain/analysis.py`): alto desde 70,
 * medio desde 40, bajo desde 1; 0 es «Sin hallazgos».
 */
export const INTEREST_HIGH_FROM = 70;
export const INTEREST_MEDIUM_FROM = 40;
export const INTEREST_LOW_FROM = 1;

/** El color del chip de cada nivel (alto rojo, medio ámbar, bajo cian, sin hallazgos gris). */
export const INTEREST_TONE: Readonly<Record<InterestLabel, ChipTone>> = {
  high: 'rose',
  medium: 'amber',
  low: 'cyan',
  none: 'slate',
};

/** El color del medidor circular de cada nivel (los mismos del chip). */
const INTEREST_COLOR_VARS: Readonly<Record<InterestLabel, string>> = {
  high: 'var(--hud-rose)',
  medium: 'var(--hud-amber)',
  low: 'var(--hud-cyan)',
  none: 'var(--hud-muted)',
};

/** El medidor mide de 0 a 100 (`pathLength` del círculo). */
const GAUGE_LENGTH = 100;

/** El color de pantalla de un tema. */
export function topicColor(color: string): string {
  return TOPIC_COLOR_VARS[color] ?? UNKNOWN_TOPIC_COLOR;
}

/** El estilo que pinta una pieza con el color de su tema (`--tema` en transcriptor.css). */
export function topicStyle(color: string): CSSProperties {
  return { '--tema': topicColor(color) } as CSSProperties;
}

/** El estilo de una cuenta de color (`.color-3d`) con el color de su tema. */
export function beadStyle(color: string): CSSProperties {
  return { '--color-3d': topicColor(color) } as CSSProperties;
}

/**
 * El nivel en palabras a partir del número, por si el servidor no lo manda.
 *
 * @example interestLabelFor(82) // 'high'
 * @example interestLabelFor(0) // 'none'
 */
export function interestLabelFor(level: number): InterestLabel {
  if (level >= INTEREST_HIGH_FROM) return 'high';
  if (level >= INTEREST_MEDIUM_FROM) return 'medium';
  if (level >= INTEREST_LOW_FROM) return 'low';
  return 'none';
}

/** El chip de la lista: «Alto · 82» o «Sin hallazgos». */
export function interestChipText(label: InterestLabel, level: number): string {
  return ANALYSIS_TEXTS.chip(label, level);
}

/**
 * El estilo del medidor circular: su color y cuánto queda sin llenar
 * (`--gauge-offset`, de 0 a 100).
 */
export function gaugeStyle(label: InterestLabel, level: number): CSSProperties {
  const clamped = Math.min(Math.max(0, level), GAUGE_LENGTH);
  return {
    '--gauge-color': INTEREST_COLOR_VARS[label],
    '--gauge-offset': GAUGE_LENGTH - clamped,
  } as CSSProperties;
}

/** El color del nivel en palabras («ALTO»), mezclado con la tinta como en la maqueta. */
export function interestWordStyle(label: InterestLabel): CSSProperties {
  return {
    color: `color-mix(in srgb, ${INTEREST_COLOR_VARS[label]} 55%, var(--hud-ink))`,
  };
}

/** Un pedazo del texto de un renglón: suelto, o un hallazgo para resaltar. */
export interface TextPart {
  text: string;
  /** El hallazgo de ese pedazo, o `null` si es texto suelto. */
  finding: Finding | null;
  /** La palabra dudosa de ese pedazo (F7), si la hay; puede ir dentro de un hallazgo. */
  doubt?: Doubt;
}

/** Un tramo del texto en letras, ya recortado al renglón. */
interface Span<T> {
  item: T;
  start: number;
  end: number;
}

/**
 * Los tramos dentro del texto, en orden y sin encimarse: lo que se sale se
 * recorta, lo vacío se ignora y, si dos se enciman, se queda el que empieza
 * antes (o el más largo si empiezan juntos).
 */
function cleanSpans<T extends { start: number; end: number }>(
  items: readonly T[],
  length: number,
): Span<T>[] {
  const spans = items
    .map((item) => ({
      item,
      start: Math.max(0, Math.min(Math.trunc(item.start), length)),
      end: Math.max(0, Math.min(Math.trunc(item.end), length)),
    }))
    .filter((span) => Number.isFinite(span.start) && span.end > span.start)
    .sort((a, b) => a.start - b.start || b.end - a.end);
  const kept: Span<T>[] = [];
  let cursor = 0;
  for (const span of spans) {
    // Encimado con el anterior: se queda el anterior.
    if (span.start < cursor) continue;
    kept.push(span);
    cursor = span.end;
  }
  return kept;
}

/**
 * Parte el pedazo `[from, to)` de un renglón por las dudas que caen en él.
 * Un pedazo de duda conserva el hallazgo del pedazo de donde sale.
 */
function splitByDoubts(
  letters: readonly string[],
  from: number,
  to: number,
  finding: Finding | null,
  doubts: readonly Span<Doubt>[],
): TextPart[] {
  const parts: TextPart[] = [];
  let cursor = from;
  for (const span of doubts) {
    const start = Math.max(span.start, from);
    const end = Math.min(span.end, to);
    if (end <= start) continue;
    if (start > cursor) parts.push({ text: letters.slice(cursor, start).join(''), finding });
    parts.push({ text: letters.slice(start, end).join(''), finding, doubt: span.item });
    cursor = end;
  }
  if (cursor < to) parts.push({ text: letters.slice(cursor, to).join(''), finding });
  return parts;
}

/**
 * Parte el texto de un renglón en pedazos sueltos y resaltados.
 *
 * Las posiciones (`start`, `end`) las da el servidor en letras de Python
 * (puntos de código). JavaScript cuenta en unidades de UTF-16, que no son
 * lo mismo con un emoji; por eso se cuenta con `Array.from`, que sí va por
 * puntos de código.
 *
 * No se rompe con datos raros: lo que se sale del texto se recorta, lo
 * vacío se ignora y, si dos hallazgos se enciman (el servidor no los
 * encima, pero un texto editado podría), se queda el que empieza antes (o
 * el más largo si empiezan juntos) y el otro no se resalta. Con las dudas
 * (F7) pasa lo mismo entre ellas.
 *
 * Primero se parte por los hallazgos, como antes, y luego cada pedazo por
 * las palabras dudosas: una duda que cruza el borde de un hallazgo queda en
 * dos pedazos, uno dentro y otro fuera, los dos con su `doubt`.
 *
 * @param text El texto del renglón.
 * @param findings Los hallazgos de ese renglón, en cualquier orden.
 * @param doubts Las palabras dudosas de ese renglón (F7), en cualquier orden.
 * @returns Los pedazos en orden; juntos dan el texto completo.
 */
export function highlightParts(
  text: string,
  findings: readonly Finding[],
  doubts: readonly Doubt[] = [],
): TextPart[] {
  const letters = Array.from(text);
  const length = letters.length;
  const doubtSpans = cleanSpans(doubts, length);
  const parts: TextPart[] = [];
  let cursor = 0;
  for (const span of cleanSpans(findings, length)) {
    if (span.start > cursor) {
      parts.push(...splitByDoubts(letters, cursor, span.start, null, doubtSpans));
    }
    parts.push(...splitByDoubts(letters, span.start, span.end, span.item, doubtSpans));
    cursor = span.end;
  }
  if (cursor < length) parts.push(...splitByDoubts(letters, cursor, length, null, doubtSpans));
  // Un renglón vacío da un solo pedazo vacío (quien dibuja siempre tiene uno).
  if (parts.length === 0) parts.push({ text: '', finding: null });
  return parts;
}

/**
 * Los hallazgos de cada renglón, por su posición en `segments`.
 *
 * @returns Un mapa renglón → hallazgos (solo los renglones que tienen).
 */
export function findingsBySegment(findings: readonly Finding[]): Map<number, Finding[]> {
  const bySegment = new Map<number, Finding[]>();
  for (const finding of findings) {
    const list = bySegment.get(finding.segment);
    if (list) list.push(finding);
    else bySegment.set(finding.segment, [finding]);
  }
  return bySegment;
}

/**
 * Lo que se dijo en el audio para un hallazgo («del pollo»), tal cual del
 * texto; si las posiciones no cuadran con el texto, la palabra del
 * diccionario.
 */
export function spokenText(segments: readonly Segment[], finding: Finding): string {
  const segment = segments[finding.segment];
  if (!segment) return finding.term;
  const said = Array.from(segment.text).slice(finding.start, finding.end).join('').trim();
  return said === '' ? finding.term : said;
}

/** La ayuda de una palabra resaltada: «el pollo = Cocaína · Narcotráfico». */
export function markTitle(finding: Finding): string {
  return ANALYSIS_TEXTS.markTitle(finding.term, finding.meaning, finding.topicName);
}

/** El motor del resumen que no usa IA (`ExtractiveSummarizer.name`). */
export const EXTRACTIVE_ENGINE = 'extractivo';

/**
 * La marca que trae el motor del resumen cuando la IA no respondió y se usó
 * el extractivo de respaldo: `extractivo (sin IA: el motor no respondió)`
 * (`AnalyzeTranscript` en el servidor).
 */
const FALLBACK_MARK = '(sin IA';

/**
 * La nota debajo del resumen: con IA se pide revisarlo contra el audio; sin
 * IA, se dice que son las frases con más hallazgos; y si la IA no respondió,
 * se dice que es el respaldo sin IA. Antes el respaldo se anotaba como
 * «hecho por IA», porque su motor no es exactamente `extractivo`.
 *
 * @returns La nota, o `null` si no se sabe qué motor lo hizo.
 */
export function summaryNote(engine: string): string | null {
  if (engine === '') return null;
  if (!engine.startsWith(EXTRACTIVE_ENGINE)) return ANALYSIS_TEXTS.summaryAi;
  return engine.includes(FALLBACK_MARK)
    ? ANALYSIS_TEXTS.summaryFallback
    : ANALYSIS_TEXTS.summaryExtractive;
}

/**
 * Si un audio listo se está volviendo a analizar: alguien lo pidió y el
 * trabajador no lo toma todavía (`analysisRequested`), o un aviso en vivo
 * dice que ya lo está analizando.
 *
 * En la base, un audio que se vuelve a analizar sigue «listo»: solo el
 * aviso en vivo dice «analizando» (y luego «listo»).
 *
 * @param audio El audio, como lo dio la API.
 * @param live La última etapa avisada en vivo (`store/live.ts`).
 */
export function isReanalyzing(audio: Audio, live: AudioStage | undefined): boolean {
  return audio.status === 'done' && (audio.analysisRequested || live === 'analyzing');
}
