/**
 * Reglas de presentación de la corrección a mano de un renglón (F7, parte
 * 2; ADR-0008): qué hablantes se ofrecen al corregir, cómo se limpia el
 * texto antes de mandarlo, por qué el lápiz está apagado, lo que dice la
 * etiqueta «Corregido a mano» al pasar el ratón, qué renglones tienen sus
 * hallazgos viejos mientras el análisis se rehace y el análisis sin lo de
 * esos renglones (lo mismo que quita el reporte). «Unir letras» (ADR-0008):
 * qué letras hablan hoy, cuántos renglones tiene cada una, cuáles quedaron
 * unidas a mano con otra y con cuál conviene unir directo.
 *
 * Las reglas del texto y de los hablantes son las mismas del servidor
 * (`app/domain/corrections.py`, `speaker_label` de
 * `app/domain/transcription.py`): aquí solo sirven para avisar antes de
 * mandar; quien decide es el servidor.
 *
 * Lo usan `AudioPlayback`, `SegmentCorrection`, `SpeakerLegend`,
 * `SpeakerMerge` y `AudioView`. No hace: no
 * pide nada al servidor ni toca el DOM.
 */
import type { Audio, AudioAnalysis, Segment } from '../services/audios';
import { formatMexicoCity } from './dates';
import { CORRECTION_TEXTS } from './texts';

/** Lo más largo de un renglón corregido (`MAX_SEGMENT_CHARS` del servidor). */
export const MAX_SEGMENT_CHARS = 2000;
/** Lo más largo del nombre de un participante (`MAX_SPEAKER_NAME_CHARS` del servidor). */
export const MAX_SPEAKER_NAME_CHARS = 60;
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
  const present = presentSpeakers(segments);
  let index = 0;
  while (present.includes(speakerLabel(index))) index += 1;
  return [...present, speakerLabel(index)];
}

/** Las letras que hablan hoy, en orden de aparición (`present_speakers` del servidor). */
export function presentSpeakers(segments: readonly Pick<Segment, 'speaker'>[]): string[] {
  return [...new Set(segments.map((segment) => segment.speaker))];
}

/** Cuántos renglones tiene hoy una letra. */
export function linesOf(segments: readonly Pick<Segment, 'speaker'>[], speaker: string): number {
  return segments.filter((segment) => segment.speaker === speaker).length;
}

/**
 * La letra que le puso la máquina a un renglón: la original si una persona
 * la cambió (`machine_speaker` del servidor).
 */
export function machineSpeaker(segment: Pick<Segment, 'speaker' | 'originalSpeaker'>): string {
  return segment.originalSpeaker ?? segment.speaker;
}

/**
 * Las letras que puso la máquina (`_machine_letters` del servidor). Solo
 * esas se pueden unir con otra: «Deshacer» es «Separar» la letra, que
 * regresa los renglones que la máquina le puso; una letra que agregó el
 * lápiz («Otra persona») no tiene ninguno (revisión del 15/12/2026).
 */
export function machineSpeakers(
  segments: readonly Pick<Segment, 'speaker' | 'originalSpeaker'>[],
): Set<string> {
  return new Set(segments.map(machineSpeaker));
}

/** Una letra que quedó unida a mano con otra (`MergedSpeaker` del servidor). */
export interface MergedSpeaker {
  /** La letra de la máquina que ya no habla («C»). */
  letter: string;
  /** Las letras a las que pasaron sus renglones, en orden («A»; «A», «B» si se repartió). */
  into: string[];
  /** Cuántos renglones eran suyos. */
  lines: number;
}

/**
 * Las letras unidas a mano (`merged_speakers` del servidor, la misma regla
 * del reporte): las que usó la máquina y hoy no tienen ningún renglón,
 * porque una persona movió todos los suyos («Unir letras» o uno a uno con
 * el lápiz). Si a una letra todavía le queda un renglón, no se cuenta: esos
 * cambios se ven renglón por renglón («Corregido a mano»). Las letras no se
 * vuelven a nombrar: «A, B, D» está bien.
 *
 * @returns Cada letra unida, en el orden en que la usó la máquina.
 */
export function mergedSpeakers(
  segments: readonly Pick<Segment, 'speaker' | 'originalSpeaker'>[],
): MergedSpeaker[] {
  const present = new Set(presentSpeakers(segments));
  const moved = new Map<string, string[]>();
  for (const segment of segments) {
    const letter = machineSpeaker(segment);
    if (present.has(letter)) continue;
    moved.set(letter, [...(moved.get(letter) ?? []), segment.speaker]);
  }
  return [...moved].map(([letter, into]) => ({
    letter,
    into: [...new Set(into)],
    lines: into.length,
  }));
}

