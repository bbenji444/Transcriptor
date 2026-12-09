/**
 * Reglas de presentación de los créditos que comparten varias pantallas: el
 * umbral de «te quedan pocos», el nivel del saldo, el color de cada estado de
 * una solicitud y lo que cuesta una consulta a cada compañía (Benji,
 * 07/12/2026).
 *
 * Lo usan `Credits/*` y `Locate/LookupForm`. No hace: no pide nada al servidor.
 */
import type { ChipTone } from '../components/ui/HudChip';
import {
  type CompanyPrice,
  type CreditRequestStatus,
  DEFAULT_LOOKUP_COST,
} from '../services/credits';
import { LOOKUP_SOURCES, type LookupSource } from '../services/lookups';

/** Desde cuántos créditos se avisa «te quedan pocos» (unas 2 tandas de 5 números). */
export const LOW_CREDITS = 10;

/** Cómo va el saldo: sin ninguno, pocos o bien (`null` = ilimitados). */
export function creditLevel(balance: number | null): 'vacio' | 'poco' | undefined {
  if (balance === null) return undefined;
  if (balance === 0) return 'vacio';
  return balance <= LOW_CREDITS ? 'poco' : undefined;
}

/**
 * Lo que cuesta una consulta a esa compañía, igual que `cost_of` del
 * servidor: sin precio guardado, `DEFAULT_LOOKUP_COST`; `null` (las dos a la
 * vez, que ya no se ofrece), lo de la más cara. `undefined` si aún no llegan
 * los precios.
 */
export function lookupCost(
  prices: readonly CompanyPrice[] | undefined,
  source: LookupSource | null,
): number | undefined {
  if (!prices) return undefined;
  const costOf = (code: LookupSource) =>
    prices.find((price) => price.code === code)?.cost ?? DEFAULT_LOOKUP_COST;
  if (source === null) return Math.max(...LOOKUP_SOURCES.map((option) => costOf(option.value)));
  return costOf(source);
}

/** El color de cada estado de una solicitud. */
export const STATUS_TONE: Readonly<Record<CreditRequestStatus, ChipTone>> = {
  pending: 'amber',
  approved: 'green',
  rejected: 'rose',
};
