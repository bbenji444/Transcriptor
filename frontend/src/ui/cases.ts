/**
 * Reglas de presentación de las carpetas de audios (F3) que comparten la
 * lista de «Casos» y una carpeta abierta: con quién se comparte o de quién
 * es.
 *
 * Escrito de nuevo para el transcriptor: el `ui/cases.ts` del localizador
 * era de las carpetas de números con trayecto y no queda nada de él.
 *
 * F9: también lo que dibuja la ficha de una carpeta: su «espectro» (una
 * barra por audio, del color de su valoración) y cuánto duran sus audios.
 *
 * No hace: no pide nada al servidor ni dibuja.
 */
import type { Case, CaseValuation } from '../services/cases';
import { miniWave } from './audios';
import { CASE_TEXTS } from './texts';

/** Una valoración de la carpeta, en el orden en que se muestran. */
export type CaseLevel = keyof CaseValuation;
export const CASE_LEVELS: readonly CaseLevel[] = ['high', 'medium', 'low', 'none', 'pending'];

/** Cuántas barras caben en el espectro de una ficha sin que se aprieten
 *  (medido en la maqueta: la ficha más angosta mide 310 px). */
export const SPECTRUM_MAX_BARS = 40;

const SECONDS_PER_MINUTE = 60;
const MINUTES_PER_HOUR = 60;

/** Una barra del espectro: de qué valoración es y qué tan alta (0 a 1). */
export interface SpectrumBar {
  level: CaseLevel;
  height: number;
}

/**
 * El espectro de una carpeta: una barra por audio, del color de su
 * valoración, revueltas siempre igual para la misma carpeta. Si tiene más
 * audios de los que caben, las barras se reparten en la misma proporción.
 * Las alturas son adorno (salen del id): no dicen nada del contenido.
 *
 * @example spectrum({ id: 3, valuation: { high: 1, medium: 0, low: 1, none: 0, pending: 0 } }).length // 2
 */
export function spectrum(folder: Pick<Case, 'id' | 'valuation'>): SpectrumBar[] {
  const total = CASE_LEVELS.reduce((sum, level) => sum + folder.valuation[level], 0);
  if (total === 0) return [];
  const scale = total > SPECTRUM_MAX_BARS ? SPECTRUM_MAX_BARS / total : 1;
  const levels = CASE_LEVELS.flatMap((level) => {
    const count = folder.valuation[level];
    // Con muchos audios, cada valoración que exista conserva al menos una barra.
    const bars = count === 0 ? 0 : Math.max(1, Math.round(count * scale));
    return Array.from({ length: bars }, () => level);
  });
  const order = miniWave(folder.id + 1, levels.length);
  const heights = miniWave(folder.id + 2, levels.length);
  return levels
    .map((level, index) => ({ level, key: order[index] ?? 0 }))
    .sort((a, b) => a.key - b.key)
    .map(({ level }, index) => ({ level, height: heights[index] ?? 1 }));
}

/**
 * Lo que duran juntos los audios de una carpeta, en palabras.
 *
 * @example listenTime(7080) // '1 h 58 min'
 * @example listenTime(45) // '45 s'
 */
export function listenTime(seconds: number): string {
  if (seconds <= 0) return CASE_TEXTS.noTime;
  if (seconds < SECONDS_PER_MINUTE) return CASE_TEXTS.seconds(Math.round(seconds));
  const minutes = Math.round(seconds / SECONDS_PER_MINUTE);
  if (minutes < MINUTES_PER_HOUR) return CASE_TEXTS.minutes(minutes);
  return CASE_TEXTS.hours(Math.floor(minutes / MINUTES_PER_HOUR), minutes % MINUTES_PER_HOUR);
}

/** Las iniciales de una persona para su marca en la ficha («Ana Robles» → «AR»). */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const letters = words.length > 1 ? [words[0], words[words.length - 1]] : words;
  return letters.map((word) => (word ?? '').charAt(0).toLocaleUpperCase('es-MX')).join('');
}

/**
 * Con quién se comparte la carpeta (si es mía) o de quién es (si me la
 * comparten).
 *
 * @example sharingText(miaSinCompartir) // 'No se comparte con nadie.'
 * @example sharingText(deAna) // 'De Ana López'
 */
export function sharingText(folder: Pick<Case, 'mine' | 'ownerName' | 'sharedWith'>): string {
  if (!folder.mine) return CASE_TEXTS.ownerOf(folder.ownerName);
  return folder.sharedWith.length > 0
    ? CASE_TEXTS.sharedWith(folder.sharedWith.map((person) => person.displayName))
    : CASE_TEXTS.notShared;
}
