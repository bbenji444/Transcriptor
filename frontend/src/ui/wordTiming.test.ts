/**
 * El reparto estimado del tiempo de un renglón entre sus palabras (F8,
 * ADR-0010): siempre cae al final de una palabra, las largas tardan más y
 * la puntuación hace pausa.
 */
import { describe, expect, it } from 'vitest';

import { saidLength } from './wordTiming';

describe('saidLength', () => {
  it('al empezar el renglón ya cuenta la primera palabra', () => {
    expect('Hola buenas tardes'.slice(0, saidLength('Hola buenas tardes', 0))).toBe('Hola');
  });

  it('al terminar el renglón, todo está dicho', () => {
    const text = 'Hola buenas tardes';
    expect(saidLength(text, 1)).toBe(text.length);
    expect(saidLength(text, 7)).toBe(text.length);
  });

  it('nunca corta una palabra a la mitad', () => {
    const text = 'Nos vemos el jueves, en la bodega.';
    const ends = new Set(Array.from(text.matchAll(/\S+/g), (m) => m.index + m[0].length));
    for (let step = 0; step <= 100; step += 1) {
      expect(ends.has(saidLength(text, step / 100))).toBe(true);
    }
  });

  it('nunca retrocede mientras avanza el tiempo', () => {
    const text = 'Sí. Ya quedó lo del encargo, mañana te marco.';
    let previous = 0;
    for (let step = 0; step <= 100; step += 1) {
      const said = saidLength(text, step / 100);
      expect(said).toBeGreaterThanOrEqual(previous);
      previous = said;
    }
  });

  it('una palabra larga tarda más que una corta', () => {
    // «a» pesa 2 y «extraordinariamente» 20: a la mitad sigue en la larga.
    const text = 'a extraordinariamente a';
    expect(text.slice(0, saidLength(text, 0.5))).toBe('a extraordinariamente');
    expect(text.slice(0, saidLength(text, 0.05))).toBe('a');
  });

  it('el punto hace pausa antes de la palabra que sigue', () => {
    // Mismas letras: con punto, «dos» empieza más tarde.
    expect('uno dos'.slice(0, saidLength('uno dos', 0.55))).toBe('uno dos');
    expect('uno. dos'.slice(0, saidLength('uno. dos', 0.55))).toBe('uno.');
  });

  it('un progreso negativo se toma como el inicio', () => {
    expect(saidLength('Bueno ya', -3)).toBe('Bueno'.length);
  });

  it('sin palabras no hay nada dicho', () => {
    expect(saidLength('', 0.5)).toBe(0);
    expect(saidLength('   ', 1)).toBe(0);
  });

  it('cuenta bien los acentos y los signos de apertura', () => {
    const text = '¿Ya está? Sí.';
    expect(text.slice(0, saidLength(text, 0))).toBe('¿Ya');
    expect(saidLength(text, 1)).toBe(text.length);
  });
});
