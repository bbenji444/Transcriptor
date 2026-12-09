/**
 * El periodo de una carpeta (Benji, 04/12/2026): de qué días se ven las
 * consultas de cada número en el mapa, en la lista de números y en el
 * reporte.
 *
 * - Atajos: «Hoy», «7 días», «30 días» y «Todo» (de entrada).
 * - A la medida («Fechas»): «Del [fecha] al [fecha]»; cualquiera de los dos
 *   puede quedar vacío (sin límite de ese lado). Con los dos vacíos no hay
 *   límite, como «Todo», pero los campos siguen a la vista.
 *
 * Los días son de calendario de la Ciudad de México (`todayInMexico`):
 * «7 días» es hoy y los seis anteriores. Al servidor van `fromDate` y
 * `toDate` (`AAAA-MM-DD` o `null`), los dos inclusive.
 *
 * Lo usan `store/cases.ts` (el periodo de cada carpeta), `CasePeriodFilter`,
 * el reproductor, la lista de números y «Generar reporte». No hace: no pide
 * nada a la API ni guarda el periodo.
 */
import type { Track, TrackPeriod } from '../services/cases';
import { addDays, shortDate, todayInMexico } from './calendar';

/** Los atajos, en el orden en que se ven. */
export type PeriodPreset = 'today' | 'week' | 'month' | 'all';

/** El periodo elegido: un atajo o unas fechas a la medida. */
export type CasePeriod =
  { kind: PeriodPreset } | { kind: 'custom'; from: string | null; to: string | null };

/** De entrada, todo el historial del número. */
export const ALL_TIME: CasePeriod = { kind: 'all' };

/** Cuántos días de calendario abarca cada atajo con fechas (contando hoy). */
export const PRESET_DAYS: Readonly<Record<Exclude<PeriodPreset, 'all'>, number>> = {
  today: 1,
  week: 7,
  month: 30,
};

/** Sin límite de ningún lado: lo que manda «Todo». */
const NO_LIMITS: TrackPeriod = { fromDate: null, toDate: null };

/**
 * De qué día a qué día va un periodo, como lo pide el servidor.
 *
 * @param today Hoy en la Ciudad de México (`AAAA-MM-DD`); se pasa en las pruebas.
 * @example periodRange({ kind: 'week' }, '2026-12-04') // { fromDate: '2026-11-28', toDate: '2026-12-04' }
 */
export function periodRange(period: CasePeriod, today: string = todayInMexico()): TrackPeriod {
  switch (period.kind) {
    case 'all':
      return NO_LIMITS;
    case 'custom':
      return { fromDate: period.from, toDate: period.to };
    default:
      return { fromDate: addDays(today, 1 - PRESET_DAYS[period.kind]), toDate: today };
  }
}

/**
 * Un periodo a la medida con estas fechas (`null`, sin límite de ese lado).
 * Si quedan al revés (la primera después de la segunda), se acomodan: el
 * servidor no acepta un periodo al revés.
 */
export function customPeriod(from: string | null, to: string | null): CasePeriod {
  if (from !== null && to !== null && from > to) return { kind: 'custom', from: to, to: from };
  return { kind: 'custom', from, to };
}

/** Si el periodo no tiene límites: «Todo», o «Fechas» con los dos campos vacíos. */
export function isAllTime(period: CasePeriod): boolean {
  const { fromDate, toDate } = periodRange(period);
  return fromDate === null && toDate === null;
}

/**
 * Si el trayecto que hay es el de este número en este periodo. Mientras llega
 * el de otro periodo, la caché sigue dando el anterior (`keepPreviousData`):
 * ese no cuenta para las cifras de la lista ni para «No hay consultas».
 *
 * @example isTrackFor(track, '5550000001', { fromDate: null, toDate: null })
 */
export function isTrackFor(
  track: Track | undefined,
  query: string,
  range: TrackPeriod,
): track is Track {
  return (
    track?.query === query && track.fromDate === range.fromDate && track.toDate === range.toDate
  );
}

/**
 * El periodo dicho en palabras, para el reporte y los avisos: «del
 * 28/11/2026 al 04/12/2026», «desde el 01/12/2026», «hasta el 03/12/2026»
 * o `null` si es «Todo».
 */
export function periodText(range: TrackPeriod): string | null {
  const { fromDate, toDate } = range;
  if (fromDate !== null && toDate !== null) {
    return fromDate === toDate
      ? `del ${shortDate(fromDate)}`
      : `del ${shortDate(fromDate)} al ${shortDate(toDate)}`;
  }
  if (fromDate !== null) return `desde el ${shortDate(fromDate)}`;
  if (toDate !== null) return `hasta el ${shortDate(toDate)}`;
  return null;
}
