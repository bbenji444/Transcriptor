// @vitest-environment jsdom
/**
 * «Volver a transcribir» en el audio abierto (F7, accesibilidad): `Modal`
 * (copia del localizador) no devuelve el foco al cerrarse y el botón que la
 * abrió desaparece en cuanto se pide; el foco no se puede quedar en `<body>`.
 * Los hooks de la API se simulan (sin servidor); el audio es inventado.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Audio } from '../../services/audios';
import { AudioView } from './AudioView';

const AUDIO: Audio = {
  id: 5,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  caseId: null,
  name: 'llamada.opus',
  mimeType: 'audio/ogg',
  sizeBytes: 48_000,
  durationSeconds: 37,
  status: 'done',
  cost: 1,
  engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize',
  language: 'es',
  speakers: 2,
  error: '',
  attempts: 1,
  createdAt: '2026-12-14T18:00:00Z',
  finishedAt: '2026-12-14T18:00:10Z',
  purgeAt: '2027-03-14T18:00:00Z',
  playable: true,
  interestLevel: null,
  interestLabel: null,
  topics: [],
  findingCount: 0,
  analysisRequested: false,
  subject: '',
  category: null,
  redoPending: false,
};

// Lo que devuelve la API simulada; «Volver a transcribir» lo cambia.
const api = vi.hoisted(() => ({ audio: null as Audio | null }));

vi.mock('../../hooks/useAudios', () => {
  const idle = () => ({ mutate: vi.fn(), isPending: false, error: null });
  return {
    useAudio: () => ({ data: { audio: api.audio, segments: [], analysis: null }, error: null }),
    useAudioLimits: () => ({
      data: { engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize', separatesSpeakers: true },
    }),
    useRetryAudio: idle,
    useDeleteAudio: idle,
    useAnalyzeAudio: idle,
    useUpdateAudio: idle,
    useIsSuperuser: () => false,
    useRetranscribeAudio: () => ({
      // Como la API: el audio queda pidiendo transcribirse otra vez.
      mutate: (_id: number, options: { onSettled: () => void }) => {
        if (api.audio) api.audio = { ...api.audio, redoPending: true };
        options.onSettled();
      },
      isPending: false,
      error: null,
    }),
  };
});

vi.mock('../../hooks/useCases', () => ({
  useCases: () => ({ data: [] }),
}));

function renderView() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <AudioView id={AUDIO.id} onDeleted={vi.fn()} />
    </QueryClientProvider>,
  );
}

function openDialog() {
  const button = screen.getByRole('button', { name: 'Volver a transcribir «llamada.opus»' });
  button.focus();
  fireEvent.click(button);
  return button;
}

beforeEach(() => {
  api.audio = AUDIO;
});

afterEach(() => {
  cleanup();
});

describe('AudioView: volver a transcribir', () => {
  it('al pedirlo, el foco va al aviso de que se está transcribiendo', () => {
    renderView();
    openDialog();
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Volver a transcribir' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    // El botón ya no está (el audio se está transcribiendo): el foco va al aviso.
    expect(
      screen.queryByRole('button', { name: 'Volver a transcribir «llamada.opus»' }),
    ).toBeNull();
    const banner = screen.getByText(/Volviendo a transcribir con OpenAI/).closest('p');
    expect(banner).not.toBeNull();
    expect(document.activeElement).toBe(banner);
  });

  it('al cancelar, el foco regresa al botón que la abrió', () => {
    renderView();
    const button = openDialog();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(button);
  });
});
