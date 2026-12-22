/**
 * Pruebas de `ui/cases.ts`: con quién se comparte una carpeta o de quién es
 * y, desde la F9, su espectro, cuánto duran sus audios y las iniciales.
 *
 * Escritas de nuevo para el transcriptor (las del localizador eran de las
 * carpetas de números con trayecto).
 */
import { describe, expect, it } from 'vitest';

import { SPECTRUM_MAX_BARS, initials, listenTime, sharingText, spectrum } from './cases';

describe('sharingText', () => {
  it('dice de quién es una carpeta que me comparten', () => {
    expect(sharingText({ mine: false, ownerName: 'Ana López', sharedWith: [] })).toBe(
      'De Ana López',
    );
  });

  it('dice que una carpeta propia no se comparte', () => {
    expect(sharingText({ mine: true, ownerName: 'Benjamin', sharedWith: [] })).toBe(
      'No se comparte con nadie.',
    );
  });

  it('junta los nombres con «y»', () => {
    const sharedWith = [
      { id: 2, displayName: 'Ana' },
      { id: 3, displayName: 'Pepe' },
      { id: 4, displayName: 'Luis' },
    ];
    expect(sharingText({ mine: true, ownerName: 'Benjamin', sharedWith })).toBe(
      'Compartida con Ana, Pepe y Luis',
    );
  });
});

describe('spectrum', () => {
  const valuation = { high: 2, medium: 1, low: 0, none: 3, pending: 1 };

  it('da una barra por audio, de su valoración, con altura de 0 a 1', () => {
    const bars = spectrum({ id: 3, valuation });

    expect(bars).toHaveLength(7);
    const count = (level: string) => bars.filter((bar) => bar.level === level).length;
    expect([count('high'), count('medium'), count('low'), count('none'), count('pending')]).toEqual(
      [2, 1, 0, 3, 1],
    );
    expect(bars.every((bar) => bar.height > 0 && bar.height <= 1)).toBe(true);
  });

  it('sale igual cada vez para la misma carpeta', () => {
    expect(spectrum({ id: 3, valuation })).toEqual(spectrum({ id: 3, valuation }));
  });

  it('con muchos audios no pasa del tope y ninguna valoración se pierde', () => {
    const many = { high: 1, medium: 200, low: 0, none: 0, pending: 0 };
    const bars = spectrum({ id: 9, valuation: many });

    // El redondeo puede dejar una barra de más por valoración que se conserva.
    expect(bars.length).toBeLessThanOrEqual(SPECTRUM_MAX_BARS + 1);
    expect(bars.some((bar) => bar.level === 'high')).toBe(true);
  });

  it('una carpeta sin audios no tiene barras', () => {
    const none = { high: 0, medium: 0, low: 0, none: 0, pending: 0 };
    expect(spectrum({ id: 1, valuation: none })).toEqual([]);
  });
});

describe('listenTime', () => {
  it('lo dice en segundos, minutos u horas', () => {
    expect(listenTime(0)).toBe('Sin audios');
    expect(listenTime(45)).toBe('45 s');
    expect(listenTime(730)).toBe('12 min');
    expect(listenTime(7080)).toBe('1 h 58 min');
    expect(listenTime(7200)).toBe('2 h');
  });
});

describe('initials', () => {
  it('toma la primera letra del nombre y del último apellido', () => {
    expect(initials('Ana Robles')).toBe('AR');
    expect(initials('  luis   mena  torres ')).toBe('LT');
    expect(initials('Benjamin')).toBe('B');
    expect(initials('')).toBe('');
  });
});
