/**
 * Las cuentas de «Casos»: la nota y cada cuánto va un seguimiento, el filtro
 * y las compañías de cada número.
 */
import { describe, expect, it } from 'vitest';

import type { CaseSummary } from '../services/cases';
import { carriersOf, filterCases, followGap, followNote, minutesOf } from './cases';

describe('el seguimiento de un número', () => {
  it('lee la hora', () => {
    expect(minutesOf('09:30')).toBe(570);
    expect(minutesOf('24:00')).toBeNull();
    expect(minutesOf('9 am')).toBeNull();
  });

  it('cada cuánto va un seguimiento, leído de sus horas', () => {
    expect(followGap(['09:00', '11:00', '13:00'])).toBe(120);
    expect(followGap(['00:00', '02:00', '22:00'])).toBe(120);
    expect(followGap(['09:00'])).toBeNull();
  });

  it('la nota dice de qué carpeta salió, recortada como en el servidor', () => {
    expect(followNote('Robo en Centro')).toBe('Caso: Robo en Centro');
    expect(followNote('x'.repeat(200))).toBe(`Caso: ${'x'.repeat(74)}`);
    expect(followNote(`${'x'.repeat(73)} y`)).toBe(`Caso: ${'x'.repeat(73)}`);
  });
});

describe('filtro de la lista', () => {
  const base: Omit<CaseSummary, 'id' | 'status'> = {
    name: 'Caso',
    notes: '',
    own: true,
    owner: null,
    ownerName: null,
    createdAt: '2026-12-01T16:00:00Z',
    updatedAt: '2026-12-01T16:00:00Z',
    closedAt: null,
    numbers: [],
  };
  const items: CaseSummary[] = [
    { ...base, id: 1, status: 'open' },
    { ...base, id: 2, status: 'closed' },
  ];

  it('abiertas, cerradas o todas', () => {
    expect(filterCases(items, 'open').map((item) => item.id)).toEqual([1]);
    expect(filterCases(items, 'closed').map((item) => item.id)).toEqual([2]);
    expect(filterCases(items, 'all')).toHaveLength(2);
  });
});

describe('las compañías de un número', () => {
  const at = (source: 'fuente_a' | 'fuente_b') => ({ source });

  it('sin trayecto o sin consultas, ninguna', () => {
    expect(carriersOf(undefined)).toEqual([]);
    expect(carriersOf({ points: [] })).toEqual([]);
  });

  it('cada compañía una vez, Telcel antes que Altán', () => {
    const points = [at('fuente_b'), at('fuente_a'), at('fuente_b')];
    expect(carriersOf({ points })).toEqual(['fuente_a', 'fuente_b']);
    expect(carriersOf({ points: [at('fuente_b')] })).toEqual(['fuente_b']);
  });
});
