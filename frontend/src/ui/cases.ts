/**
 * Cuentas de la pantalla de «Casos» (F7): la nota y cada cuánto va el
 * seguimiento de un número, el filtro de la lista y las compañías de cada
 * número.
 *
 * Lo usan `components/Cases/`. No hace: no llama a la API.
 */
import type { CaseStatus, CaseSummary, TrackPoint } from '../services/cases';
import { LOOKUP_SOURCES, type LookupSource } from '../services/lookups';
import { NOTE_MAX_CHARS } from './automatic';

const MINUTES_PER_HOUR = 60;

// La nota de la búsqueda de un seguimiento dice de qué carpeta salió
// (`follow_note` en `backend/app/application/use_cases/cases.py`).
const FOLLOW_NOTE_PREFIX = 'Caso: ';

/**
 * La nota de la búsqueda automática de un seguimiento, recortada al largo de
 * la nota de una búsqueda automática.
 *
 * @example followNote('Robo 7') // 'Caso: Robo 7'
 */
export function followNote(caseName: string): string {
  return `${FOLLOW_NOTE_PREFIX}${caseName}`.slice(0, NOTE_MAX_CHARS).trimEnd();
}

/** «HH:MM» a minutos desde la medianoche (`null` si no es una hora). */
export function minutesOf(clock: string): number | null {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(clock);
  if (!match) return null;
  return Number(match[1]) * MINUTES_PER_HOUR + Number(match[2]);
}

/**
 * Cada cuántos minutos va un seguimiento, leído de sus horas: el hueco más
 * corto entre dos seguidas (el de la medianoche puede ser más largo).
 *
 * @example followGap(['09:00', '11:00', '13:00']) // 120
 * @returns `null` con una sola hora.
 */
export function followGap(times: readonly string[]): number | null {
  const minutes = times
    .map(minutesOf)
    .filter((value): value is number => value !== null)
    .sort((a, b) => a - b);
  const gaps = minutes.slice(1).map((value, i) => value - (minutes[i] ?? value));
  const gap = gaps.length > 0 ? Math.min(...gaps) : 0;
  return gap > 0 ? gap : null;
}

/** Qué carpetas mostrar: abiertas, cerradas o todas. */
export type CaseFilter = CaseStatus | 'all';

/** Las carpetas del filtro, en el orden del servidor (primero las propias). */
export function filterCases(items: readonly CaseSummary[], filter: CaseFilter): CaseSummary[] {
  return filter === 'all' ? [...items] : items.filter((item) => item.status === filter);
}

/**
 * Las compañías que respondieron por un número en el caso, en el orden fijo
 * de `LOOKUP_SOURCES` (Telcel, luego Altán), sin repetir.
 *
 * Sale de los puntos de su trayecto: la carpeta no guarda la compañía del
 * número, y una misma línea puede tener consultas de las dos (portabilidad,
 * o se consultó en ambas). Sin consultas, la lista queda vacía y no se pinta
 * logo.
 *
 * Args:
 *   track: El trayecto del número (o `undefined` mientras llega).
 *
 * Returns:
 *   Las fuentes presentes, cada una una vez.
 *
 * Example:
 *   carriersOf(track) // ['fuente_a']
 */
export function carriersOf(
  track: { points: readonly Pick<TrackPoint, 'source'>[] } | undefined,
): LookupSource[] {
  if (!track) return [];
  const seen = new Set(track.points.map((point) => point.source));
  return LOOKUP_SOURCES.map((option) => option.value).filter((source) => seen.has(source));
}

/** Las carpetas de una persona. */
export interface OwnerGroup {
  key: string;
  name: string;
  items: CaseSummary[];
}

/**
 * Junta las carpetas por persona, en orden alfabético por nombre.
 *
 * Args:
 *   items: Las carpetas ajenas (ya filtradas).
 *   unknown: El nombre de quien no trae nombre.
 *
 * Returns:
 *   Un grupo por persona, con sus carpetas en el orden en que llegaron (la
 *   más reciente primero).
 */
export function groupByOwner(items: readonly CaseSummary[], unknown: string): OwnerGroup[] {
  const groups = new Map<string, OwnerGroup>();
  for (const item of items) {
    const key = item.owner ?? item.ownerName ?? '';
    const group = groups.get(key) ?? {
      key,
      name: item.ownerName ?? item.owner ?? unknown,
      items: [],
    };
    group.items.push(item);
    groups.set(key, group);
  }
  return [...groups.values()].sort((a, b) => a.name.localeCompare(b.name, 'es-MX'));
}
