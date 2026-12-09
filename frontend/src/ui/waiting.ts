/**
 * Cómo se cuenta la espera de una consulta: el anillo que se llena y la frase
 * de en qué va.
 *
 * Una consulta tarda hasta unos 4 minutos en los casos más lentos (Benji,
 * 26/11/2026): el anillo se llena en ese tiempo y la frase cambia para que la
 * persona sepa que es normal esperar.
 *
 * Lo usan las consultas en curso (`components/Locate/PendingLookups.tsx`).
 *
 * No hace: no mide el tiempo (lo da el cronómetro de quien lo usa).
 */
import { type LookupSource, sourceName } from '../services/lookups';

/** Lo que tarda una consulta lenta: el anillo se llena en este tiempo. */
export const SLOW_LOOKUP_MS = 4 * 60 * 1000;
// Desde aquí se avisa que puede tardar.
const PATIENCE_MS = 60 * 1000;

/** Qué tan lleno va el anillo, de 0 a 1. */
export function waitProgress(elapsedMs: number): number {
  return Math.min(1, Math.max(0, elapsedMs / SLOW_LOOKUP_MS));
}

/**
 * La frase de en qué va la espera.
 *
 * @param source La compañía a la que se preguntó; `null` si son las dos (varias
 *   consultas en curso, unas a Telcel y otras a Altán).
 * @example waitStatus(5_000, 'fuente_a') // 'Preguntando a Telcel…'
 */
export function waitStatus(elapsedMs: number, source: LookupSource | null): string {
  if (elapsedMs < PATIENCE_MS) {
    return source ? `Preguntando a ${sourceName(source)}…` : 'Preguntando a Telcel y Altán…';
  }
  if (elapsedMs < SLOW_LOOKUP_MS) return 'Sigue buscando: puede tardar hasta 4 minutos.';
  return 'Está tardando más de lo normal. Puedes cancelarla o seguir esperando.';
}
