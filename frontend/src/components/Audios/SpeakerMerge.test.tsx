// @vitest-environment jsdom
/**
 * «Unir letras» (F7, parte 2; ADR-0008) de punta a punta en la pantalla:
 * los botones de la leyenda («Unir con…» y el directo «Unir con A» de la
 * «misma voz»), la ventana que pregunta con qué letra y lo que va a pasar,
 * unir, el aviso con «Deshacer», la nota «Letras unidas a mano: C → A» con
 * «Separar C», el foco, el teclado, los botones apagados con su razón, el
 * error del servidor y la solo lectura (la nota sí, los botones no).
 *
 * El servidor es de mentira (`fetch`), con el contrato de
 * `backend/app/api/v1/audios.py`; el audio se lee con `useAudio`, como en
 * `AudioView`. Datos sintéticos.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useAudio } from '../../hooks/useAudios';
import { type Audio, NOT_EDITED, type Segment, type SpeakerProfile } from '../../services/audios';
import { WithQuery } from '../../test/withQuery';
import { UNDO_TOAST_MS } from '../UndoToast';
import { AudioPlayback, type CorrectionOptions } from './AudioPlayback';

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
  engine: 'openai/gpt-transcribe',
  language: 'es',
  speakers: 4,
  error: '',
  attempts: 1,
  createdAt: '2026-12-09T18:00:00Z',
  finishedAt: '2026-12-09T18:00:30Z',
  purgeAt: '2027-03-09T18:00:00Z',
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

const EDITED_AT = '2026-12-14T19:05:00Z';

function line(speaker: string, start: number, text: string): Segment {
  return { speaker, start, end: start + 2, text, doubts: [], ...NOT_EDITED };
}

/** La máquina partió a quien contesta en C y D; C es «la misma voz» que A. */
const SEGMENTS: Segment[] = [
  line('A', 0, 'Bueno, ¿quién habla?'),
  line('B', 2, 'Soy yo.'),
  line('C', 4, 'Ah, ¿y qué pasó?'),
  line('D', 6, 'Nada.'),
  line('C', 8, 'Va.'),
];

const SAME_AS_A: SpeakerProfile = {
  label: 'C',
  role: 'unknown',
  description: '',
  alias: null,
  aliasConfidence: 'high',
  evidence: null,
  sameAs: 'A',
};

interface Call {
  method: string;
  url: string;
  body: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

/**
 * Un servidor de mentira con el detalle del audio y unir y separar letras
 * (como el de verdad: el original se guarda la primera vez y un renglón
 * que vuelve a su letra de la máquina pierde la marca). `replies` contesta
 * la siguiente escritura con otra cosa (un error, o una promesa).
 */
function fakeServer(initial: Segment[] = SEGMENTS) {
  const segments = initial.map((segment) => ({ ...segment }));
  const calls: Call[] = [];
  const replies: (() => Promise<Response>)[] = [];
  const detail = () => ({
    audio: {
      ...AUDIO,
      analysisRequested: calls.some((call) => call.method === 'POST'),
      editedSegments: segments.filter((segment) => segment.edited).length,
      canEdit: true,
      speakerNames: {},
    },
    segments,
    analysis: null,
  });
  const move = (positions: number[], speaker: string) => {
    for (const position of positions) {
      const current = segments[position];
      if (!current) continue;
      const machine = current.originalSpeaker ?? current.speaker;
      segments[position] =
        machine === speaker && (current.originalText ?? current.text) === current.text
          ? { ...current, speaker, ...NOT_EDITED, changedAt: EDITED_AT }
          : {
              ...current,
              speaker,
              edited: true,
              editedBy: 'Benjamin',
              editedAt: EDITED_AT,
              originalText: current.originalText ?? current.text,
              originalSpeaker: machine,
              changedAt: EDITED_AT,
            };
    }
  };
  const spy = vi.fn<typeof fetch>((input, init) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const method = init?.method ?? 'GET';
    const body: unknown = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, url, body });
    if (method === 'GET') return Promise.resolve(json(detail()));
    const reply = replies.shift();
    if (reply) return reply();
    let positions: number[];
    if (url.endsWith('/speakers/merge')) {
      const { from, into } = body as { from: string; into: string };
      positions = segments.flatMap((segment, index) => (segment.speaker === from ? [index] : []));
      move(positions, into);
    } else {
      const { letter } = body as { letter: string };
      positions = segments.flatMap((segment, index) =>
        segment.originalSpeaker === letter && segment.speaker !== letter ? [index] : [],
      );
      move(positions, letter);
    }
    return Promise.resolve(json({ lines: positions.length, positions, detail: detail() }));
  });
  vi.stubGlobal('fetch', spy);
  const writes = () => calls.filter((call) => call.method !== 'GET');
  return { writes, replies, segments };
}

