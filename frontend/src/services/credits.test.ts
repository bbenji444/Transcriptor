/**
 * El cliente de `/credits` (Benji, 07/12/2026): la forma de lo que llega, lo
 * que se manda y el modo demostración mientras el servidor responda 404.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  decideCreditRequest,
  getMyCredits,
  listCreditRequests,
  listUserCredits,
  parseCreditRequest,
  requestCredits,
  resetCreditsDemo,
  setDemoIdentity,
  setUserCredits,
} from './credits';
import { ApiError } from './http';

const REQUEST = {
  id: 4,
  userId: 9,
  displayName: 'Ana',
  amount: 100,
  note: 'Caso 1',
  status: 'pending',
  createdAt: '2026-12-07T18:00:00Z',
  decidedAt: null,
};

function reply(body: unknown, status = 200) {
  const spy = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    ),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

/** El servidor aún no tiene las rutas de créditos. */
function noRoutes() {
  return reply({ detail: 'Not Found' }, 404);
}

function sent(spy: ReturnType<typeof reply>) {
  const [url, init] = spy.mock.calls[0] ?? [];
  return {
    url: url as string,
    method: init?.method ?? 'GET',
    body: init?.body ? (JSON.parse(init.body as string) as unknown) : undefined,
  };
}

beforeEach(() => {
  resetCreditsDemo();
  setDemoIdentity({ userId: 0, displayName: 'Yo', role: 'user' });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('parseCreditRequest', () => {
  it('acepta una solicitud completa y pone nota vacía si no viene', () => {
    expect(parseCreditRequest({ ...REQUEST, note: undefined })).toEqual({ ...REQUEST, note: '' });
  });

  it('rechaza un estado desconocido o una cantidad negativa', () => {
    expect(() => parseCreditRequest({ ...REQUEST, status: 'paid' })).toThrow(ApiError);
    expect(() => parseCreditRequest({ ...REQUEST, amount: -1 })).toThrow(ApiError);
  });
});

describe('con servidor', () => {
  it('lee mis créditos; «unlimited» los vuelve ilimitados', async () => {
    reply({ balance: 0, unlimited: true, requests: [REQUEST] });
    const mine = await getMyCredits();
    expect(mine).toEqual({ balance: null, requests: [REQUEST], demo: false });
  });

  it('pide créditos con la nota recortada en el cuerpo', async () => {
    const spy = reply(REQUEST, 201);
    await requestCredits(100, '  Caso 1  ');
    expect(sent(spy)).toMatchObject({
      method: 'POST',
      body: { amount: 100, note: 'Caso 1' },
    });
    expect(sent(spy).url).toMatch(/credits\/requests$/);
  });

  it('no manda una cantidad fuera de rango', async () => {
    const spy = reply(REQUEST);
    await expect(requestCredits(0, '')).rejects.toMatchObject({ code: 'invalid_credit_request' });
    expect(spy).not.toHaveBeenCalled();
  });

  it('aprueba y rechaza en su ruta', async () => {
    const spy = reply({ ...REQUEST, status: 'approved' });
    await decideCreditRequest(4, true);
    expect(sent(spy).url).toMatch(/credits\/requests\/4\/approve$/);
    const spy2 = reply({ ...REQUEST, status: 'rejected' });
    await decideCreditRequest(4, false);
    expect(sent(spy2).url).toMatch(/credits\/requests\/4\/reject$/);
  });

  it('asigna un saldo con PUT y no manda uno negativo', async () => {
    const spy = reply({ userId: 9, balance: 30 });
    expect(await setUserCredits(9, 30)).toEqual({ userId: 9, balance: 30 });
    expect(sent(spy)).toMatchObject({ method: 'PUT', body: { balance: 30 } });
    await expect(setUserCredits(9, -1)).rejects.toMatchObject({ code: 'invalid_credit_balance' });
  });

  it('un error que no es 404 no cae en la demostración', async () => {
    reply({ detail: 'Acceso denegado' }, 403);
    await expect(getMyCredits()).rejects.toMatchObject({ status: 403 });
  });
});

describe('modo demostración (404)', () => {
  it('empieza con 25 créditos y una solicitud mía aprobada', async () => {
    noRoutes();
    const mine = await getMyCredits();
    expect(mine.demo).toBe(true);
    expect(mine.balance).toBe(25);
    expect(mine.requests.map((request) => request.status)).toEqual(['approved']);
  });

  it('el superusuario tiene ilimitados', async () => {
    noRoutes();
    setDemoIdentity({ userId: 0, displayName: 'Jefe', role: 'superuser' });
    expect((await getMyCredits()).balance).toBeNull();
  });

  it('pedir deja la solicitud pendiente; aprobarla suma los créditos', async () => {
    noRoutes();
    const asked = await requestCredits(50, 'Caso 2');
    expect(asked.status).toBe('pending');
    const all = await listCreditRequests();
    expect(all.filter((request) => request.status === 'pending')).toHaveLength(2);
    expect(all[0]?.status).toBe('pending');

    await decideCreditRequest(asked.id, true);
    expect((await getMyCredits()).balance).toBe(75);
    await expect(decideCreditRequest(asked.id, false)).rejects.toMatchObject({
      code: 'credit_request_closed',
    });
  });

  it('rechazar no suma nada', async () => {
    noRoutes();
    const asked = await requestCredits(50, '');
    await decideCreditRequest(asked.id, false);
    expect((await getMyCredits()).balance).toBe(25);
  });

  it('los saldos de cada persona: 0 para las nuevas e ilimitados para superusuarios', async () => {
    noRoutes();
    const people = [
      { id: 0, role: 'user' as const },
      { id: 5, role: 'user' as const },
      { id: 6, role: 'superuser' as const },
    ];
    expect(await listUserCredits(people)).toEqual([
      { userId: 0, balance: 25 },
      { userId: 5, balance: 0 },
      { userId: 6, balance: null },
    ]);
    await setUserCredits(5, 40);
    expect((await listUserCredits(people))[1]).toEqual({ userId: 5, balance: 40 });
  });
});
