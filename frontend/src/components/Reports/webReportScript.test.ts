// @vitest-environment jsdom
/**
 * «Buscar en el texto» del reporte HTML (F5; `web-report.js` del backend):
 * deja solo los renglones que dicen lo que se escribe y lo marca. F7, parte
 * 2: un renglón corregido a mano lleva, escondido para la vista y leído por
 * el lector de pantalla, quién lo corrigió y cuándo; eso no es lo que se
 * dijo y no cuenta en la búsqueda.
 *
 * El script es del backend (va dentro del reporte), pero el único lugar del
 * repositorio que corre JavaScript con un DOM es Vitest: se lee del disco y
 * se corre en jsdom sobre renglones armados como los de `web_report.html.j2`.
 * Los nombres y el texto son inventados.
 */
import { readFileSync } from 'node:fs';

import { cleanup, fireEvent } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

// Vitest corre en la carpeta frontend/ (`npm run test`).
const SCRIPT = readFileSync('../backend/app/adapters/reports/templates/web-report.js', 'utf8');

/** Quién corrigió el renglón 2, como lo escribe `edited_by_text` del backend. */
const EDITED_BY = 'Por Luis Gómez el 09/12/2026 14:30';

/** Un audio del reporte con dos renglones; el segundo, corregido a mano. */
const PAGE = `
  <article data-audio>
    <input type="search" data-search>
    <span class="tr-count" data-count></span>
    <div class="tr-seg" id="audio-1-l0" data-line>
      <span class="tr-seg-time">0:00</span>
      <span class="tr-speaker">Hablante A</span>
      <p>¿Dónde está la mercancía?</p>
    </div>
    <div class="tr-seg" id="audio-1-l1" data-line>
      <span class="tr-seg-time">0:04<span class="tr-corregido" tabindex="0" title="${EDITED_BY}">corregido a mano<span class="tr-corregido-por">. ${EDITED_BY}</span></span></span>
      <span class="tr-speaker">Hablante B</span>
      <p>Sí, lo tenemos en la casa de seguridad</p>
    </div>
  </article>`;

function search(text: string) {
  const input = document.querySelector<HTMLInputElement>('[data-search]');
  if (!input) throw new Error('Falta el buscador.');
  input.value = text;
  fireEvent.input(input);
}

/** Los renglones que quedan a la vista y lo que se marcó en ellos. */
function shown() {
  return Array.from(document.querySelectorAll<HTMLElement>('[data-line]'))
    .filter((line) => !line.hidden)
    .map((line) => ({
      id: line.id,
      hits: Array.from(line.querySelectorAll('.tr-hit')).map((hit) => hit.textContent),
    }));
}

function counter() {
  return document.querySelector('[data-count]')?.textContent;
}

beforeEach(() => {
  document.body.innerHTML = PAGE;
  // jsdom corre el script al agregarlo (Vitest lo crea con runScripts).
  const script = document.createElement('script');
  script.textContent = SCRIPT;
  document.body.append(script);
});

afterEach(() => {
  cleanup();
  document.body.innerHTML = '';
});

describe('«Buscar en el texto» del reporte HTML', () => {
  it('deja el renglón que lo dice y lo marca, también en uno corregido', () => {
    search('casa');
    expect(shown()).toEqual([{ id: 'audio-1-l1', hits: ['casa'] }]);
    expect(counter()).toBe('1 renglón');
  });

  it('quién corrigió un renglón no es lo que se dijo: no cuenta', () => {
    for (const wanted of ['luis', 'Gómez', '09/12', '14:30', 'corregido']) {
      search(wanted);
      expect(shown(), wanted).toEqual([]);
      expect(counter(), wanted).toBe('0 renglones');
    }
  });

  it('cada renglón que queda tiene lo buscado marcado', () => {
    search('la');
    expect(shown()).toEqual([
      { id: 'audio-1-l0', hits: ['la'] },
      { id: 'audio-1-l1', hits: ['la'] },
    ]);
    search('');
    expect(shown().map((line) => line.id)).toEqual(['audio-1-l0', 'audio-1-l1']);
    expect(counter()).toBe('');
  });
});
