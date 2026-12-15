/**
 * Lo que la corrección a mano (F7, parte 2) le pide a la hoja de estilos
 * y jsdom no puede medir (no dibuja): que en un teléfono la confirmación
 * de «Restaurar original» y los botones del renglón bajen de renglón en vez
 * de salirse, que las letras de la ventana «Unir letras» midan 44 px y la
 * nota «Letras unidas a mano» baje de renglón, y que la etiqueta «Corregido
 * a mano» y el rótulo del original no bajen de 10.5 px (la regla D6 de
 * los rótulos).
 *
 * Lee `transcriptor.css` como texto. No prueba cómo se ve: eso se revisa
 * en el navegador a 375 px.
 */
import { readFileSync } from 'node:fs';

import { describe, expect, it } from 'vitest';

// Vitest corre en la carpeta frontend/ y entrega vacío un `.css?raw`: se lee del
// disco, igual que en transcriptor.test.ts.
const css = readFileSync('src/styles/transcriptor.css', 'utf8');

/** Lo que dice el CSS para el teléfono (igual que el resto de la hoja). */
const PHONE = '@media (max-width: 700px)';
/** El tamaño mínimo de un rótulo (D6, la misma regla de .hud-kicker). */
const MIN_LABEL = 'max(0.6rem, 10.5px)';

interface Rule {
  media: string | null;
  selectors: string[];
  body: string;
}

/** Separa por comas que no estén dentro de paréntesis (`:is(a, b)`). */
function splitSelectors(head: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let current = '';
  for (const char of head) {
    if (char === '(') depth += 1;
    if (char === ')') depth -= 1;
    if (char === ',' && depth === 0) {
      parts.push(current);
      current = '';
    } else current += char;
  }
  parts.push(current);
  return parts.map((part) => part.replace(/\s+/g, ' ').trim());
}

/** Las reglas de la hoja, con el `@media` en el que están. */
function parseRules(source: string): Rule[] {
  const rules: Rule[] = [];
  const walk = (chunk: string, media: string | null) => {
    let index = 0;
    for (;;) {
      const open = chunk.indexOf('{', index);
      if (open === -1) return;
      const head = chunk.slice(index, open).split(';').pop()?.trim() ?? '';
      let depth = 1;
      let end = open + 1;
      while (end < chunk.length && depth > 0) {
        if (chunk[end] === '{') depth += 1;
        if (chunk[end] === '}') depth -= 1;
        end += 1;
      }
      const body = chunk.slice(open + 1, end - 1);
      if (head.startsWith('@media')) walk(body, head.replace(/\s+/g, ' '));
      else if (!head.startsWith('@')) rules.push({ media, selectors: splitSelectors(head), body });
      index = end;
    }
  };
  walk(source.replace(/\/\*[\s\S]*?\*\//g, ''), null);
  return rules;
}

const RULES = parseRules(css);

/** El último valor de `property` para `selector` (en `media`, o fuera de todo `@media`). */
function declared(selector: string, property: string, media: string | null = null) {
  let value: string | undefined;
  for (const rule of RULES) {
    if (rule.media !== media || !rule.selectors.includes(selector)) continue;
    for (const declaration of rule.body.split(';')) {
      const colon = declaration.indexOf(':');
      if (declaration.slice(0, colon).trim() === property) {
        value = declaration.slice(colon + 1).trim();
      }
    }
  }
  return value;
}

describe('el lector de la hoja', () => {
  it('encuentra reglas que ya estaban, dentro y fuera del teléfono', () => {
    expect(declared('.tr-seg-cabeza', 'flex-direction', PHONE)).toBe('row');
    expect(declared('.tr-seg-cabeza', 'flex-direction')).toBe('column');
  });
});

describe('en un teléfono', () => {
  it('«¿Restaurar? · Sí, restaurar · Cancelar» baja de renglón en vez de salirse', () => {
    expect(declared('.tr-seg-extras .hud-reveal', 'flex-wrap', PHONE)).toBe('wrap');
  });

  it('el texto de los botones del renglón y del aviso de choque baja de renglón', () => {
    expect(
      declared('.tr-seg :is(.tr-seg-botones, .tr-seg-extras) .hud-btn', 'white-space', PHONE),
    ).toBe('normal');
  });
});

describe('«Unir letras» en un teléfono', () => {
  const TOUCH = '@media (max-width: 767px)';

  it('las letras de la ventana miden 44 px aunque la ventana se dibuje sobre body', () => {
    expect(
      declared('body:has(.seccion-tactil) .mando-modal .tr-hablante', 'min-height', TOUCH),
    ).toBe('var(--seccion-toque)');
  });

  it('la nota «Letras unidas a mano» con «Separar C» baja de renglón', () => {
    expect(declared('.tr-voz-unidas', 'flex-wrap')).toBe('wrap');
  });
});

describe('los rótulos de la corrección', () => {
  it('«Corregido a mano» y «Texto original» no bajan de 10.5 px (D6)', () => {
    expect(declared('.tr-corregido', 'font-size')).toBe(MIN_LABEL);
    expect(declared('.tr-seg .tr-seg-original-kicker', 'font-size')).toBe(MIN_LABEL);
  });
});
