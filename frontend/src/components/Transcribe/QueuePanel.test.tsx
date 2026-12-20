// @vitest-environment jsdom
/**
 * «En proceso» (F7): los cinco pasos con nombre, el que va marcado con
 * `aria-current`, «Separando hablantes · 0:12» y la palomita que salta solo
 * cuando el audio termina mientras se ve. La cola se simula (sin servidor).
 */
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Audio, AudioStatus } from '../../services/audios';
import { QueuePanel } from './QueuePanel';

const queue = vi.hoisted(() => ({
  items: [] as Audio[],
  isPending: false,
  error: null as Error | null,
}));

vi.mock('../../hooks/useAudios', () => ({
  useQueue: () => queue,
  useAudioLimits: () => ({ data: { engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize' } }),
  useRetryAudio: () => ({ mutate: vi.fn(), isPending: false, error: null }),
}));

/** Subido hace 12 s (el cronómetro cuenta desde que se subió). */
const NOW = Date.parse('2026-12-14T18:00:12Z');

function audioIn(status: AudioStatus): Audio {
  return {
    id: 5,
    userId: 1,
    ownerName: 'Benjamin',
    mine: true,
    caseId: null,
    name: 'llamada.opus',
    mimeType: 'audio/ogg',
    sizeBytes: 48_000,
    durationSeconds: 37,
    status,
    cost: 1,
    engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize',
    language: 'es',
    speakers: 2,
    error: '',
    attempts: 1,
    createdAt: '2026-12-14T18:00:00Z',
    finishedAt: status === 'done' ? '2026-12-14T18:00:10Z' : null,
    purgeAt: '2027-03-14T18:00:00Z',
    playable: true,
    interestLevel: null,
    interestLabel: null,
    topics: [],
    findingCount: 0,
    analysisRequested: false,
    subject: '',
    category: null,
    aiLevel: null,
    redoPending: false,
  };
}

function renderPanel() {
  return render(<QueuePanel selectedId={null} onSelect={vi.fn()} onFinished={vi.fn()} />);
}

function steps() {
  return within(
    screen.getByRole('list', {
      name: 'Subir · Transcribir · Separar hablantes · Analizar · Listo',
    }),
  ).getAllByRole('listitem');
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(NOW);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  queue.items = [];
});

describe('QueuePanel', () => {
  it('dibuja los cinco pasos con nombre y marca el que va', () => {
    queue.items = [audioIn('transcribing')];
    renderPanel();
    expect(steps().map((step) => step.textContent)).toEqual([
      'Subir',
      'Transcribir',
      'Hablantes',
      'Analizar',
      'Listo',
    ]);
    expect(steps()[0]?.getAttribute('data-state')).toBe('ok');
    expect(steps()[1]?.getAttribute('aria-current')).toBe('step');
    expect(steps()[1]?.getAttribute('data-state')).toBe('now');
    expect(steps()[2]?.getAttribute('data-state')).toBeNull();
  });

  it('con el servicio rápido, la ayuda dice que tarda menos, sin decir cuál es', () => {
    renderPanel();
    expect(
      screen.getByText('Tarda un poco menos de lo que dura el audio. No hace falta recargar.'),
    ).toBeTruthy();
    expect(screen.queryByText(/OpenAI/)).toBeNull();
  });

  it('al separar hablantes lo dice con el tiempo que lleva', () => {
    queue.items = [audioIn('diarizing')];
    renderPanel();
    expect(screen.getByText('Separando hablantes · 0:12')).toBeTruthy();
    expect(steps()[2]?.getAttribute('aria-current')).toBe('step');
    expect(steps()[2]?.title).toBe('Separando a quién habla');
    expect(steps().filter((step) => step.getAttribute('data-state') === 'ok')).toHaveLength(2);
  });

  it('mientras se procesa lleva el radar con el avance estimado y la etapa (F8)', () => {
    queue.items = [audioIn('diarizing')];
    const { container } = renderPanel();
    const radar = container.querySelector('.tr-reac-nucleo');
    // Es adorno: lo mismo lo dicen el renglón y los pasos.
    expect(radar?.getAttribute('aria-hidden')).toBe('true');
    expect(radar?.querySelector('.tr-reac-centro span')?.textContent).toBe('Separando voces');
    const percent = Number.parseInt(radar?.querySelector('b')?.textContent ?? '', 10);
    expect(percent).toBeGreaterThanOrEqual(55);
    expect(percent).toBeLessThan(78);
  });

  it('ya listo no lleva radar', () => {
    queue.items = [audioIn('done')];
    const { container } = renderPanel();
    expect(container.querySelector('.tr-reac-nucleo')).toBeNull();
    expect(container.querySelector('.tr-pipe--hecho')).toBeTruthy();
  });

  it('listo: los cinco pasos hechos y ninguno marcado', () => {
    queue.items = [audioIn('done')];
    renderPanel();
    expect(steps().every((step) => step.getAttribute('data-state') === 'ok')).toBe(true);
    expect(steps().some((step) => step.getAttribute('aria-current') !== null)).toBe(false);
  });

  it('la palomita salta solo si el audio termina mientras se ve', () => {
    queue.items = [audioIn('done')];
    const { container } = renderPanel();
    // Ya estaba listo al abrir: sin saltito.
    expect(container.querySelector('.tr-q-icono--listo')).toBeTruthy();
    expect(container.querySelector('.tr-q-icono--recien')).toBeNull();
    cleanup();

    queue.items = [audioIn('analyzing')];
    const view = renderPanel();
    queue.items = [audioIn('done')];
    view.rerender(<QueuePanel selectedId={null} onSelect={vi.fn()} onFinished={vi.fn()} />);
    expect(view.container.querySelector('.tr-q-icono--recien')).toBeTruthy();
  });
});
