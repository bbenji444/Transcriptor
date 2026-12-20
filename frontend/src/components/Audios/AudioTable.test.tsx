// @vitest-environment jsdom
/**
 * La lista de audios (rediseño del 16/12/2026): el tema en grande y el
 * archivo debajo; la valoración con sus barras y la cuenta de color de su
 * categoría (en palabras en el `title` y para el lector de pantalla); el
 * nivel del diccionario solo si encontró algo, y el estado solo si no está
 * listo. Sin análisis, o mientras se vuelve a analizar, no hay valoración.
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Audio } from '../../services/audios';
import { AudioTable } from './AudioTable';

const AUDIO: Audio = {
  id: 7,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  caseId: null,
  name: 'llamada-sintetica.opus',
  mimeType: 'audio/ogg',
  sizeBytes: 48_000,
  durationSeconds: 37,
  status: 'done',
  cost: 1,
  engine: 'whisper/large-v3-turbo',
  language: 'es',
  speakers: 2,
  error: '',
  attempts: 1,
  createdAt: '2026-12-14T18:00:00Z',
  finishedAt: '2026-12-14T18:00:10Z',
  purgeAt: '2027-03-14T18:00:00Z',
  playable: true,
  interestLevel: 45,
  interestLabel: 'medium',
  topics: [],
  findingCount: 1,
  analysisRequested: false,
  subject: 'Cobro de la cuota',
  category: 'extortion_kidnapping',
  aiLevel: 'high',
  redoPending: false,
};

const api = vi.hoisted(() => ({ list: [] as Audio[] }));

vi.mock('../../hooks/useAudios', () => ({
  useAudioList: () => ({
    data: { pages: [{ items: api.list, nextBefore: null }] },
    isPending: false,
    error: null,
    hasNextPage: false,
    isFetchingNextPage: false,
    fetchNextPage: vi.fn(),
  }),
}));

vi.mock('../../hooks/useCases', () => ({
  useCases: () => ({ data: [] }),
}));

function renderTable(audio: Audio) {
  api.list = [audio];
  return render(
    <AudioTable
      filters={{ status: null, caseId: null, mine: false, q: '' }}
      emptyText="La carpeta todavía no tiene audios."
    />,
  );
}

afterEach(() => {
  cleanup();
});

describe('AudioTable: cada renglón', () => {
  it('el tema es el enlace al audio y el archivo va debajo', () => {
    const { container } = renderTable(AUDIO);
    const link = screen.getByRole('link', { name: 'Cobro de la cuota' });
    expect(link.getAttribute('href')).toBe('#/audios/7');
    expect(container.querySelector('.tr-fila-archivo')?.textContent).toBe('llamada-sintetica.opus');
    expect(screen.getByText('Benjamin')).toBeTruthy();
  });

  it('la duración y la fecha van aparte, a la derecha, y los datos sin íconos (F8)', () => {
    const { container } = renderTable(AUDIO);
    const when = container.querySelector('.tr-fila-cuando');
    expect(when?.querySelector('.tr-fila-num')?.textContent).toMatch(/^\d+:\d{2}$/);
    expect(when?.querySelector('.tr-fila-fecha')?.textContent).toMatch(/\d{2}\/\d{2}\/\d{4}/);
    // La línea gris ya no lleva la fecha ni íconos, y el mosaico se fue.
    const meta = container.querySelector('.tr-fila-meta');
    expect(meta?.querySelector('.hud-icon')).toBeNull();
    expect(meta?.textContent).not.toMatch(/\d{2}\/\d{2}\/\d{4}/);
    expect(container.querySelector('.tr-fila-icono')).toBeNull();
  });

  it('sin tema, el nombre del archivo es el título', () => {
    const { container } = renderTable({ ...AUDIO, subject: '' });
    expect(screen.getByRole('link', { name: 'llamada-sintetica.opus' })).toBeTruthy();
    expect(container.querySelector('.tr-fila-archivo')).toBeNull();
  });

  it('el estado solo se ve si no está listo, con el motivo si falló', () => {
    renderTable(AUDIO);
    expect(screen.queryByText('Listo')).toBeNull();
    cleanup();

    renderTable({ ...AUDIO, status: 'failed', error: 'No se pudo leer el audio.' });
    expect(screen.getByText('Falló')).toBeTruthy();
    expect(screen.getByText('No se pudo leer el audio.')).toBeTruthy();
  });

  it('el nivel del diccionario solo si encontró algo', () => {
    renderTable(AUDIO);
    expect(screen.getByText('Medio · 45')).toBeTruthy();
    cleanup();

    const { container } = renderTable({ ...AUDIO, interestLevel: 0, interestLabel: 'none' });
    expect(container.querySelector('.tr-fila-diccionario')).toBeNull();
  });
});

describe('AudioTable: la valoración del análisis', () => {
  it('tres barras, la palabra y la cuenta de color de su categoría', () => {
    const { container } = renderTable(AUDIO);

    const valuation = container.querySelector('.tr-fila-valor');
    expect(valuation?.getAttribute('title')).toBe('Extorsión y secuestro · Valoración: Alta');
    expect(valuation?.querySelectorAll('.tr-fila-barras i.on')).toHaveLength(3);
    expect(valuation?.querySelector('.tr-fila-palabra')?.textContent).toBe('Alta');
    // La categoría también para el lector de pantalla (el `title` no se lee).
    expect(valuation?.querySelector('.sr-only')?.textContent).toBe(
      'Valoración: Alta · Extorsión y secuestro',
    );
    expect(valuation?.querySelector('.color-3d')?.getAttribute('aria-hidden')).toBe('true');
    expect(container.querySelector('.tr-fila')?.getAttribute('data-nivel')).toBe('high');
  });

  it('con valoración y sin categoría, solo la valoración', () => {
    const { container } = renderTable({ ...AUDIO, category: null, aiLevel: 'low' });

    const valuation = container.querySelector('.tr-fila-valor');
    expect(valuation?.getAttribute('title')).toBe('Valoración: Baja');
    expect(valuation?.querySelectorAll('.tr-fila-barras i.on')).toHaveLength(1);
    expect(valuation?.querySelector('.color-3d')).toBeNull();
  });

  it('sin análisis, o mientras se vuelve a analizar, no hay valoración', () => {
    const { container } = renderTable({ ...AUDIO, category: null, aiLevel: null });
    expect(container.querySelector('.tr-fila-valor')).toBeNull();
    cleanup();

    const again = renderTable({ ...AUDIO, analysisRequested: true });
    expect(again.container.querySelector('.tr-fila-valor')).toBeNull();
    expect(screen.getByText('Analizando…')).toBeTruthy();
  });
});
