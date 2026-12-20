// @vitest-environment jsdom
/**
 * Unir un renglón con el siguiente y separarlo (F8; ADR-0009), en la
 * pantalla: el botón junto al lápiz (el último renglón no lo lleva, y por
 * qué está apagado), lo que se manda, la etiqueta «Unido a mano», «Separar»
 * con su confirmación y su aviso, el error del servidor junto al renglón y
 * la solo lectura (etiqueta sí, botones no).
 *
 * El servidor es de mentira (`fetch`), con el contrato de
 * `backend/app/api/v1/audios.py`: responde el audio como quedó.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useAudio } from '../../hooks/useAudios';
import { type Audio, NOT_EDITED, type Segment } from '../../services/audios';
import { WithQuery } from '../../test/withQuery';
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
  engine: 'fixture',
  language: 'es',
  speakers: 3,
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

const SEGMENTS: Segment[] = [
  { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
  { speaker: 'B', start: 2, end: 4, text: 'Te veo en', doubts: [], ...NOT_EDITED },
  { speaker: 'C', start: 4, end: 6, text: 'la bodega.', doubts: [], ...NOT_EDITED },
];

const LOCKED = 'Se corrige cuando el audio esté listo.';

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

/** Un servidor de mentira que une y separa como el de verdad. */
function fakeServer(initial: Segment[] = SEGMENTS) {
  let segments = initial.map((segment) => ({ ...segment }));
  const parts = new Map<string, [Segment, Segment]>();
  const calls: Call[] = [];
  const replies: Response[] = [];
  const detail = () => ({
    audio: {
      ...AUDIO,
      editedSegments: 0,
      joinedSegments: segments.filter((segment) => segment.joined > 0).length,
      canEdit: true,
      speakerNames: {},
    },
    segments,
    analysis: null,
  });
  const spy = vi.fn<typeof fetch>((input, init) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const method = init?.method ?? 'GET';
    const body: unknown = init?.body ? JSON.parse(init.body as string) : undefined;
    calls.push({ method, url, body });
    if (method === 'GET') return Promise.resolve(json(detail()));
    const reply = replies.shift();
    if (reply) return Promise.resolve(reply);
    const position = Number(/segments\/(\d+)/.exec(url)?.[1]);
    const head = segments[position];
    const next = segments[position + 1];
    if (url.endsWith('/join') && head && next) {
      const joined = {
        ...head,
        end: next.end,
        text: `${head.text} ${next.text}`,
        joined: head.joined + 1,
      };
      parts.set(joined.text, [head, next]);
      segments = [...segments.slice(0, position), joined, ...segments.slice(position + 2)];
    } else if (url.endsWith('/unjoin') && head) {
      const before = parts.get(head.text);
      if (!before) return Promise.resolve(json({ error: { code: 'x', message: 'x' } }, 422));
      segments = [...segments.slice(0, position), ...before, ...segments.slice(position + 1)];
    }
    return Promise.resolve(json({ position, detail: detail() }));
  });
  vi.stubGlobal('fetch', spy);
  const writes = () => calls.filter((call) => call.method !== 'GET');
  return { writes, replies };
}

/** Como `AudioView`: lee el audio con `useAudio` y dibuja su texto. */
function Harness({ correction }: { correction?: CorrectionOptions }) {
  const detail = useAudio(AUDIO.id);
  if (!detail.data) return <p>Cargando</p>;
  return (
    <AudioPlayback
      audio={detail.data.audio}
      segments={detail.data.segments}
      status="done"
      retentionDays={90}
      correction={correction}
    />
  );
}

function options(lockedReason: string | null = null) {
  return {
    lockedReason,
    onCorrected: vi.fn<(position: number) => void>(),
    onJoined: vi.fn<(position: number, change: 'removed' | 'added') => void>(),
  };
}

async function renderHarness(correction?: CorrectionOptions) {
  render(<Harness correction={correction} />, { wrapper: WithQuery });
  await screen.findByRole('list', { name: 'Transcripción por hablante' });
}

function rows() {
  return within(screen.getByRole('list', { name: 'Transcripción por hablante' })).getAllByRole(
    'listitem',
  );
}

function row(index: number): HTMLElement {
  const found = rows()[index];
  if (!found) throw new Error(`No hay renglón ${String(index)}.`);
  return found;
}

