/**
 * El cliente de `/cases` (F7): la forma de lo que llega, lo que se manda (el
 * número siempre en el cuerpo, nunca en la URL) y los errores por campo.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  addCaseNumber,
  caseFieldErrors,
  createCase,
  deleteCase,
  fetchTrack,
  followNumber,
  getCaseView,
  listCases,
  parseCase,
  parseCaseView,
  parseTrack,
  removeCaseNumber,
  renameCaseNumber,
  saveCaseView,
  searchHistoryNumbers,
  updateCase,
} from './cases';
import { ApiError } from './http';

const NUMBER = '5550000001';

const SUMMARY = {
  id: 3,
  name: 'Robo en Centro',
  notes: 'Notas',
  status: 'open',
  own: true,
  owner: null,
  ownerName: null,
  createdAt: '2026-12-01T16:00:00Z',
  updatedAt: '2026-12-01T16:00:00Z',
  closedAt: null,
  numbers: [NUMBER],
};

const DETAIL = {
  ...SUMMARY,
  entries: [
    {
      query: NUMBER,
      label: 'Sospechoso',
      addedAt: '2026-12-01T16:00:00Z',
      geos: 2,
      firstAt: '2026-11-30T15:00:00Z',
      lastAt: '2026-12-01T17:00:00Z',
      follow: {
        automaticLookupId: 9,
        times: ['09:00', '10:00'],
        endsOn: '2026-12-07',
        isActive: true,
      },
    },
  ],
};

// Puntos ficticios alrededor del Zócalo (no son datos de nadie).
const POINT = {
  lookupId: 40,
  at: '2026-12-01T16:10:00Z',
  source: 'fuente_a',
  status: 'found',
  lat: 19.4326,
  lng: -99.1332,
  radiusM: 900,
  cellId: '2001',
  automatic: false,
};

const TRACK = {
  query: NUMBER,
  fromDate: null,
  toDate: null,
  truncated: false,
  points: [POINT, { ...POINT, lookupId: 41, lat: null, lng: null, status: 'not_found' }],
  located: 1,
  distanceM: 0,
  startedAt: '2026-12-01T16:10:00Z',
  endedAt: '2026-12-01T16:10:00Z',
  averageKmh: null,
};

const AUTOMATIC = {
  id: 9,
  query: NUMBER,
  source: 'fuente_a',
  note: 'Caso: Robo en Centro',
  times: ['09:00', '10:00'],
  days: [],
  endsOn: '2026-12-07',
  notifyEmail: false,
  isActive: true,
  expired: false,
  runsPerDay: 2,
  totalRuns: 12,
  upcoming: [],
  lastRun: null,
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
    method: init?.method,
    body: init?.body ? (JSON.parse(init.body as string) as unknown) : undefined,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('forma de la respuesta', () => {
  it('lee una carpeta con sus números y su seguimiento', () => {
    const item = parseCase(DETAIL);
    expect(item.entries[0]?.follow?.times).toEqual(['09:00', '10:00']);
    // Cuántas geolocalizaciones tiene, de todo su historial, y la primera y la última.
    expect(item.entries[0]).toMatchObject({
      geos: 2,
      firstAt: '2026-11-30T15:00:00Z',
      lastAt: '2026-12-01T17:00:00Z',
    });
    expect(item.own).toBe(true);
  });

  it('acepta un número sin seguimiento ni geolocalizaciones', () => {
    const entry = { ...DETAIL.entries[0], follow: null, firstAt: null, lastAt: null, geos: 0 };
    expect(parseCase({ ...DETAIL, entries: [entry] }).entries[0]).toMatchObject({
      follow: null,
      geos: 0,
      firstAt: null,
    });
  });

  it('rechaza un número sin su cuenta de geolocalizaciones (la forma de antes)', () => {
    const before: Record<string, unknown> = { ...DETAIL.entries[0], linked: 2 };
    delete before.geos;
    expect(() => parseCase({ ...DETAIL, entries: [before] })).toThrow(ApiError);
  });

  it('rechaza un estado que no conoce o una carpeta sin números', () => {
    expect(() => parseCase({ ...DETAIL, status: 'archivada' })).toThrow(ApiError);
    expect(() => parseCase({ ...DETAIL, entries: undefined })).toThrow(ApiError);
  });

  it('lee el trayecto con los puntos sin coordenadas', () => {
    const track = parseTrack(TRACK);
    expect(track.points).toHaveLength(2);
    expect(track.points[1]?.lat).toBeNull();
    expect(track.averageKmh).toBeNull();
    expect(track).toMatchObject({ fromDate: null, toDate: null, truncated: false });
  });

  it('lee el periodo del trayecto y si se recortó a las más recientes', () => {
    const track = parseTrack({
      ...TRACK,
      fromDate: '2026-11-28',
      toDate: '2026-12-04',
      truncated: true,
    });
    expect(track).toMatchObject({ fromDate: '2026-11-28', toDate: '2026-12-04', truncated: true });
    // Un día que no es «AAAA-MM-DD» o sin `truncated` no se adivina.
    expect(() => parseTrack({ ...TRACK, fromDate: '28/11/2026' })).toThrow(ApiError);
    const partial: Record<string, unknown> = { ...TRACK };
    delete partial.truncated;
    expect(() => parseTrack(partial)).toThrow(ApiError);
  });

  it('lee el IMEI y el modelo del punto; si no vienen, quedan en null', () => {
    const track = parseTrack({
      ...TRACK,
      points: [{ ...POINT, imei: '350000000000006', deviceModel: 'Equipo de prueba' }, POINT],
    });

    expect(track.points[0]).toMatchObject({
      imei: '350000000000006',
      deviceModel: 'Equipo de prueba',
    });
    expect(track.points[1]).toMatchObject({ imei: null, deviceModel: null });
    expect(() => parseTrack({ ...TRACK, points: [{ ...POINT, imei: 5 }] })).toThrow();
  });

  it('media coordenada cuenta como sin coordenadas', () => {
    const track = parseTrack({ ...TRACK, points: [{ ...POINT, lng: null }] });
    expect(track.points[0]?.lat).toBeNull();
  });

  it('rechaza un punto de otra compañía', () => {
    expect(() => parseTrack({ ...TRACK, points: [{ ...POINT, source: 'otra' }] })).toThrow(
      ApiError,
    );
  });
});

describe('lo que se manda', () => {
  it('lista las carpetas', async () => {
    const spy = reply({ items: [SUMMARY] });
    const items = await listCases();
    expect(sent(spy).url).toMatch(/cases$/);
    expect(items[0]?.numbers).toEqual([NUMBER]);
  });

  it('crea con POST y el nombre sin espacios de más; cambia con PUT; borra con DELETE', async () => {
    let spy = reply(DETAIL, 201);
    await createCase({ name: '  Robo  ', notes: ' x ', status: 'open' });
    expect(sent(spy)).toMatchObject({
      method: 'POST',
      body: { name: 'Robo', notes: 'x', status: 'open' },
    });

    spy = reply(DETAIL);
    await updateCase(3, { name: 'Robo', notes: '', status: 'closed' });
    expect(sent(spy)).toMatchObject({ method: 'PUT', body: { status: 'closed' } });
    expect(sent(spy).url).toMatch(/cases\/3$/);

    spy = reply(null, 204);
    await expect(deleteCase(3)).resolves.toBeUndefined();
    expect(sent(spy).method).toBe('DELETE');
  });

  it('el número siempre va en el cuerpo, nunca en la URL', async () => {
    let spy = reply(DETAIL);
    // Agregar es solo el número y su etiqueta (Benji, 04/12/2026).
    await addCaseNumber(3, { query: NUMBER, label: ' Sospechoso ' });
    expect(sent(spy).url).toMatch(/cases\/3\/numbers$/);
    expect(sent(spy).body).toEqual({ query: NUMBER, label: 'Sospechoso' });
    spy = reply(DETAIL);
    await addCaseNumber(3, { query: NUMBER });
    expect(sent(spy).body).toEqual({ query: NUMBER, label: '' });

    spy = reply(DETAIL);
    await removeCaseNumber(3, NUMBER);
    expect(sent(spy).url).toMatch(/cases\/3\/numbers\/remove$/);

    spy = reply(TRACK);
    await fetchTrack(3, NUMBER, { fromDate: '2026-11-28', toDate: '2026-12-04' });
    // El periodo va en el cuerpo; «includeAll» ya no existe.
    expect(sent(spy)).toMatchObject({ method: 'POST' });
    expect(sent(spy).body).toEqual({ query: NUMBER, fromDate: '2026-11-28', toDate: '2026-12-04' });
    expect(sent(spy).url).toMatch(/cases\/3\/track$/);
    expect(sent(spy).url).not.toContain(NUMBER);

    // «Todo»: los dos lados sin límite, explícitos.
    spy = reply(TRACK);
    await fetchTrack(3, NUMBER, { fromDate: null, toDate: null });
    expect(sent(spy).body).toEqual({ query: NUMBER, fromDate: null, toDate: null });
  });

  it('el historial para «Agregar número» va por POST con lo escrito en el cuerpo', async () => {
    const spy = reply({
      items: [{ query: NUMBER, lookups: 3, located: 2, lastAt: POINT.at, inCase: false }],
    });
    const numbers = await searchHistoryNumbers(3, '5550');
    expect(sent(spy)).toMatchObject({ method: 'POST', body: { prefix: '5550' } });
    expect(sent(spy).url).toMatch(/cases\/3\/history\/numbers$/);
    expect(numbers[0]).toMatchObject({ query: NUMBER, lookups: 3, inCase: false });

    // Una respuesta a medias no se adivina: es un error de formato.
    reply({ items: [{ query: NUMBER }] });
    await expect(searchHistoryNumbers(3, '55')).rejects.toBeInstanceOf(ApiError);
  });

  it('el filtro de ubicación del desplegable va en el cuerpo', async () => {
    let spy = reply({ items: [] });
    await searchHistoryNumbers(3, '5550', undefined, true);
    expect(sent(spy).body).toEqual({ prefix: '5550', located: true });

    // Sin filtro, no se manda.
    spy = reply({ items: [] });
    await searchHistoryNumbers(3, '5550');
    expect(sent(spy).body).toEqual({ prefix: '5550' });
  });

  it('seguir un número devuelve la carpeta y la búsqueda automática', async () => {
    const spy = reply({ case: DETAIL, automatic: AUTOMATIC }, 201);
    const result = await followNumber(3, {
      query: NUMBER,
      source: 'fuente_a',
      note: '  Caso: Robo en Centro ',
      mode: 'interval',
      // En cada X minutos las horas no viajan: las saca el servidor.
      times: ['09:00'],
      interval: { start: '09:00', everyMinutes: 60, count: 2, until: null },
      every: null,
      days: [1, 3],
      startsOn: null,
      endsOn: '2026-12-07',
      notifyEmail: false,
      isActive: true,
      reportEmails: ['ana@example.com'],
    });
    expect(sent(spy).url).toMatch(/cases\/3\/follow$/);
    // El mismo cuerpo que crear una de «Automáticas».
    expect(sent(spy).body).toEqual({
      query: NUMBER,
      source: 'fuente_a',
      note: 'Caso: Robo en Centro',
      mode: 'interval',
      times: [],
      interval: { start: '09:00', everyMinutes: 60, count: 2, until: null },
      every: null,
      days: [1, 3],
      startsOn: null,
      endsOn: '2026-12-07',
      notifyEmail: false,
      isActive: true,
      reportEmails: ['ana@example.com'],
    });
    expect(result.automatic.note).toBe('Caso: Robo en Centro');
    expect(result.case.id).toBe(3);
  });
});

describe('editar la etiqueta', () => {
  it('va por PATCH con el número en el cuerpo, nunca en la URL', async () => {
    const spy = reply(DETAIL);
    const detail = await renameCaseNumber(3, NUMBER, '  Demo — Galaxy S23 ');
    const request = sent(spy);
    expect(request.url).toMatch(/cases\/3\/numbers$/);
    expect(request.url).not.toContain(NUMBER);
    expect(request.method).toBe('PATCH');
    expect(request.body).toEqual({ query: NUMBER, label: 'Demo — Galaxy S23' });
    expect(detail.id).toBe(3);
  });
});

describe('errores por campo', () => {
  it('reparte el 422 de la carpeta y el del horario', async () => {
    reply(
      {
        error: {
          code: 'invalid_case',
          message: 'Revisa la carpeta.',
          details: { problemas: [{ campo: 'name', mensaje: 'Escribe el nombre.' }] },
        },
      },
      422,
    );
    const error = await createCase({ name: '', notes: '', status: 'open' }).catch(
      (e: unknown) => e,
    );
    expect(caseFieldErrors(error)).toEqual({ name: ['Escribe el nombre.'] });
    const schedule = new ApiError('x', 'invalid_schedule', {
      problemas: [{ campo: 'times', mensaje: 'Pasa del tope.' }],
    });
    expect(caseFieldErrors(schedule)).toEqual({ times: ['Pasa del tope.'] });
  });

  it('otros errores no son de un campo', () => {
    expect(caseFieldErrors(new ApiError('Sin red', 'network_error'))).toEqual({});
    expect(caseFieldErrors(new Error('x'))).toEqual({});
  });
});

describe('los números prendidos (ADR-0008)', () => {
  it('se leen y se guardan con los números en el cuerpo, nunca en la URL', async () => {
    const view = { shown: [NUMBER, '5550000004'], watching: NUMBER };
    const read = reply(view);
    expect(await getCaseView(3)).toEqual(view);
    expect(sent(read).url).toMatch(/cases\/3\/view$/);
    expect(sent(read).method).toBe('GET');

    const write = reply(view);
    expect(await saveCaseView(3, view)).toEqual(view);
    const request = sent(write);
    expect(request.url).toMatch(/cases\/3\/view$/);
    expect(request.url).not.toContain(NUMBER);
    expect(request.method).toBe('PUT');
    expect(request.body).toEqual(view);
  });

  it('rechaza una vista sin su lista o con un principal que no es texto', () => {
    expect(parseCaseView({ shown: [], watching: null })).toEqual({ shown: [], watching: null });
    expect(() => parseCaseView({ watching: null })).toThrow(ApiError);
    expect(() => parseCaseView({ shown: [5], watching: null })).toThrow(ApiError);
    expect(() => parseCaseView({ shown: [], watching: 7 })).toThrow(ApiError);
  });
});
