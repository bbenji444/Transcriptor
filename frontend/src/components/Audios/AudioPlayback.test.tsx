// @vitest-environment jsdom
/**
 * El reproductor con el texto por hablante: tocar un renglón lo reproduce
 * desde ahí y lo marca, la onda se mueve con el teclado, y sin archivo (ya
 * se borró) el texto sigue y se dice por qué no se puede escuchar. F4: lo
 * hallado se resalta y un hallazgo lleva el audio y el texto a su momento.
 */
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { type Audio, type Finding, NOT_EDITED, type Segment } from '../../services/audios';
import { AudioPlayback, type PlaybackHandle } from './AudioPlayback';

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
  interestLevel: 82,
  interestLabel: 'high',
  topics: [],
  findingCount: 1,
  analysisRequested: false,
  subject: '',
  category: null,
  aiLevel: null,
  redoPending: false,
};

const SEGMENTS: Segment[] = [
  { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
  { speaker: 'B', start: 2.5, end: 6, text: '¿Ya está?', doubts: [], ...NOT_EDITED },
  { speaker: 'A', start: 20, end: 25, text: 'El jueves.', doubts: [], ...NOT_EDITED },
];

const FINDING: Finding = {
  segment: 0,
  start: 16,
  end: 24,
  seconds: 21,
  term: 'el pollo',
  meaning: 'Cocaína',
  topicId: 1,
  topicName: 'Narcotráfico',
  color: 'violet',
};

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
    expect(screen.getByText('No se encontró habla en este audio.')).toBeTruthy();
  });

  it('resalta lo hallado con el color de su tema y dice qué significa', () => {
    const { container } = render(
      <AudioPlayback
        audio={AUDIO}
        segments={[
          {
            speaker: 'A',
            start: 20,
            end: 25,
            text: 'El jueves llega el pollo.',
            doubts: [],
            ...NOT_EDITED,
          },
        ]}
        status="done"
        retentionDays={90}
        findings={[FINDING]}
      />,
    );
    const mark = container.querySelector('mark');
    expect(mark?.textContent).toBe('el pollo');
    expect(mark?.getAttribute('data-clave')).toBe('el pollo = Cocaína · Narcotráfico');
    expect(mark?.getAttribute('style')).toContain('--tema: var(--hud-violet)');
    expect(rows()[0]?.textContent).toContain('El jueves llega el pollo.');
    // La marca de arriba de la onda, en su segundo (21 de 30).
    expect(container.querySelector('.tr-pin')?.getAttribute('style')).toContain('left: 70%');
  });

  it('ir a un hallazgo mueve el audio y el texto a ese momento, sin reproducir', () => {
    const play = stubPlay();
    const playback = createRef<PlaybackHandle>();
    const { container } = render(
      <AudioPlayback
        ref={playback}
        audio={AUDIO}
        segments={SEGMENTS}
        status="done"
        retentionDays={90}
        findings={[{ ...FINDING, segment: 2, seconds: 21 }]}
      />,
    );
    act(() => {
      playback.current?.jumpTo(2, 21);
    });
    expect(mediaElement(container).currentTime).toBe(21);
    expect(rows()[2]?.getAttribute('aria-current')).toBe('true');
    expect(rows()[2]?.classList.contains('flash')).toBe(true);
    expect(play).not.toHaveBeenCalled();
  });

  it('F7: si sigue hablando el mismo, el renglón no repite su nombre', () => {
    renderDone(AUDIO, [
      { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
      { speaker: 'A', start: 2, end: 4, text: '¿Me oyes?', doubts: [], ...NOT_EDITED },
      { speaker: 'B', start: 4, end: 6, text: 'Sí.', doubts: [], ...NOT_EDITED },
    ]);
    expect(rows()[0]?.className).toBe('tr-seg');
    expect(rows()[1]?.className).toBe('tr-seg tr-seg--sigue');
    expect(rows()[2]?.className).toBe('tr-seg');
    expect(rows()[2]?.getAttribute('style')).toContain('--hab: #b8864a');
  });

  it('F7: el renglón dice el papel que le dio la IA', () => {
    render(
      <AudioPlayback
        audio={AUDIO}
        segments={SEGMENTS}
        status="done"
        retentionDays={90}
        profiles={
          new Map([
            [
              'B',
              {
                label: 'B',
                role: 'callee',
                description: '',
                alias: null,
                aliasConfidence: 'high',
                evidence: null,
                sameAs: null,
              },
            ],
          ])
        }
      />,
    );
    expect(rows()[0]?.textContent).toContain('Hablante A');
    expect(rows()[1]?.textContent).toContain('B · Quien contesta');
    expect(screen.getByRole('list', { name: 'Hablantes' }).textContent).toContain(
      'B · Quien contesta',
    );
  });

  it('F7: las palabras dudosas van subrayadas, también dentro de un hallazgo', () => {
    const { container } = render(
      <AudioPlayback
        audio={AUDIO}
        segments={[
          {
            speaker: 'A',
            start: 20,
            end: 25,
            text: 'El jueves llega el pollo.',
            doubts: [
              { start: 3, end: 9, probability: 0.42 },
              { start: 19, end: 24, probability: 0.3 },
            ],
            ...NOT_EDITED,
          },
        ]}
        status="done"
        retentionDays={90}
        findings={[FINDING]}
      />,
    );
    const doubts = container.querySelectorAll('.tr-duda');
    expect(doubts).toHaveLength(2);
    expect(doubts[0]?.textContent).toBe('jueves');
    expect(doubts[0]?.getAttribute('title')).toBe('Palabra dudosa (42 %): revísala en el audio');
    expect(doubts[1]?.textContent).toBe('pollo');
    expect(doubts[1]?.closest('mark')).toBeTruthy();
    // El lector de pantalla oye la duda junto a la palabra (el title no se lee).
    expect(rows()[0]?.textContent).toContain(
      'El jueves (palabra dudosa, 42 %) llega el pollo (palabra dudosa, 30 %).',
    );
    expect(screen.getByText('(palabra dudosa, 42 %)', { exact: false }).className).toBe('sr-only');
    expect(screen.getByText('Subrayado punteado: palabra dudosa')).toBeTruthy();
  });

  it('F7: la tira de turnos junta los renglones seguidos del mismo hablante', () => {
    const { container } = renderDone(AUDIO, [
      { speaker: 'A', start: 0, end: 3, text: 'Uno.', doubts: [], ...NOT_EDITED },
      { speaker: 'A', start: 3, end: 6, text: 'Dos.', doubts: [], ...NOT_EDITED },
      { speaker: 'B', start: 15, end: 30, text: 'Tres.', doubts: [], ...NOT_EDITED },
    ]);
    const turns = container.querySelectorAll('.tr-turnos i');
    expect(turns).toHaveLength(2);
    expect(turns[0]?.getAttribute('style')).toContain('--w: 20%');
    expect(turns[1]?.getAttribute('style')).toContain('--x: 50%');
  });

  it('F7: al volver a transcribir, el texto de antes se queda a la vista', () => {
    render(
      <AudioPlayback
        audio={{ ...AUDIO, status: 'transcribing', redoPending: true }}
        segments={SEGMENTS}
        status="transcribing"
        retentionDays={90}
        redoPending
      />,
    );
    expect(rows()).toHaveLength(3);
    expect(screen.queryByText(/Se está transcribiendo/)).toBeNull();
  });

  it('F7: el texto entra escalonado solo la primera vez', () => {
    vi.useFakeTimers();
    try {
      renderDone();
      const list = screen.getByRole('list', { name: 'Transcripción por hablante' });
      expect(list.className).toBe('tr-transcript is-entering is-escena');
      expect(rows()[2]?.getAttribute('style')).toContain('--i: 2');
      act(() => {
        vi.advanceTimersByTime(1000);
      });
      expect(list.className).toBe('tr-transcript is-escena');
    } finally {
      vi.useRealTimers();
    }
  });

  it('F7: cada rayita de la onda sabe su lugar, para crecer en orden', () => {
    const { container } = renderDone();
    const bars = container.querySelectorAll('.tr-wave-bars i');
    expect(bars[5]?.getAttribute('style')).toContain('--k: 5');
  });

  it('F7: mientras se separan hablantes, lo dice', () => {
    render(
      <AudioPlayback
        audio={{ ...AUDIO, status: 'diarizing' }}
        segments={[]}
        status="diarizing"
        retentionDays={90}
      />,
    );
    expect(screen.getByText(/se está separando a quién habla/)).toBeTruthy();
  });
});

