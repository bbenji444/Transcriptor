// @vitest-environment jsdom
/**
 * Reglas de `transcriptor.css` que jsdom no dibuja pero que sí se pueden
 * leer (F7): el tamaño de toque en el celular de lo que se agregó en la F7
 * (también los controles de la corrección a mano, parte 2), que la nota de
 * «misma voz» de un hablante parta su renglón y que los pasos de la cola
 * queden encima del área que abre el renglón.
 * Se lee la hoja del disco (Vitest entrega vacío un `.css?raw`), se carga en
 * el CSSOM de jsdom y se buscan sus reglas; no mide píxeles (eso se ve en el
 * navegador a 375 px).
 */
import { readFileSync } from 'node:fs';

import { beforeAll, describe, expect, it } from 'vitest';

// Vitest corre en la carpeta frontend/ (`npm run test`).
const css = readFileSync('src/styles/transcriptor.css', 'utf8');

/** El corte del celular de secciones-celular.css (donde `--seccion-toque` vale 44 px). */
const PHONE = '(max-width: 767px)';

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
    const [entry] = find('.seccion-tactil .tr-mencion', PHONE);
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

  it('en el celular, el lápiz de la corrección mide 44 px y el texto no queda debajo', () => {
    const [pencil] = find('.seccion-tactil .tr-seg-lapiz', PHONE);
    expect(pencil?.rule.style.getPropertyValue('width')).toBe('var(--seccion-toque)');
    expect(pencil?.rule.style.getPropertyValue('height')).toBe('var(--seccion-toque)');
    // El renglón deja lugar al lápiz y a «Unir con el siguiente» (F8), con 6 px
    // de cada lado, salvo mientras se edita.
    const [row] = find('.seccion-tactil .tr-seg--corregible:not(.tr-seg--editando)', PHONE);
    expect(row?.rule.style.getPropertyValue('padding-right')).toBe(
      'calc(var(--seccion-toque) * 2 + 18px)',
    );
    const [join] = find('.seccion-tactil .tr-seg-lapiz.tr-seg-unir', PHONE);
    expect(join?.rule.style.getPropertyValue('right')).toBe('calc(var(--seccion-toque) + 12px)');
  });

  it('en el celular, los hablantes, «Ver original» y «Corregido a mano» miden 44 px', () => {
    const [entry] = find('.seccion-tactil :is(.tr-hablante, .tr-seg-enlace, .tr-corregido)', PHONE);
    expect(entry?.rule.style.getPropertyValue('min-height')).toBe('var(--seccion-toque)');
    expect(entry?.rule.style.getPropertyValue('display')).toBe('inline-flex');
    expect(entry?.rule.style.getPropertyValue('align-items')).toBe('center');
  });

  it('en el celular, «Deshacer» y la «×» del aviso de «Unir letras» miden 44 px', () => {
    // El aviso se dibuja sobre body, fuera de .seccion-tactil: lleva su clase.
    const [button] = find('.tr-aviso-deshacer .hud-btn', PHONE);
    expect(button?.rule.style.getPropertyValue('min-height')).toBe('var(--seccion-toque)');
    const [close] = find('.tr-aviso-deshacer .hud-icon-btn', PHONE);
    expect(close?.rule.style.getPropertyValue('width')).toBe('var(--seccion-toque)');
    expect(close?.rule.style.getPropertyValue('height')).toBe('var(--seccion-toque)');
  });

  it('la tubería de pasos de la cola queda encima del área que abre el renglón', () => {
    // .tr-q-open::after cubre todo el renglón con z-index 0 (como .tr-q-accion).
    const [cover] = find('.tr-q-open::after');
    expect(cover?.rule.style.getPropertyValue('z-index')).toBe('0');
    const [steps] = find('.tr-pipe');
    expect(steps?.rule.style.getPropertyValue('position')).toBe('relative');
    expect(Number(steps?.rule.style.getPropertyValue('z-index'))).toBeGreaterThan(0);
  });
});
