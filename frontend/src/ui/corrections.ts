/**
 * Reglas de presentación de la corrección a mano de un renglón (F7, parte
 * 2; ADR-0008): qué hablantes se ofrecen al corregir, cómo se limpia el
 * texto antes de mandarlo, por qué el lápiz está apagado, lo que dice la
 * etiqueta «Corregido a mano» al pasar el ratón y qué renglones tienen sus
 * hallazgos viejos mientras el análisis se rehace.
 *
 * Las reglas del texto y de los hablantes son las mismas del servidor
 * (`app/domain/corrections.py`, `speaker_label` de
 * `app/domain/transcription.py`): aquí solo sirven para avisar antes de
 * mandar; quien decide es el servidor.
 *
 * Lo usan `AudioPlayback`, `SegmentCorrection` y `AudioView`. No hace: no
 * pide nada al servidor ni toca el DOM.
 */
import type { Audio, Segment } from '../services/audios';
import { formatMexicoCity } from './dates';
import { CORRECTION_TEXTS } from './texts';

/** Lo más largo de un renglón corregido (`MAX_SEGMENT_CHARS` del servidor). */
export const MAX_SEGMENT_CHARS = 2000;
/**
 * Lo que puede crecer un renglón de la máquina más largo que eso
 * (`SEGMENT_GROWTH_CHARS` del servidor): OpenAI sin hablantes arma uno por
 * ventana de 10 minutos y ElevenLabs junta un monólogo entero.
 */
export const SEGMENT_GROWTH_CHARS = 500;

/** Las letras de los hablantes, como `SPEAKER_LABELS` del servidor. */
const SPEAKER_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ';

/**
 * Lo que se vuelve espacio: saltos de línea (también los de Unicode) y el
 * tabulador (`_TO_SPACE` del servidor).
 */
const TO_SPACE: ReadonlySet<string> = new Set(['\n', '\r', '\t', '\v', '\f', '\u0085', ' ', ' ']);
/**
 * Los caracteres invisibles (`_INVISIBLE` del servidor): las categorías
 * Unicode «Otro» (C): control, formato (U+202E invierte el texto en
 * pantalla, U+200B no se ve), surrogado suelto, uso privado y sin asignar. En
 * un texto que es evidencia, lo que se ve tiene que ser lo que se guarda.
 */
const INVISIBLE = /\p{C}/u;

/**
 * La letra del hablante número `index` (0 → «A»); después de la Z, «A2»,
 * «B2»… (`speaker_label` del servidor).
 */
export function speakerLabel(index: number): string {
  const letter = SPEAKER_LETTERS[index % SPEAKER_LETTERS.length] ?? 'A';
  const round = Math.floor(index / SPEAKER_LETTERS.length);
  return round === 0 ? letter : `${letter}${String(round + 1)}`;
}

/**
 * Los hablantes que puede llevar un renglón corregido: los del audio, en
 * orden de aparición, y la primera letra que no usa nadie (una persona que
 * la máquina no separó se agrega de una en una).
 *
 * @returns Las letras; la última es la nueva.
 */
export function allowedSpeakers(segments: readonly Segment[]): string[] {
  const present = [...new Set(segments.map((segment) => segment.speaker))];
  let index = 0;
  while (present.includes(speakerLabel(index))) index += 1;
  return [...present, speakerLabel(index)];
}

/** El texto limpio, o por qué no se puede guardar. */
export type CleanText = { ok: true; text: string } | { ok: false; error: string };

/** Cuántas letras cuenta Python: puntos de código, no unidades de UTF-16. */
function letterCount(text: string): number {
  return Array.from(text).length;
}

/**
 * Lo más largo que puede quedar un renglón corregido (`max_segment_chars`
 * del servidor): `MAX_SEGMENT_CHARS` o, si lo que escribió la máquina ya era
 * más largo, su largo más `SEGMENT_GROWTH_CHARS`. Se mide contra el
 * original: así corregir varias veces no lo hace crecer.
 */
export function maxSegmentChars(segment: Pick<Segment, 'text' | 'originalText'>): number {
  const machine = segment.originalText ?? segment.text;
  return Math.max(MAX_SEGMENT_CHARS, letterCount(machine) + SEGMENT_GROWTH_CHARS);
}

/**
 * El texto corregido como lo guarda el servidor: los saltos de línea y
 * tabuladores vueltos espacio, sin espacios en los extremos, de 1 a
 * `maxChars` letras y sin caracteres invisibles.
 *
 * @param maxChars El tope del renglón (`maxSegmentChars`).
 * @example cleanSegmentText('  Ya\nllegó  ') // { ok: true, text: 'Ya llegó' }
 */
export function cleanSegmentText(raw: string, maxChars = MAX_SEGMENT_CHARS): CleanText {
  const letters = Array.from(raw.replaceAll('\r\n', ' ')).map((char) =>
    TO_SPACE.has(char) ? ' ' : char,
  );
  const text = letters.join('').trim();
  if (text === '') return { ok: false, error: CORRECTION_TEXTS.empty };
  if (letterCount(text) > maxChars) {
    return { ok: false, error: CORRECTION_TEXTS.tooLong(maxChars) };
  }
  if (INVISIBLE.test(text)) return { ok: false, error: CORRECTION_TEXTS.badChars };
  return { ok: true, text };
}

/**
 * Por qué el lápiz está apagado, o `null` si se puede corregir.
 *
 * @param audio El audio (para saber si espera volver a transcribirse).
 * @param canEdit Lo que dice el servidor (`AudioDetail.canEdit`).
 */
export function lockReason(audio: Audio, canEdit: boolean): string | null {
  if (audio.redoPending) return CORRECTION_TEXTS.lockedRedo;
  if (!canEdit || audio.status !== 'done') return CORRECTION_TEXTS.lockedBusy;
  return null;
}

/**
 * Lo que dice la etiqueta «Corregido a mano» al pasar el ratón: «Por Ana
 * López el 14/12/2026 13:05» (hora de la Ciudad de México).
 */
export function editedTooltip(segment: Segment): string {
  const date = segment.editedAt ? formatMexicoCity(segment.editedAt).replace(', ', ' ') : '';
  return CORRECTION_TEXTS.editedBy(segment.editedBy ?? CORRECTION_TEXTS.someone, date);
}

/**
 * Los renglones cuyos hallazgos son de un texto que ya no está: los que
 * cambiaron (por corregirlos o restaurarlos, aquí o en otra pantalla)
 * después del análisis que se muestra (`changedAt`, la misma regla que
 * `changed_after_analysis` del servidor), y, mientras el análisis se rehace,
 * los que se tocaron aquí aunque el renglón nuevo todavía no llegue. Sus
 * posiciones ya no cuadran con el texto nuevo: no se resaltan hasta que el
 * análisis se rehaga, ni si el rehecho falla.
 *
 * @param segments Los renglones como están ahora.
 * @param analyzedAt Cuándo se hizo el análisis que se muestra (ISO 8601), o `null`.
 * @param touched Los que se corrigieron o restauraron en esta pantalla.
 * @param reanalyzing Si el análisis se está rehaciendo.
 */
export function staleSegments(
  segments: readonly Segment[],
  analyzedAt: string | null,
  touched: ReadonlySet<number>,
  reanalyzing: boolean,
): ReadonlySet<number> {
  const stale = new Set(reanalyzing ? touched : []);
  const since = analyzedAt === null ? Number.NEGATIVE_INFINITY : Date.parse(analyzedAt);
  segments.forEach((segment, index) => {
    if (segment.changedAt !== null && Date.parse(segment.changedAt) > since) stale.add(index);
  });
  return stale;
}
