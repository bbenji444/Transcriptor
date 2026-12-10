/**
 * El cliente de los reportes (F5, ADR-0006): GET con el id en la ruta y el
 * formato en la dirección, el archivo con el nombre que sugiere la API y los
 * errores con su código. Reescrito con la forma de `services/reports.test.ts`
 * del localizador. `fetch` está simulado: no toca la API.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from './http';
import { fetchAudioReport, fetchCaseReport } from './reports';

function stubFile(filename = 'transcriptor-audio-1-20261209.pdf') {
  const spy = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      new Response(new Blob(['%PDF-falso']), {
        status: 200,
        headers: {
          'Content-Type': 'application/pdf',
          'Content-Disposition': `attachment; filename="${filename}"`,
        },
      }),
    ),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

function stubError(status: number, code: string, message: string) {
  const spy = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      new Response(JSON.stringify({ error: { code, message, details: { status: 'queued' } } }), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
    ),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('reportes', () => {
  it('pide el de un audio por GET con el formato en la dirección', async () => {
    const spy = stubFile();

    const file = await fetchAudioReport(1, 'pdf');

    const [url, init] = spy.mock.calls[0] ?? [];
    expect(url as string).toMatch(/\/api\/v1\/audios\/1\/report\?format=pdf$/);
    expect(init?.method).toBe('GET');
    // Nada de cuerpo: el id va en la ruta y no hay más que mandar.
    expect(init?.body).toBeUndefined();
    expect(file.filename).toBe('transcriptor-audio-1-20261209.pdf');
    expect(await file.blob.text()).toBe('%PDF-falso');
  });

  it('pide el de una carpeta en HTML', async () => {
    const spy = stubFile('transcriptor-carpeta-7-20261209.html');

    const file = await fetchCaseReport(7, 'html');

    const [url] = spy.mock.calls[0] ?? [];
    expect(url as string).toMatch(/\/api\/v1\/cases\/7\/report\?format=html$/);
    expect(file.filename).toBe('transcriptor-carpeta-7-20261209.html');
  });

  it('sin nombre en la respuesta, el archivo llega sin nombre', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => Promise.resolve(new Response('<!doctype html>', { status: 200 }))),
    );

    const file = await fetchCaseReport(7, 'html');

    expect(file.filename).toBeNull();
  });

  it('un audio sin texto da el 409 con su código', async () => {
    stubError(409, 'audio_not_ready', 'El audio todavía no está listo.');

    const failure = fetchAudioReport(3, 'pdf');

    await expect(failure).rejects.toBeInstanceOf(ApiError);
    await expect(failure).rejects.toMatchObject({ code: 'audio_not_ready', status: 409 });
  });

  it('una carpeta que ya no existe da el 404 con su código', async () => {
    stubError(404, 'case_not_found', 'No existe esa carpeta.');

    await expect(fetchCaseReport(999, 'html')).rejects.toMatchObject({
      code: 'case_not_found',
      status: 404,
    });
  });
});
