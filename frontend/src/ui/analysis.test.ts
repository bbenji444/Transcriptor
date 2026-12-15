/**
 * Reglas de presentación del análisis (F4): el texto partido para resaltar
 * los hallazgos (sin romperse con datos raros ni con emojis), el nivel en
 * palabras, el medidor, la nota del resumen y cuándo un audio se está
 * volviendo a analizar.
 */
import { describe, expect, it } from 'vitest';

import { type Audio, type Doubt, type Finding, NOT_EDITED, type Segment } from '../services/audios';
import {
  beadStyle,
  findingsBySegment,
  gaugeStyle,
  highlightParts,
  interestChipText,
  interestLabelFor,
  isReanalyzing,
  markTitle,
  spokenText,
  summaryNote,
  topicColor,
  topicStyle,
} from './analysis';

function finding(start: number, end: number, more: Partial<Finding> = {}): Finding {
  return {
    segment: 0,
    start,
    end,
    seconds: 0,
    term: 'el pollo',
    meaning: 'Cocaína',
    topicId: 1,
    topicName: 'Narcotráfico',
    color: 'violet',
    ...more,
  };
}

/** Los pedazos como texto: los resaltados entre corchetes. */
function shown(text: string, findings: Finding[]): string {
  return highlightParts(text, findings)
    .map((part) => (part.finding ? `[${part.text}]` : part.text))
    .join('');
}

describe('highlightParts', () => {
  it('parte el texto por inicio y fin de cada hallazgo, en orden', () => {
    const text = 'Llegó el pollo y la cuota';
    expect(shown(text, [finding(20, 25), finding(6, 14)])).toBe('Llegó [el pollo] y la [cuota]');
  });

  it('juntos, los pedazos dan el texto completo', () => {
    const text = 'el pollo al final';
    const parts = highlightParts(text, [finding(0, 8)]);
    expect(parts.map((part) => part.text).join('')).toBe(text);
    expect(parts[0]?.finding?.term).toBe('el pollo');
    expect(parts[1]).toEqual({ text: ' al final', finding: null });
  });

  it('sin hallazgos queda un solo pedazo suelto, aunque el texto esté vacío', () => {
    expect(highlightParts('Hola', [])).toEqual([{ text: 'Hola', finding: null }]);
    expect(highlightParts('', [])).toEqual([{ text: '', finding: null }]);
  });

  it('si dos se enciman, se queda el que empieza antes (o el más largo)', () => {
    const text = 'el pollo blanco';
    expect(shown(text, [finding(3, 8), finding(0, 8)])).toBe('[el pollo] blanco');
    expect(shown(text, [finding(0, 8), finding(3, 15)])).toBe('[el pollo] blanco');
    expect(shown(text, [finding(0, 5), finding(0, 8)])).toBe('[el pollo] blanco');
  });

  it('lo que se sale del texto se recorta y lo vacío o roto se ignora', () => {
    expect(shown('la cuota', [finding(3, 99)])).toBe('la [cuota]');
    expect(shown('la cuota', [finding(50, 60)])).toBe('la cuota');
    expect(shown('la cuota', [finding(4, 4), finding(6, 2)])).toBe('la cuota');
    expect(shown('la cuota', [finding(Number.NaN, 5)])).toBe('la cuota');
    expect(shown('la cuota', [finding(-3, 2)])).toBe('[la] cuota');
  });

  it('cuenta por letras, no por unidades de UTF-16 (emojis)', () => {
    // El servidor cuenta en puntos de código: «🔥 » son 2, no 3.
    expect(shown('🔥 el pollo', [finding(2, 10)])).toBe('🔥 [el pollo]');
  });
});

describe('highlightParts con palabras dudosas (F7)', () => {
  /** Los pedazos como texto: hallazgos entre corchetes y dudas entre llaves. */
  function marked(text: string, findings: Finding[], doubts: Doubt[]): string {
    return highlightParts(text, findings, doubts)
      .map((part) => {
        const inner = part.doubt ? `{${part.text}}` : part.text;
        return part.finding ? `[${inner}]` : inner;
      })
      .join('');
  }

  const doubt = (start: number, end: number, probability = 0.42): Doubt => ({
    start,
    end,
    probability,
  });

  it('sin hallazgos, subraya solo la palabra dudosa', () => {
    const text = 'Bueno, ¿qué onda, Chuy?';
    const parts = highlightParts(text, [], [doubt(18, 22)]);
    expect(parts.map((part) => part.text)).toEqual(['Bueno, ¿qué onda, ', 'Chuy', '?']);
    expect(parts[1]).toEqual({ text: 'Chuy', finding: null, doubt: doubt(18, 22) });
    expect(parts[0]).not.toHaveProperty('doubt');
  });

  it('una duda dentro de un hallazgo conserva el hallazgo', () => {
    const text = 'Llegó el pollo ayer';
    expect(marked(text, [finding(6, 14)], [doubt(9, 14)])).toBe('Llegó [el ][{pollo}] ayer');
    const parts = highlightParts(text, [finding(6, 14)], [doubt(9, 14)]);
    expect(parts[2]).toMatchObject({ text: 'pollo', finding: { term: 'el pollo' } });
  });

  it('una duda encimada con el borde de un hallazgo queda partida, dentro y fuera', () => {
    const text = 'Llegó el pollo ayer';
    expect(marked(text, [finding(6, 14)], [doubt(12, 19)])).toBe('Llegó [el pol][{lo}]{ ayer}');
    const parts = highlightParts(text, [finding(6, 14)], [doubt(12, 19)]);
    expect(parts.map((part) => part.text).join('')).toBe(text);
    expect(parts.filter((part) => part.doubt).length).toBe(2);
  });

  it('las dudas raras se recortan o se ignoran, y entre ellas no se enciman', () => {
    const text = 'uno dos tres';
    expect(marked(text, [], [doubt(8, 40), doubt(5, 5), doubt(0, 3), doubt(1, 6)])).toBe(
      '{uno} dos {tres}',
    );
  });

  it('cuenta por letras, no por unidades de UTF-16 (emojis)', () => {
    expect(marked('👍 ya llegó', [], [doubt(2, 4)])).toBe('👍 {ya} llegó');
  });

  it('sin dudas, los pedazos son los mismos de antes', () => {
    const text = 'Llegó el pollo';
    expect(highlightParts(text, [finding(6, 14)], [])).toEqual(
      highlightParts(text, [finding(6, 14)]),
    );
  });
});

