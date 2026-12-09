/**
 * Reglas de presentación de los créditos que comparten varias pantallas: el
 * umbral de «te quedan pocos», el nivel del saldo, el color de cada estado de
 * una solicitud y lo que cuesta un audio (del localizador, adaptado al
 * minuto de audio; ADR-0005).
 *
 * Lo usan `Credits/*` y la subida de audios. No hace: no pide nada al servidor.
 */
import type { ChipTone } from '../components/ui/HudChip';
import {
  AUDIO_MINUTE,
  type CreditPrice,
  type CreditRequestStatus,
  DEFAULT_MINUTE_COST,
} from '../services/credits';

/** Desde cuántos créditos se avisa «te quedan pocos» (unos 10 minutos de audio). */
export const LOW_CREDITS = 10;
/** Segundos de un minuto (el cobro cuenta cada minuto empezado). */
const SECONDS_PER_MINUTE = 60;

/** Cómo va el saldo: sin ninguno, pocos o bien (`null` = ilimitados). */
export function creditLevel(balance: number | null): 'vacio' | 'poco' | undefined {
  if (balance === null) return undefined;
  if (balance === 0) return 'vacio';
  return balance <= LOW_CREDITS ? 'poco' : undefined;
}

/**
 * Los minutos que se cobran de un audio, igual que `billable_minutes` del
 * servidor: cada minuto empezado cuenta, y al menos uno.
 *
 * @example billableMinutes(61) // 2
 */
export function billableMinutes(durationSeconds: number): number {
  return Math.max(1, Math.ceil(durationSeconds / SECONDS_PER_MINUTE));
}

/** El precio del minuto: sin precio guardado, `DEFAULT_MINUTE_COST`. */
export function minuteCost(prices: readonly CreditPrice[] | undefined): number | undefined {
  if (!prices) return undefined;
  return prices.find((price) => price.code === AUDIO_MINUTE)?.cost ?? DEFAULT_MINUTE_COST;
}

/**
 * Lo que cuesta un audio de esa duración, igual que `cost_of` del servidor.
 * `undefined` si aún no llegan los precios.
 */
export function audioCost(
  prices: readonly CreditPrice[] | undefined,
  durationSeconds: number,
): number | undefined {
  const perMinute = minuteCost(prices);
  return perMinute === undefined ? undefined : billableMinutes(durationSeconds) * perMinute;
}

/** El color de cada estado de una solicitud. */
export const STATUS_TONE: Readonly<Record<CreditRequestStatus, ChipTone>> = {
  pending: 'amber',
  approved: 'green',
  rejected: 'rose',
};
