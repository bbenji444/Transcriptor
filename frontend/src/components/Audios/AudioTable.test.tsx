// @vitest-environment jsdom
/**
 * La tabla de audios (F7): bajo el nivel del diccionario va la valoración
 * del análisis («Valoración: Alta») con la cuenta de color de su categoría;
 * la categoría en palabras va en el `title` y para el lector de pantalla.
 * Sin análisis, o mientras se vuelve a analizar, no hay valoración.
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

describe('AudioTable: la valoración del análisis', () => {
  it('va bajo el nivel, con la cuenta de color y el nombre de su categoría', () => {
    const { container } = renderTable(AUDIO);

    const line = container.querySelector('.tr-tabla-valoracion');
    expect(line).not.toBeNull();
    expect(screen.getByText('Valoración: Alta')).toBe(line);
    expect(line?.getAttribute('title')).toBe('Extorsión y secuestro · Valoración: Alta');
    // La categoría también para el lector de pantalla (el `title` no se lee).
    expect(line?.querySelector('.sr-only')?.textContent).toBe(' · Extorsión y secuestro');
    expect(line?.querySelector('.color-3d')?.getAttribute('aria-hidden')).toBe('true');
    // El nivel del diccionario sigue arriba, aparte.
    expect(screen.getByText('Medio · 45')).toBeTruthy();
  });

  it('con valoración y sin categoría, solo la valoración', () => {
    const { container } = renderTable({ ...AUDIO, category: null, aiLevel: 'low' });

    const line = container.querySelector('.tr-tabla-valoracion');
    expect(line?.textContent).toBe('Valoración: Baja');
    expect(line?.getAttribute('title')).toBe('Valoración: Baja');
    expect(line?.querySelector('.color-3d')).toBeNull();
  });

  it('sin análisis, o mientras se vuelve a analizar, no hay valoración', () => {
    const { container } = renderTable({ ...AUDIO, category: null, aiLevel: null });
    expect(container.querySelector('.tr-tabla-valoracion')).toBeNull();
    cleanup();

    const again = renderTable({ ...AUDIO, analysisRequested: true });
    expect(again.container.querySelector('.tr-tabla-valoracion')).toBeNull();
    expect(screen.getByText('Analizando…')).toBeTruthy();
  });
});
