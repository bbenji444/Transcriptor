import { describe, expect, it } from 'vitest';

import { formatMexicoCity } from './dates';

describe('fechas en hora de la Ciudad de México', () => {
  it('convierte desde UTC', () => {
    expect(formatMexicoCity('2026-10-17T15:00:48Z')).toBe('17/10/2026, 09:00');
  });

  it('pasa la medianoche de UTC al día anterior', () => {
    expect(formatMexicoCity('2026-11-25T03:30:00Z')).toBe('24/11/2026, 21:30');
  });
});
