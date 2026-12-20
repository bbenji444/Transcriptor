/**
 * La inclinación de las tarjetas hacia el ratón (F8, «Cabina»).
 */
import { describe, expect, it } from 'vitest';

import { TILT_MAX_DEGREES, tiltOf } from './tilt';

const RECT = { left: 100, top: 50, width: 200, height: 100 };

describe('tiltOf', () => {
  it('en el centro no gira y la luz queda al centro', () => {
    expect(tiltOf(RECT, 200, 100)).toEqual({
      mx: '50.0%',
      my: '50.0%',
      rx: '0.00deg',
      ry: '0.00deg',
    });
  });

  it('en la esquina de arriba a la derecha gira al tope hacia ella', () => {
    const tilt = tiltOf(RECT, 300, 50);
    expect(tilt.mx).toBe('100.0%');
    expect(tilt.my).toBe('0.0%');
    expect(tilt.rx).toBe(`${TILT_MAX_DEGREES.toFixed(2)}deg`);
    expect(tilt.ry).toBe(`${TILT_MAX_DEGREES.toFixed(2)}deg`);
  });

  it('fuera de la tarjeta no pasa del tope', () => {
    const tilt = tiltOf(RECT, -500, 900);
    expect(tilt.mx).toBe('0.0%');
    expect(tilt.my).toBe('100.0%');
    expect(tilt.ry).toBe(`${(-TILT_MAX_DEGREES).toFixed(2)}deg`);
  });

  it('una caja sin tamaño no divide entre cero', () => {
    expect(tiltOf({ left: 0, top: 0, width: 0, height: 0 }, 10, 10).rx).toBe('0.00deg');
  });
});
