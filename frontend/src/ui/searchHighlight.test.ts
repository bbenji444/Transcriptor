import { describe, expect, it } from 'vitest';

import { findMatches, plainText } from './searchHighlight';

describe('plainText', () => {
  it('quita acentos y mayúsculas sin cambiar el largo', () => {
    expect(plainText('Policía ÁNGEL')).toBe('policia angel');
  });
});

describe('findMatches', () => {
  it('encuentra sin acentos ni mayúsculas, en posiciones del texto original', () => {
    const text = 'La Policía llegó; la policia se fue.';
    const matches = findMatches(text, 'POLICÍA');
    expect(matches).toEqual([
      [3, 10],
      [21, 28],
    ]);
    expect(matches.map(([start, end]) => text.slice(start, end))).toEqual(['Policía', 'policia']);
  });

  it('no encuentra nada con la búsqueda vacía', () => {
    expect(findMatches('hola', '   ')).toEqual([]);
  });

  it('respeta letras fuera del plano básico (emoji) antes de la coincidencia', () => {
    const text = '👍 extorsión';
    const [match] = findMatches(text, 'extorsion');
    expect(match && text.slice(match[0], match[1])).toBe('extorsión');
  });
});
