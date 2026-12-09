// @vitest-environment jsdom
/**
 * «Generar reporte» (F7, ADR-0005) contra una API falsa: elegir PDF o HTML,
 * el de una carpeta con su periodo (y el radio de las coincidencias, si se
 * conoce), la descarga con el nombre de la API y el error en español. Nunca
 * consulta a las compañías: `fetch` está simulado.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { REPORT_TEXTS } from '../../ui/texts';
import { ReportButton, type ReportSubject } from './ReportButton';

const ALL = { fromDate: null, toDate: null };
const WEEK = { fromDate: '2026-11-28', toDate: '2026-12-04' };
const CASE: ReportSubject = { kind: 'case', caseId: 3, name: 'Robo en Centro', period: ALL };

let fetchSpy: ReturnType<typeof vi.fn<typeof fetch>>;
let saved: string[];

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

function fileResponse(filename: string): Response {
  // Texto y no Blob: el Blob de jsdom no lo acepta el Response de Node.
  return new Response('contenido', {
    status: 200,
    headers: { 'Content-Disposition': `attachment; filename="${filename}"` },
  });
}

beforeEach(() => {
  saved = [];
  fetchSpy = vi.fn<typeof fetch>(() =>
    Promise.resolve(fileResponse('reporte-caso-3-20261202-1530.pdf')),
  );
  vi.stubGlobal('fetch', fetchSpy);
  // jsdom no trae createObjectURL: la descarga solo necesita una dirección.
  Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => undefined });
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function body(call = 0): unknown {
  const init = fetchSpy.mock.calls[call]?.[1];
  return JSON.parse(init?.body as string) as unknown;
}

describe('ReportButton', () => {
  it('baja el PDF de una carpeta con «Todo»: todo el historial de cada número', async () => {
    render(<ReportButton subject={CASE} />, { wrapper });

    fireEvent.click(screen.getByRole('button', { name: REPORT_TEXTS.generate }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(screen.getByText(/Robo en Centro/).textContent).toContain('de todo su historial');
    // El periodo se elige arriba del mapa, no aquí.
    expect(screen.queryByRole('switch')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(REPORT_TEXTS.pdf) }));

    await waitFor(() => {
      expect(saved).toEqual(['reporte-caso-3-20261202-1530.pdf']);
    });
    expect(fetchSpy.mock.calls[0]?.[0] as string).toMatch(/reports\/case$/);
    expect(body()).toEqual({ caseId: 3, format: 'pdf', fromDate: null, toDate: null });
    expect(await screen.findByText(REPORT_TEXTS.done)).toBeTruthy();
  });

  it('el de una carpeta lleva el periodo elegido y lo dice en la ventana', async () => {
    render(<ReportButton subject={{ ...CASE, period: WEEK }} coincidenceM={250} />, { wrapper });

    fireEvent.click(screen.getByRole('button', { name: REPORT_TEXTS.generate }));
    expect(screen.getByText(/Robo en Centro/).textContent).toContain(
      'del 28/11/2026 al 04/12/2026',
    );
    fireEvent.click(screen.getByRole('button', { name: new RegExp(REPORT_TEXTS.pdf) }));

    await waitFor(() => {
      expect(saved).toHaveLength(1);
    });
    // El radio de las coincidencias viaja solo si quien pone el botón lo sabe.
    expect(body()).toEqual({
      caseId: 3,
      format: 'pdf',
      fromDate: '2026-11-28',
      toDate: '2026-12-04',
      coincidenceM: 250,
    });
  });

  it('baja el HTML de una consulta, sin la opción del historial', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(fileResponse('reporte-consulta-41-20261202-1530.html')),
    );
    render(<ReportButton variant="icon" subject={{ kind: 'lookup', lookupId: 41 }} />, {
      wrapper,
    });

    fireEvent.click(screen.getByRole('button', { name: REPORT_TEXTS.generate }));
    expect(screen.queryByRole('switch')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(REPORT_TEXTS.html) }));

    await waitFor(() => {
      expect(saved).toEqual(['reporte-consulta-41-20261202-1530.html']);
    });
    expect(body()).toEqual({ lookupId: 41, format: 'html' });
  });

  it('muestra el error de la API', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({
            error: { code: 'case_not_found', message: 'No existe esa carpeta.', details: {} },
          }),
          { status: 404, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    );
    render(<ReportButton subject={{ kind: 'case', caseId: 99, name: 'Otra', period: ALL }} />, {
      wrapper,
    });

    fireEvent.click(screen.getByRole('button', { name: REPORT_TEXTS.generate }));
    fireEvent.click(screen.getByRole('button', { name: new RegExp(REPORT_TEXTS.pdf) }));

    expect((await screen.findByRole('alert')).textContent).toBe('No existe esa carpeta.');
    expect(saved).toEqual([]);
  });
});
