// @vitest-environment jsdom
/**
 * El reproductor con el texto por hablante: tocar un renglón lo reproduce
 * desde ahí y lo marca, la onda se mueve con el teclado, y sin archivo (ya
 * se borró) el texto sigue y se dice por qué no se puede escuchar.
 */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Audio, Segment } from '../../services/audios';
import { AudioPlayback } from './AudioPlayback';

const AUDIO: Audio = {
  id: 7,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  caseId: null,
  name: 'llamada.opus',
  mimeType: 'audio/ogg',
  sizeBytes: 48_000,
  durationSeconds: 30,
  status: 'done',
  cost: 1,
  engine: 'whisper/large-v3-turbo',
  language: 'es',
  speakers: 2,
  error: '',
  attempts: 1,
  createdAt: '2026-12-09T18:00:00Z',
  finishedAt: '2026-12-09T18:00:30Z',
  purgeAt: '2027-03-09T18:00:00Z',
  playable: true,
};

const SEGMENTS: Segment[] = [
  { speaker: 'A', start: 0, end: 2, text: 'Bueno.' },
  { speaker: 'B', start: 2.5, end: 6, text: '¿Ya está?' },
  { speaker: 'A', start: 20, end: 25, text: 'El jueves.' },
];

/** jsdom no reproduce audio: solo se revisa que se pida. */
function stubPlay() {
  return vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function rows() {
  return within(screen.getByRole('list', { name: 'Transcripción por hablante' })).getAllByRole(
    'listitem',
  );
}

function mediaElement(container: HTMLElement): HTMLAudioElement {
  const element = container.querySelector('audio');
  if (!element) throw new Error('No hay <audio>.');
  return element;
}

function renderDone(audio: Audio = AUDIO, segments: Segment[] = SEGMENTS) {
  return render(
    <AudioPlayback audio={audio} segments={segments} status="done" retentionDays={90} />,
  );
}

describe('AudioPlayback', () => {
  it('dibuja un renglón por frase con su tiempo y su hablante', () => {
    renderDone();
    expect(rows()).toHaveLength(3);
    expect(rows()[1]?.textContent).toContain('0:02');
    expect(rows()[1]?.textContent).toContain('Hablante B');
    expect(rows()[1]?.textContent).toContain('¿Ya está?');
  });

  it('el archivo no se pide al abrir (no cuenta como escucharlo)', () => {
    const play = stubPlay();
    const { container } = renderDone();
    expect(mediaElement(container).getAttribute('preload')).toBe('none');
    expect(play).not.toHaveBeenCalled();
  });

  it('tocar un renglón lo reproduce desde su inicio y lo marca', () => {
    const play = stubPlay();
    const { container } = renderDone();
    fireEvent.click(screen.getByText('¿Ya está?'));

    expect(play).toHaveBeenCalledOnce();
    expect(mediaElement(container).currentTime).toBe(2.5);
    expect(rows()[1]?.getAttribute('aria-current')).toBe('true');
    expect(rows()[0]?.getAttribute('aria-current')).toBeNull();
  });

  it('el tiempo de cada renglón es un botón con nombre', () => {
    const play = stubPlay();
    const { container } = renderDone();
    fireEvent.click(screen.getByRole('button', { name: 'Escuchar desde 0:20' }));

    expect(play).toHaveBeenCalledOnce();
    expect(mediaElement(container).currentTime).toBe(20);
    expect(rows()[2]?.getAttribute('aria-current')).toBe('true');
  });

  it('la onda se mueve con las flechas, Inicio y Fin', () => {
    renderDone();
    const wave = screen.getByRole('slider', { name: 'Posición del audio' });

    fireEvent.keyDown(wave, { key: 'ArrowRight' });
    expect(wave.getAttribute('aria-valuenow')).toBe('5');
    fireEvent.keyDown(wave, { key: 'End' });
    expect(wave.getAttribute('aria-valuetext')).toBe('0:30 de 0:30');
    fireEvent.keyDown(wave, { key: 'Home' });
    expect(wave.getAttribute('aria-valuenow')).toBe('0');
  });

  it('sin archivo, el texto se queda y se dice por qué no se escucha', () => {
    const play = stubPlay();
    const { container } = renderDone({ ...AUDIO, playable: false });
    expect(container.querySelector('audio')).toBeNull();
    const button = screen.getByRole('button', { name: 'Reproducir' });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Audio borrado por antigüedad \(se guarda 90 días\)/)).toBeTruthy();
    expect(rows()).toHaveLength(3);
    expect(screen.queryByRole('button', { name: /Escuchar desde/ })).toBeNull();

    fireEvent.click(screen.getByText('Bueno.'));
    expect(play).not.toHaveBeenCalled();
  });

  it('mientras está en la cola, avisa que el texto llega solo', () => {
    render(
      <AudioPlayback
        audio={{ ...AUDIO, status: 'queued' }}
        segments={[]}
        status="queued"
        retentionDays={90}
      />,
    );
    expect(screen.queryByRole('list', { name: 'Transcripción por hablante' })).toBeNull();
    expect(screen.getByText(/Está en la cola/)).toBeTruthy();
  });

  it('si el motor no encontró habla, lo dice', () => {
    renderDone(AUDIO, []);
    expect(screen.getByText('El motor no encontró habla en este audio.')).toBeTruthy();
  });
});