/** Como `AudioView`: lee el audio con `useAudio` y dibuja su texto. */
function Harness({
  correction,
  profiles,
}: {
  correction?: CorrectionOptions;
  profiles?: ReadonlyMap<string, SpeakerProfile>;
}) {
  const detail = useAudio(AUDIO.id);
  if (!detail.data) return <p>Cargando</p>;
  return (
    <AudioPlayback
      audio={detail.data.audio}
      segments={detail.data.segments}
      status="done"
      retentionDays={90}
      profiles={profiles}
      correction={correction}
    />
  );
}

function options(lockedReason: string | null = null) {
  return { lockedReason, onCorrected: vi.fn<(position: number) => void>() };
}

async function renderHarness(
  correction?: CorrectionOptions,
  profiles?: ReadonlyMap<string, SpeakerProfile>,
) {
  render(<Harness correction={correction} profiles={profiles} />, { wrapper: WithQuery });
  await screen.findByRole('list', { name: 'Hablantes' });
}

function legend() {
  return screen.getByRole('list', { name: 'Hablantes' });
}

function letters() {
  return within(legend())
    .getAllByRole('listitem')
    .map((item) => /^Hablante (\S+) habla/.exec(item.title)?.[1])
    .filter((letter) => letter !== undefined);
}

function chooseButton(letter: string) {
  return screen.getByRole('button', { name: `Unir con…: letra ${letter}` });
}

function dialog() {
  return screen.getByRole('dialog', { name: 'Unir letras' });
}

/** El aviso de abajo (con «Deshacer»), que se dibuja sobre body. */
function toast() {
  const region = screen.getByRole('button', { name: 'Deshacer' }).closest('[role="status"]');
  if (!(region instanceof HTMLElement)) throw new Error('sin aviso');
  return region;
}