function joinButton(index: number) {
  return within(row(index)).getByRole('button', { name: /^Unir con el siguiente/ });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('unir con el siguiente', () => {
  it('cada renglón lo lleva junto al lápiz, menos el último', async () => {
    fakeServer();
    await renderHarness(options());
    expect(joinButton(0).getAttribute('aria-label')).toBe(
      'Unir con el siguiente: renglón del minuto 0:00',
    );
    expect(joinButton(1)).toBeTruthy();
    expect(within(row(2)).queryByRole('button', { name: /^Unir con el siguiente/ })).toBeNull();
    expect(screen.queryByText('Unido a mano')).toBeNull();
  });

  it('une los dos renglones con lo que había en pantalla y marca el que queda', async () => {
    const server = fakeServer();
    const correction = options();
    await renderHarness(correction);

    fireEvent.click(joinButton(1));

    await waitFor(() => {
      expect(rows()).toHaveLength(2);
    });
    expect(server.writes()).toEqual([
      {
        method: 'POST',
        url: expect.stringMatching(/audios\/7\/segments\/1\/join$/) as string,
        body: { baseText: 'Te veo en', nextBaseText: 'la bodega.' },
      },
    ]);
    expect(within(row(1)).getByText('Te veo en la bodega.')).toBeTruthy();
    // Queda con el hablante del primero.
    expect(within(row(1)).getByText('Hablante B')).toBeTruthy();
    expect(within(row(1)).queryByText('Hablante C')).toBeNull();
    expect(within(row(1)).getByText('Unido a mano')).toBeTruthy();
    expect(correction.onJoined).toHaveBeenCalledWith(1, 'removed');
    // El foco regresa al lápiz del renglón unido.
    await waitFor(() => {
      expect(document.activeElement?.getAttribute('aria-label')).toBe(
        'Corregir el renglón del minuto 0:02',
      );
    });
  });

  it('un clic en el botón no mueve el audio', async () => {
    fakeServer();
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
    await renderHarness(options());
    fireEvent.click(joinButton(0));
    await waitFor(() => {
      expect(rows()).toHaveLength(2);
    });
    expect(play).not.toHaveBeenCalled();
  });

  it('apagado dice por qué y no manda nada', async () => {
    const server = fakeServer();
    await renderHarness(options(LOCKED));
    const button = joinButton(0);
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(button.getAttribute('title')).toBe(LOCKED);
    fireEvent.click(button);
    expect(server.writes()).toEqual([]);
  });

  it('si el servidor no lo acepta, lo dice junto al renglón', async () => {
    const server = fakeServer();
    server.replies.push(
      json(
        {
          error: {
            code: 'segments_changed',
            message: 'Alguien más cambió estos renglones. Revisa cómo quedaron.',
          },
        },
        409,
      ),
    );
    const correction = options();
    await renderHarness(correction);

    fireEvent.click(joinButton(1));

    const alert = await within(row(1)).findByRole('alert');
    expect(alert.textContent).toContain('Alguien más cambió estos renglones.');
    expect(rows()).toHaveLength(3);
    expect(correction.onJoined).not.toHaveBeenCalled();
  });
});

describe('separar', () => {
  it('pregunta antes, avisa lo que se pierde y regresa los dos renglones', async () => {
    const server = fakeServer();
    const correction = options();
    await renderHarness(correction);
    fireEvent.click(joinButton(1));
    await waitFor(() => {
      expect(rows()).toHaveLength(2);
    });
    expect(
      within(row(1)).getByText(
        'Separar deshace la última unión; lo corregido después de unir se pierde.',
      ),
    ).toBeTruthy();

    fireEvent.click(
      within(row(1)).getByRole('button', { name: 'Separar el renglón del minuto 0:02' }),
    );
    // El primer clic solo pregunta.
    expect(server.writes()).toHaveLength(1);
    fireEvent.click(within(row(1)).getByRole('button', { name: 'Sí, separar' }));

    await waitFor(() => {
      expect(rows()).toHaveLength(3);
    });
    expect(server.writes()[1]).toEqual({
      method: 'POST',
      url: expect.stringMatching(/audios\/7\/segments\/1\/unjoin$/) as string,
      body: { baseText: 'Te veo en la bodega.' },
    });
    expect(within(row(2)).getByText('la bodega.')).toBeTruthy();
    expect(within(row(2)).getByText('Hablante C')).toBeTruthy();
    expect(screen.queryByText('Unido a mano')).toBeNull();
    expect(correction.onJoined).toHaveBeenLastCalledWith(1, 'added');
  });

  it('con el audio ocupado, «Separar» está apagado y dice por qué', async () => {
    fakeServer([
      { speaker: 'A', start: 0, end: 4, text: 'Bueno. Sí.', doubts: [], ...NOT_EDITED, joined: 1 },
    ]);
    await renderHarness(options(LOCKED));
    const button = within(row(0)).getByRole('button', { name: /^Separar/ });
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(button.getAttribute('title')).toBe(LOCKED);
  });
});

describe('solo lectura', () => {
  it('sin permiso se ve la etiqueta, pero no se une ni se separa', async () => {
    fakeServer([
      { speaker: 'A', start: 0, end: 4, text: 'Bueno. Sí.', doubts: [], ...NOT_EDITED, joined: 2 },
      { speaker: 'B', start: 4, end: 6, text: 'Va.', doubts: [], ...NOT_EDITED },
    ]);
    await renderHarness();
    const tag = within(row(0)).getByText('Unido a mano');
    expect(tag.getAttribute('title')).toBe('Este renglón lleva 2 uniones.');
    expect(screen.queryByRole('button', { name: /^Unir con el siguiente/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /^Separar/ })).toBeNull();
  });
});
