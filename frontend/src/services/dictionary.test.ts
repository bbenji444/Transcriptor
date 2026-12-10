/**
 * El cliente de `/dictionary` (F4): la forma de lo que llega, lo que se
 * manda al crear, cambiar, borrar y pasar al equipo, y a qué campo va cada
 * error (`fieldOf`).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiUrl } from '../config/api';
import {
  addKeyword,
  createTopic,
  deleteKeyword,
  deleteTopic,
  fieldOf,
  getDictionary,
  parseDictionary,
  parseKeyword,
  shareKeyword,
  TOPIC_COLORS,
  updateKeyword,
  updateTopic,
} from './dictionary';
import { ApiError } from './http';

const KEYWORD = {
  id: 16,
  topicId: 2,
  term: 'el paquete',
  meaning: 'Persona secuestrada',
  kind: 'code',
  shared: true,
  mine: false,
  canEdit: true,
  canShare: false,
  createdByName: 'Sistema',
  createdAt: '2026-12-09T17:56:08-06:00',
};

const TOPIC = {
  id: 2,
  name: 'Extorsión y secuestro',
  color: 'amber',
  shared: true,
  mine: false,
  ownerName: '',
  canEdit: true,
  keywords: [KEYWORD],
};

function reply(body: unknown, status = 200) {
  const spy = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      status === 204
        ? new Response(null, { status })
        : new Response(JSON.stringify(body), {
            status,
            headers: { 'Content-Type': 'application/json' },
          }),
    ),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

function sent(spy: ReturnType<typeof reply>) {
  const [url, init] = spy.mock.calls[0] ?? [];
  return {
    url: url as string,
    method: init?.method ?? 'GET',
    body: init?.body ? (JSON.parse(init.body as string) as unknown) : undefined,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('forma', () => {
  it('acepta el diccionario completo', () => {
    expect(
      parseDictionary({ items: [TOPIC], colors: ['violet', 'amber'], canEditShared: true }),
    ).toEqual({ topics: [TOPIC], colors: ['violet', 'amber'], canEditShared: true });
  });

  it('sin colores usa los de siempre; lo que no viene queda apagado', () => {
    const dictionary = parseDictionary({ items: [] });
    expect(dictionary).toEqual({ topics: [], colors: [...TOPIC_COLORS], canEditShared: false });
  });

  it('rechaza una palabra con un tipo que no conoce o sin fecha', () => {
    expect(() => parseKeyword({ ...KEYWORD, kind: 'apodo' })).toThrow(ApiError);
    expect(() => parseKeyword({ ...KEYWORD, createdAt: null })).toThrow(ApiError);
    expect(() => parseDictionary({ items: [{ ...TOPIC, keywords: null }] })).toThrow(ApiError);
    expect(() => parseDictionary({})).toThrow(ApiError);
  });

  it('lo que no viene de una palabra queda vacío', () => {
    expect(
      parseKeyword({ ...KEYWORD, meaning: undefined, createdByName: undefined, canEdit: 1 }),
    ).toMatchObject({ meaning: '', createdByName: '', canEdit: false });
  });
});

describe('llamadas', () => {
  it('pide el diccionario', async () => {
    const spy = reply({ items: [TOPIC], colors: TOPIC_COLORS, canEditShared: false });
    await expect(getDictionary()).resolves.toMatchObject({ topics: [TOPIC] });
    expect(sent(spy)).toMatchObject({ url: apiUrl('dictionary'), method: 'GET' });
  });

  it('crea un tema con su nombre, color y si es del equipo', async () => {
    const spy = reply({ ...TOPIC, id: 9, keywords: [] }, 201);
    await createTopic({ name: 'Robo', color: 'green' }, true);
    expect(sent(spy)).toEqual({
      url: apiUrl('dictionary/topics'),
      method: 'POST',
      body: { name: 'Robo', color: 'green', shared: true },
    });
  });

  it('al editar un tema solo manda nombre y color', async () => {
    const spy = reply(TOPIC);
    await updateTopic(2, { name: 'Extorsión', color: 'red' });
    expect(sent(spy)).toEqual({
      url: apiUrl('dictionary/topics/2'),
      method: 'PATCH',
      body: { name: 'Extorsión', color: 'red' },
    });
  });

  it('agrega, cambia y pasa al equipo una palabra', async () => {
    let spy = reply(KEYWORD, 201);
    await addKeyword(2, { term: 'la nieve', meaning: 'Cocaína', kind: 'code' }, false);
    expect(sent(spy)).toEqual({
      url: apiUrl('dictionary/topics/2/keywords'),
      method: 'POST',
      body: { term: 'la nieve', meaning: 'Cocaína', kind: 'code', shared: false },
    });
    spy = reply(KEYWORD);
    await updateKeyword(16, { term: 'el paquete', meaning: '', kind: 'phrase' });
    expect(sent(spy)).toEqual({
      url: apiUrl('dictionary/keywords/16'),
      method: 'PATCH',
      body: { term: 'el paquete', meaning: '', kind: 'phrase' },
    });
    spy = reply({ ...KEYWORD, shared: true });
    await shareKeyword(16);
    expect(sent(spy)).toMatchObject({
      url: apiUrl('dictionary/keywords/16/share'),
      method: 'POST',
    });
  });

  it('borra temas y palabras con DELETE', async () => {
    let spy = reply(null, 204);
    await deleteTopic(2);
    expect(sent(spy)).toMatchObject({ url: apiUrl('dictionary/topics/2'), method: 'DELETE' });
    spy = reply(null, 204);
    await deleteKeyword(16);
    expect(sent(spy)).toMatchObject({ url: apiUrl('dictionary/keywords/16'), method: 'DELETE' });
  });
});

describe('fieldOf', () => {
  it('«ya existe» va en la palabra o en el nombre del tema', async () => {
    reply({ error: { code: 'keyword_taken', message: 'Esa palabra ya está en el tema.' } }, 409);
    const taken = await addKeyword(2, { term: 'x', meaning: '', kind: 'word' }, false).catch(
      (error: unknown) => error,
    );
    expect(fieldOf(taken)).toBe('term');
    expect((taken as ApiError).message).toBe('Esa palabra ya está en el tema.');
    reply({ error: { code: 'topic_name_taken', message: 'Ya hay un tema así.' } }, 409);
    const name = await createTopic({ name: 'x', color: 'cyan' }, false).catch(
      (error: unknown) => error,
    );
    expect(fieldOf(name)).toBe('name');
  });

  it('un 422 dice su campo; lo demás no va a ningún campo', async () => {
    reply(
      {
        error: {
          code: 'invalid_dictionary',
          message: 'El significado es muy largo.',
          details: { field: 'meaning' },
        },
      },
      422,
    );
    const invalid = await addKeyword(2, { term: 'x', meaning: 'y', kind: 'word' }, false).catch(
      (error: unknown) => error,
    );
    expect(fieldOf(invalid)).toBe('meaning');
    reply({ error: { code: 'dictionary_forbidden', message: 'No puedes.' } }, 403);
    const forbidden = await deleteKeyword(16).catch((error: unknown) => error);
    expect(fieldOf(forbidden)).toBeNull();
    expect(fieldOf(new Error('sin red'))).toBeNull();
  });
});
