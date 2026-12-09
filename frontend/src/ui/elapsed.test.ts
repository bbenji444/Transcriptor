/** El cronómetro de una consulta. */
import { describe, expect, it } from 'vitest';

import { formatElapsed } from './elapsed';

describe('formatElapsed', () => {
  it.each([
    [0, '0:00'],
    [7_400, '0:07'],
    [59_999, '0:59'],
    [60_000, '1:00'],
    [222_000, '3:42'],
    [3_723_000, '1:02:03'],
    [-500, '0:00'],
  ])('%d ms → %s', (ms, text) => {
    expect(formatElapsed(ms)).toBe(text);
  });
});
