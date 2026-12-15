// @vitest-environment jsdom
/**
 * Reglas de `transcriptor.css` que jsdom no dibuja pero que sí se pueden
 * leer (F7): el tamaño de toque en el celular de lo que se agregó en la F7
 * y que los pasos de la cola queden encima del área que abre el renglón.
 * Se lee la hoja del disco (Vitest entrega vacío un `.css?raw`), se carga en
 * el CSSOM de jsdom y se buscan sus reglas; no mide píxeles (eso se ve en el
 * navegador a 375 px).
 */
import { readFileSync } from 'node:fs';

import { beforeAll, describe, expect, it } from 'vitest';

// Vitest corre en la carpeta frontend/ (`npm run test`).
const css = readFileSync('src/styles/transcriptor.css', 'utf8');

let rules: CSSRule[];

/** Todas las reglas, con las que van dentro de un `@media` (y su condición). */
function flatten(list: Iterable<CSSRule>, media = ''): { rule: CSSStyleRule; media: string }[] {
  return Array.from(list).flatMap((rule) => {
    if (rule instanceof CSSMediaRule) return flatten(rule.cssRules, rule.conditionText);
    if (rule instanceof CSSStyleRule) return [{ rule, media }];
    return [];
  });
}

function find(selector: string, media = '') {
  return flatten(rules).filter(
    (entry) => entry.media === media && entry.rule.selectorText === selector,
  );
}

beforeAll(() => {
  const style = document.createElement('style');
  style.textContent = css;
  document.head.append(style);
  if (!style.sheet) throw new Error('jsdom no cargó transcriptor.css');
  rules = Array.from(style.sheet.cssRules);
});

describe('transcriptor.css', () => {
  it('en el celular, las menciones miden lo mismo que lo demás que se toca', () => {
    const [entry] = find('.seccion-tactil .tr-mencion', '(max-width: 767px)');
    expect(entry?.rule.style.getPropertyValue('min-height')).toBe('var(--seccion-toque)');
  });

  it('una voz con su nota de «misma voz» se parte en dos renglones a 375 px', () => {
    // Título, apodo, barra, porcentaje y la nota no caben en un renglón del
    // celular: sin esto la leyenda se saldría de la pantalla.
    const [voice] = find('.tr-voz');
    expect(voice?.rule.style.getPropertyValue('flex-wrap')).toBe('wrap');
    const [note] = find('.tr-voz-misma');
    expect(note?.rule.style.getPropertyValue('color')).toBe('var(--hud-muted)');
    // Texto mate, sin caja: ni píldora ni brillo.
    expect(note?.rule.style.getPropertyValue('border-radius')).toBe('');
    expect(note?.rule.style.getPropertyValue('text-shadow')).toBe('');
  });

  it('los pasos de la cola quedan encima del área que abre el renglón', () => {
    // .tr-q-open::after cubre todo el renglón con z-index 0 (como .tr-q-accion).
    const [cover] = find('.tr-q-open::after');
    expect(cover?.rule.style.getPropertyValue('z-index')).toBe('0');
    const [steps] = find('.tr-steps');
    expect(steps?.rule.style.getPropertyValue('position')).toBe('relative');
    expect(Number(steps?.rule.style.getPropertyValue('z-index'))).toBeGreaterThan(0);
  });
});
