/**
 * El periodo de una carpeta (`ui/casePeriod.ts`): los atajos en días de la
 * Ciudad de México, las fechas a la medida y cómo se dice en palabras.
 */
import { describe, expect, it } from 'vitest';

import type { Track } from '../services/cases';
import {
  ALL_TIME,
  customPeriod,
  isAllTime,
  isTrackFor,
  periodRange,
  periodText,
} from './casePeriod';

const TODAY = '2026-12-04';

describe('el periodo de una carpeta', () => {
  it('«Todo» va sin límites', () => {
    expect(periodRange(ALL_TIME, TODAY)).toEqual({ fromDate: null, toDate: null });
    expect(isAllTime(ALL_TIME)).toBe(true);
  });

  it('«Hoy», «7 días» y «30 días» cuentan hoy y los días de calendario de antes', () => {
    expect(periodRange({ kind: 'today' }, TODAY)).toEqual({ fromDate: TODAY, toDate: TODAY });
    expect(periodRange({ kind: 'week' }, TODAY)).toEqual({
      fromDate: '2026-11-28',
      toDate: TODAY,
    });
    expect(periodRange({ kind: 'month' }, TODAY)).toEqual({
      fromDate: '2026-11-05',
      toDate: TODAY,
    });
    // Cruza de año sin mover ningún día.
    expect(periodRange({ kind: 'week' }, '2027-01-03')).toEqual({
      fromDate: '2026-12-28',
      toDate: '2027-01-03',
    });
  });

  it('a la medida: cada lado puede quedar sin límite; sin ninguno no hay límites', () => {
    expect(periodRange(customPeriod('2026-12-01', '2026-12-03'), TODAY)).toEqual({
      fromDate: '2026-12-01',
      toDate: '2026-12-03',
    });
    expect(periodRange(customPeriod('2026-12-01', null), TODAY)).toEqual({
      fromDate: '2026-12-01',
      toDate: null,
    });
    // Sigue a la medida (los campos se quedan a la vista), sin límites.
    expect(customPeriod(null, null)).toEqual({ kind: 'custom', from: null, to: null });
    expect(periodRange(customPeriod(null, null), TODAY)).toEqual({ fromDate: null, toDate: null });
    expect(isAllTime(customPeriod(null, null))).toBe(true);
    expect(isAllTime(customPeriod(null, '2026-12-03'))).toBe(false);
  });

  it('al revés se acomoda: el servidor no acepta un periodo al revés', () => {
    expect(customPeriod('2026-12-03', '2026-12-01')).toEqual({
      kind: 'custom',
      from: '2026-12-01',
      to: '2026-12-03',
    });
  });

  it('el trayecto cuenta solo si es de ese número y de ese periodo', () => {
    const track: Track = {
      query: '5550000001',
      fromDate: '2026-11-28',
      toDate: TODAY,
      truncated: false,
      points: [],
      located: 0,
      distanceM: 0,
      startedAt: null,
      endedAt: null,
      averageKmh: null,
    };
    const week = { fromDate: '2026-11-28', toDate: TODAY };
    expect(isTrackFor(track, '5550000001', week)).toBe(true);
    // El de antes (otro periodo u otro número) todavía en la caché: no cuenta.
    expect(isTrackFor(track, '5550000001', { fromDate: null, toDate: null })).toBe(false);
    expect(isTrackFor(track, '5550000001', { fromDate: TODAY, toDate: TODAY })).toBe(false);
    expect(isTrackFor(track, '5550000002', week)).toBe(false);
    expect(isTrackFor(undefined, '5550000001', week)).toBe(false);
  });

  it('se dice en palabras para el reporte', () => {
    expect(periodText({ fromDate: '2026-11-28', toDate: TODAY })).toBe(
      'del 28/11/2026 al 04/12/2026',
    );
    expect(periodText({ fromDate: TODAY, toDate: TODAY })).toBe('del 04/12/2026');
    expect(periodText({ fromDate: '2026-12-01', toDate: null })).toBe('desde el 01/12/2026');
    expect(periodText({ fromDate: null, toDate: '2026-12-03' })).toBe('hasta el 03/12/2026');
    expect(periodText({ fromDate: null, toDate: null })).toBeNull();
  });
});