/**
 * La letra con la que conviene unir `speaker` sin elegir: su «misma voz»
 * (lo que dijo el análisis) si todavía habla y no es ella misma.
 *
 * @param speaker La letra de la leyenda.
 * @param sameAs Su «misma voz» (`SpeakerProfile.sameAs`), o `null`.
 * @param present Las letras que hablan hoy (`presentSpeakers`).
 * @returns La letra, o `null` si no hay botón directo.
 */
export function sameVoiceTarget(
  speaker: string,
  sameAs: string | null,
  present: readonly string[],
): string | null {
  return sameAs !== null && sameAs !== speaker && present.includes(sameAs) ? sameAs : null;
}

/**
 * El `id` de «Unir con…» de una letra en la leyenda (o, con `direct`, de
 * «Unir con A»): para regresarle el foco al cerrar la ventana o al separar.
 */
export function mergeButtonId(prefix: string, letter: string, direct = false): string {
  return `${prefix}-unir${direct ? '-directo' : ''}-${letter}`;
}

/** El `id` de «Separar C». */
export function splitButtonId(prefix: string, letter: string): string {
  return `${prefix}-separar-${letter}`;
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

/**
 * Las letras que siguen siendo la voz que describió la IA en el análisis que
 * se muestra (`_same_voices` del servidor): las que tienen un renglón que no
 * es viejo, o que es viejo pero sigue con el hablante de la máquina (una
 * corrección solo del texto, o una restauración). Una letra cuyos renglones
 * de hoy llegaron todos de otra letra después del análisis es otra persona:
 * por ejemplo, la que una corrección dejó sin renglones y que «Otra
 * persona» vuelve a ofrecer (es la primera libre).
 */
function sameVoices(
  segments: readonly Pick<Segment, 'speaker' | 'originalSpeaker'>[],
  stale: ReadonlySet<number>,
): ReadonlySet<string> {
  const voices = new Set<string>();
  segments.forEach((segment, index) => {
    const machine = segment.originalSpeaker ?? segment.speaker;
    if (!stale.has(index) || machine === segment.speaker) voices.add(segment.speaker);
  });
  return voices;
}

/**
 * El análisis sin lo que señala renglones viejos (`staleSegments`): sus
 * hallazgos y, de lo que dijo la IA, los temas y las posibles claves con su
 * cita, los lugares, las horas y la cita de cada hablante. Sus posiciones y
 * sus citas son del texto de antes: la lista «Hallazgos» cortaría el texto
 * nuevo con posiciones viejas y mostraría como dicho algo que no se dijo.
 * La «misma voz» de un hablante (`sameAs`) no es una cita y se queda, salvo
 * que señale a una letra que ya no es la voz que describió la IA: una
 * corrección puede cambiar quién habla, y entonces también se quitan el
 * papel y el apodo de esa letra. Es la que ya no habla (el aterrizaje del
 * análisis rehecho hace lo mismo) y la que quedó libre y se volvió a usar
 * para otra persona (`sameVoices`).
 *
 * Es la misma regla que el reporte (`_without_lines` y los hallazgos de
 * `audio_view` en `app/adapters/reports/view.py`), para que la pantalla y
 * el reporte digan lo mismo (ADR-0008 §6). El nivel, los temas del
 * diccionario, el resumen y el tema de la conversación se quedan: son del
 * audio entero.
 *
 * @param analysis El análisis que se muestra, o `null`.
 * @param stale Los renglones viejos (`staleSegments`).
 * @param segments La transcripción de hoy (de ella salen las letras que
 *   hablan y si cada una sigue siendo la misma voz).
 * @returns El mismo análisis si no hay renglones viejos; si no, uno nuevo sin lo de ellos.
 */
export function withoutStaleLines(
  analysis: AudioAnalysis | null,
  stale: ReadonlySet<number>,
  segments: readonly Pick<Segment, 'speaker' | 'originalSpeaker'>[],
): AudioAnalysis | null {
  if (!analysis || stale.size === 0) return analysis;
  const fresh = (item: { segment: number }) => !stale.has(item.segment);
  const voices = sameVoices(segments, stale);
  const insight = analysis.insight && {
    ...analysis.insight,
    speakers: analysis.insight.speakers
      .filter((profile) => voices.has(profile.label))
      .map((profile) => ({
        ...profile,
        evidence: profile.evidence && fresh(profile.evidence) ? profile.evidence : null,
        sameAs: profile.sameAs !== null && voices.has(profile.sameAs) ? profile.sameAs : null,
      })),
    topics: analysis.insight.topics.filter((topic) => fresh(topic.evidence)),
    codeSuggestions: analysis.insight.codeSuggestions.filter((topic) => fresh(topic.evidence)),
    places: analysis.insight.places.filter(fresh),
    times: analysis.insight.times.filter(fresh),
  };
  return { ...analysis, findings: analysis.findings.filter(fresh), insight };
}
