/**
 * El cliente de `/reports` (F7, ADR-0005): POST con el id en el cuerpo (y,
 * el de una carpeta, con su periodo y el radio de las coincidencias), el
 * archivo con el nombre que sugiere la API y los errores en español.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from './http';
import { fetchCaseReport, fetchLookupReport } from './reports';

function stubFile(status = 200, filename = 'reporte-caso-7-20261202-1530.pdf') {
  const spy = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      status === 200
        ? new Response(new Blob(['%PDF-falso']), {
            status,
            headers: {
              'Content-Type': 'application/pdf',
              'Content-Disposition': `attachment; filename="${filename}"`,
            },
          })
        : new Response(
            JSON.stringify({
              error: { code: 'case_not_found', message: 'No existe esa carpeta.', details: {} },
            }),
            { status, headers: { 'Content-Type': 'application/json' } },
          ),
    ),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('reportes', () => {
  it('pide el de una carpeta por POST con el id y el periodo en el cuerpo', async () => {
    const spy = stubFile();

    const file = await fetchCaseReport(7, 'pdf', {
      fromDate: '2026-11-28',
      toDate: '2026-12-04',
    });

    const [url, init] = spy.mock.calls[0] ?? [];
    expect(url as string).toMatch(/reports\/case$/);
    expect(init?.method).toBe('POST');
    // Sin radio elegido, no viaja: el servidor usa el suyo.
    expect(JSON.parse(init?.body as string)).toEqual({
      caseId: 7,
      format: 'pdf',
      fromDate: '2026-11-28',
      toDate: '2026-12-04',
    });
    expect(file.filename).toBe('reporte-caso-7-20261202-1530.pdf');
    expect(await file.blob.text()).toBe('%PDF-falso');
  });

  it('«Todo» va con los días en null; el radio, si se eligió', async () => {
    const spy = stubFile();

    await fetchCaseReport(7, 'html', { fromDate: null, toDate: null, coincidenceM: 250 });

    const [, init] = spy.mock.calls[0] ?? [];
    expect(JSON.parse(init?.body as string)).toEqual({
      caseId: 7,
      format: 'html',
      fromDate: null,
      toDate: null,
      coincidenceM: 250,
    });
  });

  it('los colores de la pantalla viajan solo si se cambió alguno (Benji, 05/12/2026)', async () => {
    const spy = stubFile();

    await fetchCaseReport(7, 'pdf', {
      fromDate: null,
      toDate: null,
      colors: { '5550000002': '#c06a52' },
    });
    await fetchCaseReport(7, 'pdf', { fromDate: null, toDate: null, colors: {} });

    const [first, second] = spy.mock.calls.map(
      ([, init]) => JSON.parse(init?.body as string) as Record<string, unknown>,
    );
    expect(first).toEqual({
      caseId: 7,
      format: 'pdf',
      fromDate: null,
      toDate: null,
      colors: { '5550000002': '#c06a52' },
    });
    expect(second).not.toHaveProperty('colors');
  });

  it('pide el de una consulta', async () => {
    const spy = stubFile(200, 'reporte-consulta-41-20261202-1530.html');

    const file = await fetchLookupReport(41, 'html');

    const [url, init] = spy.mock.calls[0] ?? [];
    expect(url as string).toMatch(/reports\/lookup$/);
    expect(JSON.parse(init?.body as string)).toEqual({ lookupId: 41, format: 'html' });
    expect(file.filename).toBe('reporte-consulta-41-20261202-1530.html');
  });

  it('da el error de la API en español', async () => {
    stubFile(404);

    const failure = fetchCaseReport(999, 'html', { fromDate: null, toDate: null });

    await expect(failure).rejects.toBeInstanceOf(ApiError);
    await expect(failure).rejects.toMatchObject({
      code: 'case_not_found',
      message: 'No existe esa carpeta.',
    });
  });
});
