/**
 * Resaltar lo que se busca en el texto de un audio (rediseño del
 * 16/12/2026), sin tocar cómo se dibuja cada renglón: con la API de
 * resaltados de CSS (`CSS.highlights` y `::highlight(tr-busqueda)` en
 * transcriptor.css). Si el navegador no la tiene, simplemente no resalta:
 * el filtro de renglones sigue funcionando.
 *
 * La búsqueda no distingue acentos ni mayúsculas: «policia» encuentra
 * «Policía».
 *
 * Lo usa `AudioPlayback`. No hace: no decide qué renglones se ven.
 */

/** El nombre del resaltado (el mismo de `::highlight(...)` en el CSS). */
export const SEARCH_HIGHLIGHT = 'tr-busqueda';

/** Una letra en minúscula y sin acento («Í» → «i»). */
function plainChar(char: string): string {
  return char.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

/** El texto en minúsculas y sin acentos (lo que se compara al buscar). */
export function plainText(text: string): string {
  return Array.from(text, plainChar).join('');
}

/**
 * Dónde aparece `needle` en `text`, sin distinguir acentos ni mayúsculas:
 * pares [inicio, fin) en posiciones del texto original.
 */
export function findMatches(text: string, needle: string): [number, number][] {
  const wanted = plainText(needle.trim());
  if (wanted === '') return [];
  // Cada letra del texto plano recuerda de qué posición del original viene
  // (una letra con acento sigue siendo una sola letra).
  let plain = '';
  const origin: number[] = [];
  let offset = 0;
  for (const char of text) {
    const simple = plainChar(char);
    // Una posición por cada unidad de `simple` (un emoji ocupa dos).
    origin.push(...new Array<number>(simple.length).fill(offset));
    plain += simple;
    offset += char.length;
  }
  origin.push(offset);
  const matches: [number, number][] = [];
  let from = plain.indexOf(wanted);
  while (from !== -1) {
    const to = from + wanted.length;
    matches.push([origin[from] ?? 0, origin[to] ?? offset]);
    from = plain.indexOf(wanted, to);
  }
  return matches;
}

/** Si el navegador sabe resaltar con CSS (Chrome, Edge, Safari 17.2+). */
function canHighlight(): boolean {
  return typeof CSS !== 'undefined' && 'highlights' in CSS && typeof Highlight !== 'undefined';
}

/**
 * Resalta `needle` dentro de `root` (solo en sus textos, no en botones
 * ocultos ni en lo que lee el lector de pantalla aparte), o quita el
 * resaltado si `needle` está vacío.
 */
export function highlightSearch(root: HTMLElement | null, needle: string): void {
  if (!canHighlight()) return;
  CSS.highlights.delete(SEARCH_HIGHLIGHT);
  if (!root || needle.trim() === '') return;
  const ranges: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) =>
      node.parentElement?.closest('p') && !node.parentElement.closest('.sr-only')
        ? NodeFilter.FILTER_ACCEPT
        : NodeFilter.FILTER_REJECT,
  });
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent ?? '';
    for (const [start, end] of findMatches(text, needle)) {
      const range = document.createRange();
      range.setStart(node, start);
      range.setEnd(node, end);
      ranges.push(range);
    }
  }
  if (ranges.length > 0) CSS.highlights.set(SEARCH_HIGHLIGHT, new Highlight(...ranges));
}
