/**
 * Reparto estimado del tiempo de un renglón entre sus palabras, para la
 * lectura sincronizada (F8, ADR-0010): mientras suena un renglón, sus
 * palabras se van encendiendo.
 *
 * La transcripción solo guarda cuándo empieza y cuándo termina cada renglón,
 * no cada palabra. Aquí se reparte ese tiempo según el largo de cada palabra
 * y las pausas de la puntuación. Es una aproximación: sirve para acompañar
 * la lectura, no para decir en qué instante se dijo una palabra.
 *
 * Lo usa `AudioPlayback`. No hace: no toca el audio ni conoce el reloj; solo
 * recibe qué parte del renglón ya pasó (de 0 a 1).
 */

/**
 * Lo que cuesta decir cualquier palabra además de sus letras (el corte entre
 * una y otra). Decisión del ADR-0010: con 1, «a» y «de» no pasan en un
 * parpadeo junto a una palabra larga.
 */
const WORD_PAUSE = 1;
/** Pausa de una coma, un punto y coma o dos puntos, medida en letras (ADR-0010). */
const SHORT_PAUSE = 2;
/** Pausa de un punto, una pregunta, una exclamación o puntos suspensivos (ADR-0010). */
const LONG_PAUSE = 4;

const SHORT_PAUSE_END = /[,;:]$/;
const LONG_PAUSE_END = /[.?!…]$/;

/** Una palabra del renglón: dónde termina en el texto y cuánto pesa decirla. */
interface TimedWord {
  end: number;
  weight: number;
}

function timedWords(text: string): TimedWord[] {
  const words: TimedWord[] = [];
  for (const match of text.matchAll(/\S+/g)) {
    const word = match[0];
    let weight = Array.from(word).length + WORD_PAUSE;
    if (LONG_PAUSE_END.test(word)) weight += LONG_PAUSE;
    else if (SHORT_PAUSE_END.test(word)) weight += SHORT_PAUSE;
    words.push({ end: match.index + word.length, weight });
  }
  return words;
}

/**
 * Hasta qué carácter del renglón se estima que ya se dijo.
 *
 * La palabra que se está diciendo cuenta como dicha desde que empieza: el
 * resultado siempre cae al final de una palabra.
 *
 * @param text El texto del renglón.
 * @param progress Qué parte del tiempo del renglón ya pasó, de 0 a 1 (fuera
 *   de ese rango se ajusta).
 * @returns La posición (como en `String.slice`) donde termina la última
 *   palabra dicha; 0 si el renglón no tiene palabras.
 */
export function saidLength(text: string, progress: number): number {
  const words = timedWords(text);
  const total = words.reduce((sum, word) => sum + word.weight, 0);
  if (total === 0) return 0;
  const target = Math.min(1, Math.max(0, progress)) * total;
  let before = 0;
  let said = 0;
  for (const word of words) {
    if (before > target) break;
    said = word.end;
    before += word.weight;
  }
  return said;
}
