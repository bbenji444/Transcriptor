// @vitest-environment jsdom
/**
 * «Generar reporte» (F5, ADR-0006) contra una API falsa: elegir PDF o HTML
 * de un audio o de una carpeta, la descarga con el nombre de la API, «Listo»,
 * los errores en español y el botón apagado con su motivo. Reescrito con la
 * forma de `ReportButton.test.tsx` del localizador. `fetch` está simulado.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { REPORT_TEXTS } from '../../ui/texts';
import { ReportButton, type ReportSubject } from './ReportButton';

const AUDIO: ReportSubject = { kind: 'audio', audioId: 1, name: 'paquete.wav' };
const FOLDER: ReportSubject = { kind: 'case', caseId: 7, name: 'Robo en Centro' };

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

function errorResponse(status: number, code: string): Response {
  return new Response(
    JSON.stringify({ error: { code, message: 'Mensaje de la API.', details: {} } }),
    { status, headers: { 'Content-Type': 'application/json' } },
  );
}

function choose(label: string) {
  fireEvent.click(screen.getByRole('button', { name: REPORT_TEXTS.generate }));
  fireEvent.click(screen.getByRole('button', { name: new RegExp(`^${label}`) }));
}

beforeEach(() => {
  saved = [];
  fetchSpy = vi.fn<typeof fetch>(() =>
    Promise.resolve(fileResponse('transcriptor-audio-1-20261209.pdf')),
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

describe('ReportButton', () => {
  it('baja el PDF de un audio con el nombre de la API y dice «Listo»', async () => {
    render(<ReportButton subject={AUDIO} />, { wrapper });

    fireEvent.click(screen.getByRole('button', { name: REPORT_TEXTS.generate }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    expect(screen.getByText(/paquete\.wav/).textContent).toContain('transcripción por hablante');
    fireEvent.click(screen.getByRole('button', { name: new RegExp(`^${REPORT_TEXTS.pdf}`) }));

    await waitFor(() => {
      expect(saved).toEqual(['transcriptor-audio-1-20261209.pdf']);
    });
    expect(fetchSpy.mock.calls[0]?.[0] as string).toMatch(/audios\/1\/report\?format=pdf$/);
    expect(await screen.findByText(REPORT_TEXTS.done)).toBeTruthy();
  });

  it('baja el HTML de una carpeta (también se descarga, no abre pestaña)', async () => {
    fetchSpy.mockImplementation(() =>
      Promise.resolve(fileResponse('transcriptor-carpeta-7-20261209.html')),
    );
    const open = vi.spyOn(window, 'open');
    render(<ReportButton subject={FOLDER} />, { wrapper });

    choose(REPORT_TEXTS.html);

    await waitFor(() => {
      expect(saved).toEqual(['transcriptor-carpeta-7-20261209.html']);
    });
    expect(fetchSpy.mock.calls[0]?.[0] as string).toMatch(/cases\/7\/report\?format=html$/);
    expect(screen.getByRole('dialog').textContent).toContain('Robo en Centro');
    expect(open).not.toHaveBeenCalled();
  });

  it('mientras se genera, el formato elegido dice «Generando…» y los dos se apagan', async () => {
    let answer: (response: Response) => void = () => undefined;
    fetchSpy.mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );
    render(<ReportButton subject={AUDIO} />, { wrapper });

    choose(REPORT_TEXTS.pdf);

    const busy = await screen.findByRole('button', { busy: true });
    expect(busy.textContent).toContain(REPORT_TEXTS.generating);
    const formats = screen.getByRole('group', { name: REPORT_TEXTS.generate });
    expect([...formats.querySelectorAll('button')].every((button) => button.disabled)).toBe(true);

    answer(fileResponse('transcriptor-audio-1-20261209.pdf'));
    expect(await screen.findByText(REPORT_TEXTS.done)).toBeTruthy();
  });

  it('un audio sin texto (409) dice que todavía no tiene texto', async () => {
    fetchSpy.mockImplementation(() => Promise.resolve(errorResponse(409, 'audio_not_ready')));
    render(<ReportButton subject={AUDIO} />, { wrapper });

    choose(REPORT_TEXTS.pdf);

    expect((await screen.findByRole('alert')).textContent).toBe(REPORT_TEXTS.notReady);
    expect(saved).toEqual([]);
    expect(screen.queryByText(REPORT_TEXTS.done)).toBeNull();
  });

  it('una carpeta que ya no existe (404) lo dice así', async () => {
    fetchSpy.mockImplementation(() => Promise.resolve(errorResponse(404, 'case_not_found')));
    render(<ReportButton subject={FOLDER} />, { wrapper });

    choose(REPORT_TEXTS.html);

    expect((await screen.findByRole('alert')).textContent).toBe(REPORT_TEXTS.notFound);
  });

  it('otro error dice el mensaje de siempre de la API', async () => {
    fetchSpy.mockImplementation(() => Promise.resolve(errorResponse(500, 'internal_error')));
    render(<ReportButton subject={FOLDER} />, { wrapper });

    choose(REPORT_TEXTS.pdf);

    expect((await screen.findByRole('alert')).textContent).toBe('Mensaje de la API.');
  });

  it('apagado, dice por qué y no abre la ventana', () => {
    render(<ReportButton subject={AUDIO} disabledReason={REPORT_TEXTS.waitingAudio} />, {
      wrapper,
    });

    const button = screen.getByRole('button', { name: REPORT_TEXTS.generate });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(button.getAttribute('title')).toBe(REPORT_TEXTS.waitingAudio);
    const describedBy = button.getAttribute('aria-describedby') ?? '';
    expect(document.getElementById(describedBy)?.textContent).toBe(REPORT_TEXTS.waitingAudio);
    fireEvent.click(button);
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