describe('hallazgos', () => {
  it('se agrupan por renglón', () => {
    const map = findingsBySegment([
      finding(0, 2, { segment: 2 }),
      finding(0, 2, { segment: 0 }),
      finding(3, 5, { segment: 2 }),
    ]);
    expect([...map.keys()]).toEqual([2, 0]);
    expect(map.get(2)).toHaveLength(2);
    expect(map.get(1)).toBeUndefined();
  });

  it('lo que se dijo sale del texto; si no cuadra, la palabra del diccionario', () => {
    const segments: Segment[] = [
      { speaker: 'A', start: 0, end: 2, text: 'Ya llegó del pollo.', doubts: [], ...NOT_EDITED },
    ];
    expect(spokenText(segments, finding(9, 18))).toBe('del pollo');
    expect(spokenText(segments, finding(40, 50))).toBe('el pollo');
    expect(spokenText(segments, finding(0, 2, { segment: 5 }))).toBe('el pollo');
  });

  it('la ayuda dice qué significa y de qué tema es', () => {
    expect(markTitle(finding(0, 1))).toBe('el pollo = Cocaína · Narcotráfico');
    expect(markTitle(finding(0, 1, { meaning: '' }))).toBe('el pollo · Narcotráfico');
  });
});

describe('colores', () => {
  it('cada color del diccionario es uno de la HUD; uno que no conoce, cian', () => {
    expect(topicColor('red')).toBe('var(--hud-rose)');
    expect(topicColor('rosa-mexicano')).toBe('var(--hud-cyan)');
    expect(topicStyle('amber')).toEqual({ '--tema': 'var(--hud-amber)' });
    expect(beadStyle('green')).toEqual({ '--color-3d': 'var(--hud-green)' });
  });
});

describe('nivel de interés', () => {
  it('alto desde 70, medio desde 40, bajo desde 1', () => {
    expect(interestLabelFor(100)).toBe('high');
    expect(interestLabelFor(70)).toBe('high');
    expect(interestLabelFor(69)).toBe('medium');
    expect(interestLabelFor(40)).toBe('medium');
    expect(interestLabelFor(39)).toBe('low');
    expect(interestLabelFor(1)).toBe('low');
    expect(interestLabelFor(0)).toBe('none');
  });

  it('el chip de la lista', () => {
    expect(interestChipText('high', 82)).toBe('Alto · 82');
    expect(interestChipText('none', 0)).toBe('Sin hallazgos');
  });

  it('el medidor llena hasta el nivel, sin salirse de 0 a 100', () => {
    expect(gaugeStyle('high', 82)).toEqual({
      '--gauge-color': 'var(--hud-rose)',
      '--gauge-offset': 18,
    });
    expect(gaugeStyle('high', 140)).toMatchObject({ '--gauge-offset': 0 });
    expect(gaugeStyle('none', -5)).toMatchObject({ '--gauge-offset': 100 });
  });
});

describe('summaryNote', () => {
  // Error de la F4 (A14-1 de la F7): el respaldo se anotaba como hecho por IA.
  it('el resumen de respaldo (la IA no respondió) no se anota como hecho por IA', () => {
    expect(summaryNote('extractivo (sin IA: el motor no respondió)')).toBe(
      'La IA no respondió: es el resumen sin IA (las frases con más hallazgos).',
    );
  });

  it('la nota depende de quién lo hizo', () => {
    expect(summaryNote('extractivo')).toBe('Resumen extractivo: las frases con más hallazgos.');
    expect(summaryNote('claude-haiku')).toBe('Resumen hecho por IA. Revísalo contra el audio.');
    expect(summaryNote('openai/gpt-6-luna')).toBe(
      'Resumen hecho por IA. Revísalo contra el audio.',
    );
    expect(summaryNote('')).toBeNull();
  });
});

describe('isReanalyzing', () => {
  const done = { status: 'done', analysisRequested: false } as Audio;

  it('un audio listo que alguien pidió volver a analizar', () => {
    expect(isReanalyzing({ ...done, analysisRequested: true }, undefined)).toBe(true);
    expect(isReanalyzing(done, 'analyzing')).toBe(true);
    expect(isReanalyzing(done, 'done')).toBe(false);
    expect(isReanalyzing(done, undefined)).toBe(false);
  });

  it('uno que sigue en la cola no se está «volviendo» a analizar', () => {
    expect(isReanalyzing({ ...done, status: 'analyzing' }, 'analyzing')).toBe(false);
    expect(isReanalyzing({ ...done, status: 'queued', analysisRequested: true }, undefined)).toBe(
      false,
    );
  });
});