/** Lo que oye el lector de pantalla: la región propia de `SpeakerMerge`, no la del aviso. */
function announced() {
  return document.querySelector('.tr-unir > [role="status"]')?.textContent ?? '';
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('los botones de la leyenda', () => {
  it('cada letra lleva «Unir con…»; la «misma voz», el directo «Unir con A»', async () => {
    fakeServer();
    await renderHarness(options(), new Map([['C', SAME_AS_A]]));
    for (const letter of ['A', 'B', 'C', 'D']) expect(chooseButton(letter)).toBeTruthy();
    const direct = screen.getByRole('button', { name: 'Unir con A: letra C' });
    expect(direct.textContent).toBe('Unir con A');
    expect(screen.queryByRole('button', { name: /^Unir con [A-Z]: letra [ABD]$/ })).toBeNull();
    // El nombre empieza con lo que se lee (WCAG 2.5.3): quien dice por voz
    // «Unir con A» o «Unir con…» encuentra el botón.
    // (Los de «Unir con el siguiente» de cada renglón, F8, son otros.)
    const buttons = screen.getAllByRole('button', { name: /^Unir .*: letra / });
    expect(buttons).toHaveLength(5);
    for (const button of buttons) {
      expect(button.getAttribute('aria-label')).toMatch(/: letra [A-D]$/);
      expect(button.getAttribute('aria-label')?.startsWith(`${button.textContent}: `)).toBe(true);
    }
  });

  it('con dos letras y la «misma voz», solo el directo (no hay otra que elegir)', async () => {
    fakeServer([line('A', 0, 'Bueno.'), line('C', 2, 'Sí.')]);
    await renderHarness(options(), new Map([['C', SAME_AS_A]]));
    expect(screen.getByRole('button', { name: 'Unir con A: letra C' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Unir con…: letra C' })).toBeNull();
    expect(chooseButton('A')).toBeTruthy();
  });

  it('con una sola letra no hay nada que unir', async () => {
    fakeServer([line('A', 0, 'Bueno.'), line('A', 2, 'Sí.')]);
    await renderHarness(options());
    expect(screen.queryByRole('button', { name: /^Unir .*: letra / })).toBeNull();
  });

  it('apagados dicen por qué y no abren nada', async () => {
    fakeServer();
    await renderHarness(options('Se corrige cuando el audio esté listo.'));
    const button = chooseButton('C');
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(button.getAttribute('title')).toBe('Se corrige cuando el audio esté listo.');
    expect(
      screen.getByRole('button', {
        name: 'Unir con…: letra C',
        description: 'Se corrige cuando el audio esté listo.',
      }),
    ).toBe(button);
    fireEvent.click(button);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('una letra que agregó el lápiz no se une: su «Deshacer» no tendría qué separar', async () => {
    // B pasó con el lápiz a «E» (la primera libre); E no la puso la máquina.
    const [first, second, ...rest] = SEGMENTS as [Segment, Segment, ...Segment[]];
    const added: Segment = {
      ...second,
      speaker: 'E',
      edited: true,
      editedBy: 'Benjamin',
      editedAt: EDITED_AT,
      originalText: second.text,
      originalSpeaker: 'B',
    };
    const server = fakeServer([first, added, ...rest]);
    await renderHarness(options());
    const button = chooseButton('E');
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(button.getAttribute('title')).toBe(
      'Esta letra se agregó a mano: pasa sus renglones con el lápiz.',
    );
    fireEvent.click(button);
    expect(screen.queryByRole('dialog')).toBeNull();
    // Las demás sí se unen, también con E.
    fireEvent.click(chooseButton('C'));
    expect(
      within(dialog())
        .getAllByRole('radio')
        .map((choice) => choice.textContent),
    ).toEqual(['Hablante A', 'Hablante E', 'Hablante D']);
    expect(server.writes()).toEqual([]);
  });

  it('mientras se corrige un renglón, dicen por qué no', async () => {
    fakeServer();
    await renderHarness(options());
    fireEvent.click(screen.getByRole('button', { name: 'Corregir el renglón del minuto 0:00' }));
    expect(chooseButton('C').getAttribute('title')).toBe(
      'Termina o cancela la corrección que tienes abierta.',
    );
  });
});

describe('la ventana «Unir letras»', () => {
  it('pregunta con qué letra, dice cuántos renglones pasan y se mueve con las flechas', async () => {
    fakeServer();
    await renderHarness(options(), new Map([['C', SAME_AS_A]]));
    fireEvent.click(chooseButton('C'));

    const group = within(dialog()).getByRole('radiogroup', { name: '¿Con qué letra se une C?' });
    const choices = within(group).getAllByRole('radio');
    expect(choices.map((choice) => choice.textContent)).toEqual([
      'Hablante A',
      'Hablante B',
      'Hablante D',
    ]);
    // La «misma voz» va elegida, y el foco en ella.
    expect(choices[0]?.getAttribute('aria-checked')).toBe('true');
    expect(document.activeElement).toBe(choices[0]);
    expect(dialog().textContent).toContain(
      'Los 2 renglones de C pasarán a A. Cada renglón conserva su original y se puede restaurar.',
    );

    fireEvent.keyDown(group, { key: 'ArrowRight' });
    expect(
      within(group).getByRole('radio', { name: 'Hablante B' }).getAttribute('aria-checked'),
    ).toBe('true');
    expect(document.activeElement?.textContent).toBe('Hablante B');
    expect(dialog().textContent).toContain('Los 2 renglones de C pasarán a B.');
  });

  it('un solo renglón se dice en singular', async () => {
    fakeServer();
    await renderHarness(options());
    fireEvent.click(chooseButton('D'));
    expect(dialog().textContent).toContain(
      'El renglón de D pasará a A. Conserva su original y se puede restaurar.',
    );
  });

  it('el directo pregunta solo si se une, sin elegir', async () => {
    fakeServer();
    await renderHarness(options(), new Map([['C', SAME_AS_A]]));
    fireEvent.click(screen.getByRole('button', { name: 'Unir con A: letra C' }));
    expect(within(dialog()).queryByRole('radiogroup')).toBeNull();
    expect(dialog().textContent).toContain('Los 2 renglones de C pasarán a A.');
  });

  it('Cancelar y Esc cierran sin mandar nada y el foco regresa al botón', async () => {
    const server = fakeServer();
    await renderHarness(options());
    const button = chooseButton('C');
    button.focus();
    fireEvent.click(button);
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Cancelar' }));
    await waitFor(() => {
      expect(document.activeElement).toBe(chooseButton('C'));
    });
    expect(screen.queryByRole('dialog')).toBeNull();

    fireEvent.click(chooseButton('C'));
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(server.writes()).toEqual([]);
  });
});

describe('unir', () => {
  it('pasa los renglones, deja la nota y deja deshacer; el foco va a «Separar C»', async () => {
    const server = fakeServer();
    const correction = options();
    await renderHarness(correction, new Map([['C', SAME_AS_A]]));
    fireEvent.click(chooseButton('C'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).toBeNull();
    });
    expect(server.writes()).toEqual([
      {
        method: 'POST',
        url: expect.stringMatching(/audios\/7\/speakers\/merge$/) as unknown,
        body: { from: 'C', into: 'A' },
      },
    ]);
    // Sin volver a nombrar: A, B y D.
    expect(letters()).toEqual(['A', 'B', 'D']);
    expect(within(legend()).getByText('Letras unidas a mano: C → A')).toBeTruthy();
    // Los renglones unidos salen corregidos a mano y avisan para rehacer el análisis.
    expect(screen.getAllByText('Corregido a mano')).toHaveLength(2);
    expect(correction.onCorrected.mock.calls).toEqual([[2], [4]]);
    expect(within(toast()).getByText('C se unió con A.')).toBeTruthy();
    // Con su clase: en el celular, «Deshacer» y la «×» miden 44 px (transcriptor.css).
    expect(toast().closest('.tr-aviso-deshacer')).not.toBeNull();
    // Un aviso que llega ya escrito no siempre se lee: la región de siempre lo dice.
    expect(announced()).toBe('C se unió con A.');
    const separate = screen.getByRole('button', {
      name: 'Separar C: sus renglones regresan a C',
    });
    await waitFor(() => {
      expect(document.activeElement).toBe(separate);
    });
  });

  it('Enter en la ventana une', async () => {
    const server = fakeServer();
    await renderHarness(options(), new Map([['C', SAME_AS_A]]));
    fireEvent.click(screen.getByRole('button', { name: 'Unir con A: letra C' }));
    fireEvent.keyDown(dialog(), { key: 'Enter' });
    await waitFor(() => {
      expect(server.writes()).toHaveLength(1);
    });
  });

  it('Enter une también cuando la ventana pregunta con qué letra (el foco está en ella)', async () => {
    const server = fakeServer();
    await renderHarness(options(), new Map([['C', SAME_AS_A]]));
    fireEvent.click(chooseButton('C'));
    const group = within(dialog()).getByRole('radiogroup');
    fireEvent.keyDown(group, { key: 'ArrowRight' });
    // El foco quedó en la letra elegida (un botón): Enter es de la ventana.
    const focused = document.activeElement;
    expect(focused?.getAttribute('role')).toBe('radio');
    if (!focused) throw new Error('sin foco');
    fireEvent.keyDown(focused, { key: 'Enter' });
    await waitFor(() => {
      expect(server.writes()).toHaveLength(1);
    });
    expect(server.writes()[0]?.body).toEqual({ from: 'C', into: 'B' });
  });

  it('«Uniendo…» mientras espera, sin mandar dos veces', async () => {
    const server = fakeServer();
    let answer: (response: Response) => void = () => undefined;
    server.replies.push(
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );
    await renderHarness(options());
    fireEvent.click(chooseButton('C'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));
    const busy = await within(dialog()).findByRole('button', { name: 'Uniendo…' });
    expect(busy.hasAttribute('disabled')).toBe(true);
    fireEvent.keyDown(dialog(), { key: 'Enter' });
    expect(server.writes()).toHaveLength(1);
    await act(async () => {
      answer(json({ error: { code: 'audio_busy', message: 'El audio está ocupado.' } }, 409));
      await Promise.resolve();
    });
  });

  it('un error del servidor se dice en la ventana, que se queda abierta', async () => {
    const server = fakeServer();
    server.replies.push(() =>
      Promise.resolve(
        json(
          {
            error: {
              code: 'speakers_changed',
              message: 'Alguien más cambió los hablantes de este audio mientras tanto.',
            },
          },
          409,
        ),
      ),
    );
    await renderHarness(options());
    fireEvent.click(chooseButton('C'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));
    const alert = await within(dialog()).findByRole('alert');
    expect(alert.textContent).toContain('Alguien más cambió los hablantes de este audio');
    expect(letters()).toEqual(['A', 'B', 'C', 'D']);
  });
});

describe('deshacer y separar', () => {
  it('«Deshacer» del aviso separa la letra otra vez, sin marcas', async () => {
    const server = fakeServer();
    const correction = options();
    await renderHarness(correction);
    fireEvent.click(chooseButton('C'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));
    await screen.findByText('Letras unidas a mano: C → A');

    fireEvent.click(screen.getByRole('button', { name: 'Deshacer' }));

    await waitFor(() => {
      expect(letters()).toEqual(['A', 'B', 'C', 'D']);
    });
    expect(server.writes()[1]).toEqual({
      method: 'POST',
      url: expect.stringMatching(/audios\/7\/speakers\/split$/) as unknown,
      body: { letter: 'C' },
    });
    expect(screen.queryByText(/Letras unidas a mano/)).toBeNull();
    expect(screen.queryByText('Corregido a mano')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Deshacer' })).toBeNull();
    expect(correction.onCorrected.mock.calls).toEqual([[2], [4], [2], [4]]);
    expect(screen.getByText('C se separó otra vez: 2 renglones regresaron.')).toBeTruthy();
    await waitFor(() => {
      expect(document.activeElement).toBe(chooseButton('C'));
    });
  });

  it('el aviso se va solo; «Separar C» se queda en la nota', async () => {
    // El reloj corre solo (para esperar al servidor) y se adelanta para el aviso.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fakeServer();
    await renderHarness(options());
    fireEvent.click(chooseButton('C'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));
    await screen.findByRole('button', { name: 'Deshacer' });
    act(() => {
      vi.advanceTimersByTime(UNDO_TOAST_MS);
    });
    vi.useRealTimers();
    expect(screen.queryByRole('button', { name: 'Deshacer' })).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Separar C: sus renglones regresan a C' }));
    await waitFor(() => {
      expect(letters()).toEqual(['A', 'B', 'C', 'D']);
    });
  });

  it('una segunda unión antes de que se vaya el aviso trae su aviso con su tiempo completo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const server = fakeServer();
    await renderHarness(options());
    fireEvent.click(chooseButton('C'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));
    await screen.findByRole('button', { name: 'Deshacer' });
    act(() => {
      vi.advanceTimersByTime(UNDO_TOAST_MS / 2);
    });

    fireEvent.click(chooseButton('D'));
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Unir' }));
    await waitFor(() => {
      expect(within(toast()).queryByText('D se unió con A.')).not.toBeNull();
    });
    expect(announced()).toBe('D se unió con A.');
    // Pasado el tiempo de la primera, el aviso de la segunda sigue.
    act(() => {
      vi.advanceTimersByTime((UNDO_TOAST_MS * 3) / 4);
    });
    expect(screen.queryByRole('button', { name: 'Deshacer' })).not.toBeNull();
    act(() => {
      vi.advanceTimersByTime(UNDO_TOAST_MS / 4);
    });
    vi.useRealTimers();
    expect(screen.queryByRole('button', { name: 'Deshacer' })).toBeNull();
    expect(server.writes().map((call) => call.body)).toEqual([
      { from: 'C', into: 'A' },
      { from: 'D', into: 'A' },
    ]);
  });

  it('una corrección del texto se queda al separar', async () => {
    /** Un renglón de C que se unió con A: con el texto corregido o sin corregir. */
    const joined = (from: Segment, text: string): Segment => ({
      ...from,
      speaker: 'A',
      text,
      edited: true,
      editedBy: 'Ana López',
      editedAt: EDITED_AT,
      originalText: from.text,
      originalSpeaker: 'C',
      changedAt: EDITED_AT,
    });
    const [first, second, third, fourth, fifth] = SEGMENTS as [
      Segment,
      Segment,
      Segment,
      Segment,
      Segment,
    ];
    const server = fakeServer([
      first,
      second,
      joined(third, third.text),
      fourth,
      joined(fifth, 'Va, pues.'),
    ]);
    await renderHarness(options());
    expect(within(legend()).getByText('Letras unidas a mano: C → A')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Separar C: sus renglones regresan a C' }));
    await waitFor(() => {
      expect(letters()).toEqual(['A', 'B', 'C', 'D']);
    });
    expect(server.segments[4]).toMatchObject({ speaker: 'C', text: 'Va, pues.', edited: true });
    expect(server.segments[2]).toMatchObject({ speaker: 'C', edited: false });
  });
});

describe('solo lectura', () => {
  it('la nota de letras unidas se ve, sin botones', async () => {
    const merged = SEGMENTS.map((segment) =>
      segment.speaker === 'C'
        ? {
            ...segment,
            speaker: 'A',
            edited: true,
            originalSpeaker: 'C',
            originalText: segment.text,
          }
        : segment,
    );
    fakeServer(merged);
    await renderHarness();
    expect(within(legend()).getByText('Letras unidas a mano: C → A')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^Unir |^Separar / })).toBeNull();
  });
});
