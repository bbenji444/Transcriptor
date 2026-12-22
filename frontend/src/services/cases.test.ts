/**
 * El cliente de `/cases` (F3, carpetas de audios): la forma de lo que llega
 * y lo que se manda al crear, editar, compartir y borrar.
 *
 * Escrito de nuevo para el transcriptor: el `cases.test.ts` del localizador
 * era de las carpetas de números con trayecto.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiUrl } from '../config/api';
import {
  createCase,
  deleteCase,
  getCase,
  listCases,
  listSharePeople,
  parseCase,
  shareCase,
  updateCase,
} from './cases';
import { ApiError } from './http';

const FOLDER = {
  id: 3,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  name: 'Robo Polanco',
  notes: 'CI-123',
  status: 'open',
  audioCount: 2,
  valuation: { high: 1, medium: 0, low: 1, none: 0, pending: 0 },
  durationSeconds: 120,
  topTopic: null,
  sharedWith: [{ id: 2, displayName: 'Ana' }],
  createdAt: '2026-12-09T18:00:00Z',
  updatedAt: '2026-12-09T19:00:00Z',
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

describe('parseCase', () => {
  it('acepta una carpeta completa', () => {
    expect(parseCase(FOLDER)).toEqual(FOLDER);
  });

  it('sin las cuentas de la F9 las deja en cero', () => {
    const old = { ...FOLDER, valuation: undefined, durationSeconds: undefined };

    expect(parseCase(old)).toEqual({
      ...FOLDER,
      valuation: { high: 0, medium: 0, low: 0, none: 0, pending: 0 },
      durationSeconds: 0,
    });
  });

  it('trae el tema que más sale si lo hay', () => {
    const topTopic = { name: 'Narcotráfico', color: 'violet' };
    expect(parseCase({ ...FOLDER, topTopic }).topTopic).toEqual(topTopic);
    expect(parseCase({ ...FOLDER, topTopic: { name: '' } }).topTopic).toBeNull();
  });

  it('rechaza un estado que no conoce o una persona sin nombre', () => {
    expect(() => parseCase({ ...FOLDER, status: 'archivada' })).toThrow(ApiError);
    expect(() => parseCase({ ...FOLDER, sharedWith: [{ id: 2 }] })).toThrow(ApiError);
  });

  it('sin notas ni dueña quedan vacías', () => {
    expect(parseCase({ ...FOLDER, notes: undefined, ownerName: undefined })).toMatchObject({
      notes: '',
      ownerName: '',
    });
  });
});

describe('llamadas', () => {
  it('lista todas o solo las propias', async () => {
    let spy = reply({ items: [FOLDER] });
    await expect(listCases(false)).resolves.toEqual([FOLDER]);
    expect(sent(spy).url).toBe(apiUrl('cases'));
    spy = reply({ items: [] });
    await listCases(true);
    expect(sent(spy).url).toBe(`${apiUrl('cases')}?mine=true`);
  });

  it('pide una carpeta y las personas para compartir', async () => {
    let spy = reply(FOLDER);
    await getCase(3);
    expect(sent(spy).url).toBe(apiUrl('cases/3'));
    spy = reply({ items: [{ id: 2, displayName: 'Ana' }] });
    await expect(listSharePeople()).resolves.toEqual([{ id: 2, displayName: 'Ana' }]);
    expect(sent(spy).url).toBe(apiUrl('cases/people'));
  });

  it('crea con nombre y notas sin espacios de sobra', async () => {
    const spy = reply(FOLDER, 201);
    await createCase({ name: '  Robo Polanco ', notes: ' CI-123 ' });
    expect(sent(spy)).toEqual({
      url: apiUrl('cases'),
      method: 'POST',
      body: { name: 'Robo Polanco', notes: 'CI-123' },
    });
  });

  it('edita todo junto, con su estado', async () => {
    const spy = reply({ ...FOLDER, status: 'closed' });
    await updateCase(3, { name: 'Robo', notes: '', status: 'closed' });
    expect(sent(spy)).toEqual({
      url: apiUrl('cases/3'),
      method: 'PATCH',
      body: { name: 'Robo', notes: '', status: 'closed' },
    });
  });

  it('comparte con la lista completa, sin repetidos', async () => {
    const spy = reply(FOLDER);
    await shareCase(3, [2, 4, 2]);
    expect(sent(spy)).toEqual({
      url: apiUrl('cases/3/shares'),
      method: 'PUT',
      body: { userIds: [2, 4] },
    });
  });

  it('borra con DELETE', async () => {
    const spy = reply(null, 204);
    await deleteCase(3);
    expect(sent(spy)).toMatchObject({ url: apiUrl('cases/3'), method: 'DELETE' });
  });

  it('muestra el mensaje del servidor tal cual', async () => {
    reply({ error: { code: 'case_forbidden', message: 'Solo su dueña la cambia.' } }, 403);
    await expect(deleteCase(3)).rejects.toMatchObject({
      code: 'case_forbidden',
      message: 'Solo su dueña la cambia.',
    });
  });
});