describe('AudioPlayback · lectura sincronizada (F8)', () => {
  const list = () => screen.getByRole('list', { name: 'Transcripción por hablante' });

  /** Pone el audio a sonar en ese segundo (jsdom no reproduce: se avisa a mano). */
  function playAt(container: HTMLElement, seconds: number) {
    const element = mediaElement(container);
    element.currentTime = seconds;
    fireEvent.seeked(element);
    fireEvent.play(element);
  }

  const LONG: Segment[] = [
    { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
    { speaker: 'A', start: 2, end: 12, text: 'Nos vemos el jueves', doubts: [], ...NOT_EDITED },
    { speaker: 'B', start: 20, end: 25, text: 'Sale.', doubts: [], ...NOT_EDITED },
  ];

  it('en pausa no hay modo lectura ni palabras sueltas', () => {
    const { container } = renderDone(AUDIO, LONG);
    expect(list().classList.contains('is-leyendo')).toBe(false);
    expect(container.querySelector('.tr-pal')).toBeNull();
  });

  it('mientras suena, las palabras del renglón se encienden conforme avanza', () => {
    const { container } = renderDone(AUDIO, LONG);
    playAt(container, 2);

    expect(list().classList.contains('is-leyendo')).toBe(true);
    expect(rows()[1]?.hasAttribute('data-lee')).toBe(true);
    expect(rows()[0]?.hasAttribute('data-lee')).toBe(false);
    const said = () =>
      Array.from(container.querySelectorAll('.tr-pal.is-dicha'), (word) => word.textContent);
    expect(said()).toEqual(['Nos']);

    const element = mediaElement(container);
    element.currentTime = 11.9;
    fireEvent.seeked(element);
    expect(said()).toEqual(['Nos', 'vemos', 'el', 'jueves']);
    // El texto se lee igual, con sus espacios.
    expect(rows()[1]?.querySelector('p')?.textContent).toBe('Nos vemos el jueves');
  });

  it('en un silencio largo la lectura se queda en lo último que se dijo', () => {
    const { container } = renderDone(AUDIO, LONG);
    playAt(container, 16);

    expect(rows()[1]?.hasAttribute('data-lee')).toBe(true);
    expect(rows()[1]?.getAttribute('aria-current')).toBeNull();
    expect(container.querySelectorAll('.tr-pal:not(.is-dicha)')).toHaveLength(0);
  });

  it('las palabras halladas y las dudosas conservan su marca', () => {
    const segments: Segment[] = [
      {
        speaker: 'A',
        start: 0,
        end: 10,
        text: 'Ya llegó el pollo',
        doubts: [{ start: 3, end: 8, probability: 0.4 }],
        ...NOT_EDITED,
      },
    ];
    const finding: Finding = { ...FINDING, segment: 0, start: 9, end: 17, seconds: 5 };
    const { container } = render(
      <AudioPlayback
        audio={AUDIO}
        segments={segments}
        status="done"
        retentionDays={90}
        findings={[finding]}
      />,
    );
    playAt(container, 0);

    expect(container.querySelector('mark.tr-mark')?.textContent).toBe('el pollo');
    expect(container.querySelector('.tr-duda')?.textContent).toBe('llegó');
    expect(container.querySelectorAll('mark.tr-mark .tr-pal')).toHaveLength(2);
    expect(container.querySelectorAll('.tr-pal')).toHaveLength(4);
  });

  it('al buscar no hay modo lectura', () => {
    const { container } = renderDone(AUDIO, LONG);
    playAt(container, 2);
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'jueves' } });

    expect(list().classList.contains('is-leyendo')).toBe(false);
    expect(container.querySelector('.tr-pal')).toBeNull();
  });

  it('mover la lista suelta el seguimiento hasta «Volver a seguir»', () => {
    const { container } = renderDone(AUDIO, LONG);
    playAt(container, 2);
    expect(screen.queryByRole('button', { name: 'Volver a seguir' })).toBeNull();

    fireEvent.wheel(list());
    const again = screen.getByRole('button', { name: 'Volver a seguir' });
    // Ya no regresa sola: al cambiar de renglón la lista se queda donde está.
    list().scrollTop = 0;
    Object.defineProperty(rows()[2], 'offsetTop', { configurable: true, value: 900 });
    const element = mediaElement(container);
    element.currentTime = 21;
    fireEvent.seeked(element);
    expect(list().scrollTop).toBe(0);

    fireEvent.click(again);
    expect(list().scrollTop).toBe(900);
    expect(screen.queryByRole('button', { name: 'Volver a seguir' })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Pausar' }));
  });

  it('las teclas de desplazamiento también lo sueltan; en pausa no sale el botón', () => {
    const { container } = renderDone(AUDIO, LONG);
    playAt(container, 2);
    fireEvent.keyDown(list(), { key: 'PageDown' });
    expect(screen.getByRole('button', { name: 'Volver a seguir' })).toBeTruthy();

    fireEvent.pause(mediaElement(container));
    expect(screen.queryByRole('button', { name: 'Volver a seguir' })).toBeNull();
  });

  it('saltar a un renglón retoma el seguimiento', () => {
    stubPlay();
    const { container } = renderDone(AUDIO, LONG);
    playAt(container, 2);
    fireEvent.wheel(list());
    expect(screen.getByRole('button', { name: 'Volver a seguir' })).toBeTruthy();

    fireEvent.click(screen.getByText('Sale.'));
    expect(screen.queryByRole('button', { name: 'Volver a seguir' })).toBeNull();
  });
});

describe('AudioPlayback · el escenario («Cabina», igual a la maqueta)', () => {
  it('en pausa ya hay un renglón al frente: el primero', () => {
    const { container } = renderDone();
    const list = container.querySelector('.tr-transcript');
    expect(list?.classList.contains('is-escena')).toBe(true);
    const front = container.querySelectorAll('.tr-seg[data-foco]');
    expect(front).toHaveLength(1);
    expect(front[0]).toBe(container.querySelector('.tr-seg'));
  });

  it('las rayitas de la onda llevan el color de quien habla', () => {
    const { container } = renderDone();
    const bars = Array.from(container.querySelectorAll<HTMLElement>('.tr-wave-bars i'));
    expect(bars.some((bar) => bar.style.getPropertyValue('--hab') !== '')).toBe(true);
  });
});
