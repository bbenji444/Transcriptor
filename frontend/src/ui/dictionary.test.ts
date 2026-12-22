/**
 * Reglas de presentación del «Diccionario» (F4): los grupos de temas, el
 * tema elegido, el filtro de palabras, a qué tema se le agrega y quién
 * agregó cada palabra.
 */
import { describe, expect, it } from 'vitest';

import type { Dictionary, Keyword, Topic } from '../services/dictionary';
import {
  addedByText,
  canAddShared,
  canAddTo,
  colorName,
  filterKeywords,
  foldTerm,
  KIND_OPTIONS,
  parsePasted,
  PASTE_MAX_LINES,
  pickTopic,
  searchKeywords,
  topicGroups,
  topicKind,
  usageIndex,
  usageOf,
} from './dictionary';

function keyword(id: number, more: Partial<Keyword> = {}): Keyword {
  return {
    id,
    topicId: 1,
    term: `palabra ${String(id)}`,
    meaning: '',
    kind: 'word',
    shared: true,
    mine: false,
    canEdit: false,
    canShare: false,
    createdByName: 'Sistema',
    createdAt: '2026-12-09T18:00:00Z',
    ...more,
  };
}

function topic(id: number, more: Partial<Topic> = {}): Topic {
  return {
    id,
    name: `Tema ${String(id)}`,
    color: 'cyan',
    shared: true,
    mine: false,
    ownerName: '',
    canEdit: false,
    keywords: [],
    ...more,
  };
}

const TEAM = topic(1, { name: 'Narcotráfico' });
const MINE = topic(2, { shared: false, mine: true, canEdit: true });
const OTHERS = topic(3, { shared: false, ownerName: 'Ana' });

describe('temas', () => {
  it('se reparten en del equipo, míos y de otras personas', () => {
    expect(topicGroups([OTHERS, MINE, TEAM])).toEqual({
      shared: [TEAM],
      mine: [MINE],
      others: [OTHERS],
    });
  });

  it('el elegido si sigue ahí; si no, el primero como se ve', () => {
    expect(pickTopic([TEAM, MINE], 2)).toBe(MINE);
    expect(pickTopic([MINE, TEAM], null)).toBe(TEAM);
    expect(pickTopic([OTHERS, MINE], 99)).toBe(MINE);
    expect(pickTopic([], null)).toBeNull();
  });

  it('dice qué es cada tema', () => {
    expect(topicKind(TEAM)).toBe('Tema del equipo');
    expect(topicKind(MINE)).toBe('Tema personal');
    expect(topicKind(OTHERS)).toBe('Tema personal de Ana');
  });
});

describe('agregar', () => {
  const user: Dictionary = { topics: [], colors: [], canEditShared: false };
  const superuser: Dictionary = { ...user, canEditShared: true };

  it('a un tema del equipo o a uno propio; al de otra persona, no', () => {
    expect(canAddTo(TEAM)).toBe(true);
    expect(canAddTo(MINE)).toBe(true);
    expect(canAddTo(OTHERS)).toBe(false);
  });

  it('«Para todo el equipo» solo a un superusuario y en un tema del equipo', () => {
    expect(canAddShared(superuser, TEAM)).toBe(true);
    expect(canAddShared(superuser, MINE)).toBe(false);
    expect(canAddShared(user, TEAM)).toBe(false);
  });

  it('los tipos van con la clave primero', () => {
    expect(KIND_OPTIONS.map((option) => option.label)).toEqual(['Clave', 'Palabra', 'Frase']);
  });
});

describe('palabras', () => {
  const words = [keyword(1), keyword(2, { shared: false, mine: true }), keyword(3)];

  it('el filtro separa las del equipo de las personales', () => {
    expect(filterKeywords(words, 'all')).toHaveLength(3);
    expect(filterKeywords(words, 'shared').map((word) => word.id)).toEqual([1, 3]);
    expect(filterKeywords(words, 'personal').map((word) => word.id)).toEqual([2]);
  });

  it('quién la agregó: «Sistema» o el nombre con la fecha', () => {
    expect(addedByText(keyword(1))).toBe('Sistema');
    expect(addedByText(keyword(1, { createdByName: '' }))).toBe('Sistema');
    expect(addedByText(keyword(1, { createdByName: 'Benji' }))).toBe('Benji · 09/12/2026');
  });
});

it('el nombre de cada color; uno que no conoce, tal cual', () => {
  expect(colorName('amber')).toBe('Ámbar');
  expect(colorName('fucsia')).toBe('fucsia');
});

describe('F9: uso, búsqueda y lista pegada', () => {
  const entry = (id: number, term: string, meaning = ''): Keyword => ({
    id,
    topicId: 7,
    term,
    meaning,
    kind: 'code',
    shared: true,
    mine: false,
    canEdit: false,
    canShare: false,
    createdByName: 'Sistema',
    createdAt: '2026-12-09T18:00:00Z',
  });
  const pollo = entry(1, 'el pollo', 'Cocaína');
  const cuota = entry(2, 'la cuota', 'Pago de extorsión');

  it('compara sin mayúsculas, acentos ni signos', () => {
    expect(foldTerm('  ¡La TÍA! ')).toBe('la tia');
  });

  it('dice en cuántos audios salió cada palabra de su tema', () => {
    const index = usageIndex([
      { topicId: 7, term: 'el pollo', audios: 3 },
      { topicId: 8, term: 'la cuota', audios: 5 },
    ]);

    expect([usageOf(index, pollo), usageOf(index, cuota)]).toEqual([3, 0]);
  });

  it('busca en la palabra y en su significado', () => {
    expect(searchKeywords([pollo, cuota], 'EXTORSION')).toEqual([cuota]);
    expect(searchKeywords([pollo, cuota], 'póllo')).toEqual([pollo]);
    expect(searchKeywords([pollo, cuota], '  ')).toEqual([pollo, cuota]);
  });

  it('lee una lista pegada con y sin significado', () => {
    const text = 'los verdes = dólares\n\nderecho de piso\nperico: cocaína\nfierro - arma\nplomo';

    expect(parsePasted(text, []).drafts).toEqual([
      { term: 'los verdes', meaning: 'dólares', kind: 'code' },
      { term: 'derecho de piso', meaning: '', kind: 'phrase' },
      { term: 'perico', meaning: 'cocaína', kind: 'code' },
      { term: 'fierro', meaning: 'arma', kind: 'code' },
      { term: 'plomo', meaning: '', kind: 'word' },
    ]);
  });

  it('salta las repetidas, las muy largas y lo que pasa del tope', () => {
    const long = 'a'.repeat(81);
    const many = Array.from({ length: PASTE_MAX_LINES + 3 }, (_, n) => `clave ${String(n)}`);
    const list = parsePasted(['El Pollo', 'plomo', 'PLOMO', long].join('\n'), [pollo]);

    expect(list.drafts.map((draft) => draft.term)).toEqual(['plomo']);
    expect([list.repeated, list.tooLong, list.extra]).toEqual([['El Pollo', 'PLOMO'], [long], 0]);
    expect(parsePasted(many.join('\n'), []).extra).toBe(3);
    expect(parsePasted(many.join('\n'), []).drafts).toHaveLength(PASTE_MAX_LINES);
  });
});
