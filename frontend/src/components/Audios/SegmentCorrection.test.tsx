// @vitest-environment jsdom
/**
 * Corregir a mano un renglón de la transcripción (F7, parte 2), de punta a
 * punta en la pantalla: el lápiz (y por qué está apagado), el modo edición
 * con su texto y su hablante, Guardar, Cancelar, Ctrl+Enter y Esc, que el
 * clic no mueva el audio mientras se corrige, «Guardando…», la etiqueta
 * «Corregido a mano» con quién y cuándo, «Ver original», «Restaurar
 * original» con su confirmación, el aviso si alguien más lo cambió, los
 * errores en línea y la solo lectura sin lápiz.
 *
 * El servidor es de mentira (`fetch`), con el contrato de
 * `backend/app/api/v1/audios.py`; el audio se lee con `useAudio`, como en
 * `AudioView`, para ver lo que queda después de guardar.
 */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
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
  engine: 'openai/gpt-transcribe',
  language: 'es',
  speakers: 2,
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

/** Cuándo se corrigió en el servidor: 13:05 en la Ciudad de México. */
const EDITED_AT = '2026-12-14T19:05:00Z';

const FIRST: Segment = {
  speaker: 'A',
  start: 0,
  end: 2,
  text: 'Bueno.',
  doubts: [],
  ...NOT_EDITED,
};

const SEGMENTS: Segment[] = [
  FIRST,
  {
    speaker: 'B',
    start: 2.5,
    end: 6,
    text: '¿Ya llegó el polo?',
    doubts: [{ start: 12, end: 18, probability: 0.3 }],
    ...NOT_EDITED,
  },
  { speaker: 'A', start: 20, end: 25, text: 'El jueves.', doubts: [], ...NOT_EDITED },
];

const EDITED: Segment = {
  speaker: 'B',
  start: 2.5,
  end: 6,
  text: '¿Ya llegó el pollo?',
  doubts: [],
  edited: true,
  editedBy: 'Ana López',
  editedAt: EDITED_AT,
  originalText: '¿Ya llegó el polo?',
  originalSpeaker: 'A',
  changedAt: EDITED_AT,
  joined: 0,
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
 * Un servidor de mentira: el detalle del audio, y la corrección y la
 * restauración de un renglón (guarda lo que le mandan). `reply` contesta la
 * siguiente corrección o restauración con otra cosa (un error, o una
 * promesa para ver «Guardando…»).
 */
function fakeServer(initial: Segment[] = SEGMENTS) {
  const segments = initial.map((segment) => ({ ...segment }));
  const calls: Call[] = [];
  const replies: (() => Promise<Response>)[] = [];
  const detail = () =>
    json({
      audio: {
        ...AUDIO,
        editedSegments: segments.filter((segment) => segment.edited).length,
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
    if (method === 'GET') return Promise.resolve(detail());
    const reply = replies.shift();
    if (reply) return reply();
    const position = Number(/segments\/(\d+)/.exec(url)?.[1]);
    const current = segments[position];
    if (!current) return Promise.resolve(json({ error: { code: 'x', message: 'x' } }, 404));
    if (url.endsWith('/restore')) {
      segments[position] = {
        ...current,
        text: current.originalText ?? current.text,
        speaker: current.originalSpeaker ?? current.speaker,
        ...NOT_EDITED,
      };
    } else {
      const wanted = body as { text?: string; speaker?: string };
      segments[position] = {
        ...current,
        text: wanted.text ?? current.text,
        speaker: wanted.speaker ?? current.speaker,
        doubts: wanted.text === undefined ? current.doubts : [],
        edited: true,
        editedBy: 'Benjamin',
        editedAt: EDITED_AT,
        originalText: current.originalText ?? current.text,
        originalSpeaker: current.originalSpeaker ?? current.speaker,
      };
    }
    return Promise.resolve(json({ ...segments[position], position, analysisPending: true }));
  });
  vi.stubGlobal('fetch', spy);
  const writes = () => calls.filter((call) => call.method !== 'GET');
  return { calls, writes, replies, segments };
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
  return { lockedReason, onCorrected: vi.fn<(position: number) => void>() };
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

function pencil(time: string) {
  return screen.getByRole('button', { name: `Corregir el renglón del minuto ${time}` });
}

function textField() {
  return screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Texto del renglón' });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('solo lectura', () => {
  it('sin permiso no hay lápiz ni «Restaurar original»; sí la etiqueta y «Ver original»', async () => {
    fakeServer([FIRST, EDITED]);
    await renderHarness();
    expect(screen.queryByRole('button', { name: /^Corregir el renglón/ })).toBeNull();
    expect(screen.queryByRole('button', { name: /Restaurar original/ })).toBeNull();
    const tag = within(row(1)).getByText('Corregido a mano');
    expect(tag.getAttribute('title')).toBe('Por Ana López el 14/12/2026 13:05');

    const show = within(row(1)).getByRole('button', { name: 'Ver original' });
    expect(show.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(show);
    expect(show.getAttribute('aria-expanded')).toBe('true');
    expect(within(row(1)).getByText('¿Ya llegó el polo?')).toBeTruthy();
    expect(within(row(1)).getByText('Hablante A')).toBeTruthy();
    fireEvent.click(within(row(1)).getByRole('button', { name: 'Ocultar original' }));
    expect(within(row(1)).queryByText('¿Ya llegó el polo?')).toBeNull();
  });

  it('tocar la etiqueta dice quién y cuándo (sin ratón) y no mueve el audio', async () => {
    fakeServer([FIRST, EDITED]);
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    await renderHarness();
    const tag = within(row(1)).getByRole('button', {
      name: 'Corregido a mano. Por Ana López el 14/12/2026 13:05',
    });
    expect(tag.getAttribute('aria-expanded')).toBe('false');

    fireEvent.click(tag);

    expect(play).not.toHaveBeenCalled();
    expect(tag.getAttribute('aria-expanded')).toBe('true');
    // A la vista, no solo en el `title`: en táctil no hay ratón que lo muestre.
    const panel = document.getElementById(tag.getAttribute('aria-controls') ?? '');
    expect(panel?.textContent).toContain('Por Ana López el 14/12/2026 13:05');
    expect(panel?.textContent).toContain('¿Ya llegó el polo?');
    expect(
      within(row(1))
        .getByRole('button', { name: 'Ocultar original' })
        .getAttribute('aria-expanded'),
    ).toBe('true');
  });
});

describe('el lápiz', () => {
  it('dice qué renglón corrige y está en cada renglón', async () => {
    fakeServer();
    await renderHarness(options());
    expect(pencil('0:00')).toBeTruthy();
    expect(pencil('0:02')).toBeTruthy();
    expect(pencil('0:20').getAttribute('aria-disabled')).toBeNull();
  });

  it('apagado dice por qué y no abre nada', async () => {
    fakeServer();
    await renderHarness(options('Se corrige cuando el audio esté listo.'));
    const button = pencil('0:02');
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(button.getAttribute('title')).toBe('Se corrige cuando el audio esté listo.');
    // La razón es la descripción del lápiz, no un texto más del renglón: el
    // lector de pantalla no la repite al leer la transcripción.
    const describedBy = button.getAttribute('aria-describedby') ?? '';
    const reason = document.getElementById(describedBy);
    expect(reason?.textContent).toBe('Se corrige cuando el audio esté listo.');
    expect(reason?.hidden).toBe(true);
    expect(
      screen.getByRole('button', {
        name: 'Corregir el renglón del minuto 0:02',
        description: 'Se corrige cuando el audio esté listo.',
      }),
    ).toBe(button);
    fireEvent.click(button);
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('mientras se corrige uno, los demás dicen por qué no', async () => {
    fakeServer();
    await renderHarness(options());
    fireEvent.click(pencil('0:00'));
    const other = pencil('0:20');
    expect(other.getAttribute('aria-disabled')).toBe('true');
    expect(other.getAttribute('title')).toBe('Termina o cancela la corrección que tienes abierta.');
  });
});

describe('corregir el texto', () => {
  it('Guardar manda el texto con el de la pantalla y deja la etiqueta con quién y cuándo', async () => {
    const server = fakeServer();
    const correction = options();
    await renderHarness(correction);
    fireEvent.click(pencil('0:02'));
    const field = textField();
    expect(field.value).toBe('¿Ya llegó el polo?');
    expect(document.activeElement).toBe(field);
    fireEvent.change(field, { target: { value: '  ¿Ya llegó\nel pollo?  ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));

    await waitFor(() => {
      expect(within(row(1)).getByText('Corregido a mano')).toBeTruthy();
    });
    expect(server.writes()).toEqual([
      {
        method: 'PATCH',
        url: expect.stringMatching(/audios\/7\/segments\/1$/) as unknown,
        body: { baseText: '¿Ya llegó el polo?', baseSpeaker: 'B', text: '¿Ya llegó el pollo?' },
      },
    ]);
    expect(correction.onCorrected).toHaveBeenCalledWith(1);
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(within(row(1)).getByText('¿Ya llegó el pollo?')).toBeTruthy();
    expect(within(row(1)).getByText('Corregido a mano').getAttribute('title')).toBe(
      'Por Benjamin el 14/12/2026 13:05',
    );
    // El foco regresa al lápiz de ese renglón.
    expect(document.activeElement).toBe(pencil('0:02'));
  });

  it('mientras se guarda dice «Guardando…» y no deja escribir', async () => {
    const server = fakeServer();
    let finish: (response: Response) => void = () => undefined;
    server.replies.push(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
    await renderHarness(options());
    fireEvent.click(pencil('0:00'));
    fireEvent.change(textField(), { target: { value: 'Bueno, bueno.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    const saving = await screen.findByRole<HTMLButtonElement>('button', { name: 'Guardando…' });
    expect(saving.disabled).toBe(true);
    expect(textField().readOnly).toBe(true);
    await act(async () => {
      finish(json({ ...EDITED, text: 'Bueno, bueno.', position: 0, analysisPending: true }));
      await Promise.resolve();
    });
    await waitFor(() => {
      expect(screen.queryByRole('textbox')).toBeNull();
    });
  });

  it('mientras se corrige, un clic en el renglón no mueve el audio', async () => {
    fakeServer();
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    await renderHarness(options());
    fireEvent.click(pencil('0:20'));
    expect(play).not.toHaveBeenCalled();
    fireEvent.click(row(2));
    fireEvent.click(textField());
    expect(play).not.toHaveBeenCalled();
    // El reproductor sigue: su tiempo todavía lo reproduce desde ahí.
    fireEvent.click(screen.getByRole('button', { name: 'Escuchar desde 0:20' }));
    expect(play).toHaveBeenCalledOnce();
  });

  it('con el audio sonando, la caja no se va al renglón que suena mientras se corrige', async () => {
    fakeServer();
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
    await renderHarness(options());
    const list = screen.getByRole('list', { name: 'Transcripción por hablante' });
    // jsdom no mide: la caja muestra 100 px y el renglón de 0:20 está más abajo.
    const scrollTo = vi.fn();
    Object.defineProperty(list, 'clientHeight', { configurable: true, value: 100 });
    Object.defineProperty(list, 'scrollTo', { configurable: true, value: scrollTo });
    Object.defineProperty(row(2), 'offsetTop', { configurable: true, value: 500 });
    const audio = document.querySelector('audio');
    if (!audio) throw new Error('Sin reproductor.');

    fireEvent.click(pencil('0:00'));
    fireEvent.play(audio);
    fireEvent.click(screen.getByRole('button', { name: 'Escuchar desde 0:20' }));
    expect(scrollTo).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(textField());

    // Sin corregir, la caja sí sigue al renglón que suena.
    fireEvent.keyDown(textField(), { key: 'Escape' });
    await waitFor(() => {
      expect(scrollTo).toHaveBeenCalled();
    });
  });

  it('Ctrl+Enter (o ⌘+Enter) guarda; Enter sola no', async () => {
    const server = fakeServer();
    await renderHarness(options());
    fireEvent.click(pencil('0:20'));
    fireEvent.change(textField(), { target: { value: 'El viernes.' } });
    fireEvent.keyDown(textField(), { key: 'Enter' });
    expect(server.writes()).toHaveLength(0);
    fireEvent.keyDown(textField(), { key: 'Enter', metaKey: true });
    await waitFor(() => {
      expect(server.writes()).toHaveLength(1);
    });
    expect(server.writes()[0]?.body).toEqual({
      baseText: 'El jueves.',
      baseSpeaker: 'A',
      text: 'El viernes.',
    });
  });

  it('Esc y «Cancelar» cierran sin mandar nada', async () => {
    const server = fakeServer();
    await renderHarness(options());
    fireEvent.click(pencil('0:20'));
    fireEvent.change(textField(), { target: { value: 'Otra cosa.' } });
    fireEvent.keyDown(textField(), { key: 'Escape' });
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(within(row(2)).getByText('El jueves.')).toBeTruthy();
    expect(document.activeElement).toBe(pencil('0:20'));

    fireEvent.click(pencil('0:20'));
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(server.writes()).toHaveLength(0);
  });

  it('sin cambios (solo espacios de más) no manda nada', async () => {
    const server = fakeServer();
    await renderHarness(options());
    fireEvent.click(pencil('0:00'));
    fireEvent.change(textField(), { target: { value: ' Bueno. ' } });
    fireEvent.keyDown(textField(), { key: 'Enter', ctrlKey: true });
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(server.writes()).toHaveLength(0);
  });

  it('vacío se dice junto al texto y no se manda', async () => {
    const server = fakeServer();
    await renderHarness(options());
    fireEvent.click(pencil('0:00'));
    fireEvent.change(textField(), { target: { value: '   ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    expect(screen.getByRole('alert').textContent).toBe('El renglón no puede quedar vacío.');
    expect(textField().getAttribute('aria-invalid')).toBe('true');
    expect(server.writes()).toHaveLength(0);
    // Al escribir otra vez, el aviso se va.
    fireEvent.change(textField(), { target: { value: 'Bueno' } });
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('lo que rechaza el servidor (422, 409 audio_busy) se dice en línea', async () => {
    const server = fakeServer();
    server.replies.push(() =>
      Promise.resolve(
        json(
          {
            error: {
              code: 'invalid_segment_text',
              message: 'El renglón trae caracteres que no se pueden guardar; vuelve a escribirlo.',
              details: { field: 'text' },
            },
          },
          422,
        ),
      ),
    );
    await renderHarness(options());
    fireEvent.click(pencil('0:00'));
    fireEvent.change(textField(), { target: { value: 'Bueno, sí.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    expect((await screen.findByRole('alert')).textContent).toBe(
      'El renglón trae caracteres que no se pueden guardar; vuelve a escribirlo.',
    );
    // Sigue en modo edición con lo que escribió.
    expect(textField().value).toBe('Bueno, sí.');
  });
});

describe('corregir el hablante', () => {
  it('ofrece los hablantes del audio con su color y «Otra persona (C)»', async () => {
    const server = fakeServer();
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    const group = screen.getByRole('radiogroup', { name: 'Quién habla' });
    const choices = within(group).getAllByRole('radio');
    expect(choices.map((choice) => choice.textContent)).toEqual([
      'Hablante A',
      'Hablante B',
      'Otra persona (C)',
    ]);
    expect(choices[1]?.getAttribute('aria-checked')).toBe('true');
    expect(choices[0]?.querySelector('.color-3d')).toBeTruthy();

    // Las flechas cambian de hablante.
    fireEvent.keyDown(group, { key: 'ArrowRight' });
    expect(choices[2]?.getAttribute('aria-checked')).toBe('true');
    expect(document.activeElement).toBe(choices[2]);
    fireEvent.keyDown(group, { key: 'Enter', ctrlKey: true });
    await waitFor(() => {
      expect(server.writes()).toHaveLength(1);
    });
    expect(server.writes()[0]?.body).toEqual({
      baseText: '¿Ya llegó el polo?',
      baseSpeaker: 'B',
      speaker: 'C',
    });
  });
});

describe('alguien más lo cambió', () => {
  /** El 409 del servidor: el renglón dice ahora otro texto, con `speaker`. */
  function conflict(speaker = 'B') {
    return () =>
      Promise.resolve(
        json(
          {
            error: {
              code: 'segment_changed',
              message: 'Alguien más cambió este renglón mientras lo editabas.',
              details: { current_text: '¿Ya llegó el pollo, jefe?', current_speaker: speaker },
            },
          },
          409,
        ),
      );
  }

  it('dice lo que dice ahora; «Usar el mío» lo manda contra ese texto', async () => {
    const server = fakeServer();
    server.replies.push(conflict());
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    fireEvent.change(textField(), { target: { value: '¿Ya llegó el pollo?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));

    const notice = await screen.findByRole('alert');
    expect(notice.textContent).toContain(
      'Alguien más cambió este renglón mientras lo editabas. Esto es lo que dice ahora:',
    );
    expect(notice.textContent).toContain('¿Ya llegó el pollo, jefe?');
    // El hablante no cambió: no se menciona.
    expect(notice.textContent).not.toContain('Quién habla ahora');
    // Lo que escribió se queda.
    expect(textField().value).toBe('¿Ya llegó el pollo?');

    fireEvent.click(screen.getByRole('button', { name: 'Usar el mío de todos modos' }));
    await waitFor(() => {
      expect(server.writes()).toHaveLength(2);
    });
    expect(server.writes()[1]?.body).toEqual({
      baseText: '¿Ya llegó el pollo, jefe?',
      baseSpeaker: 'B',
      text: '¿Ya llegó el pollo?',
    });
  });

  it('si la otra persona también cambió el hablante, el aviso lo dice', async () => {
    const server = fakeServer();
    server.replies.push(conflict('A'));
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    fireEvent.change(textField(), { target: { value: '¿Ya llegó el pollo?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    const notice = await screen.findByRole('alert');
    expect(notice.textContent).toContain('Quién habla ahora: Hablante A.');
  });

  it('«Usar el mío» no regresa el hablante que la otra persona cambió', async () => {
    const server = fakeServer();
    server.replies.push(conflict('A'));
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    fireEvent.change(textField(), { target: { value: '¿Ya llegó el pollo?' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Usar el mío de todos modos' }));
    await waitFor(() => {
      expect(server.writes()).toHaveLength(2);
    });
    // Solo cambió el texto: el hablante se queda como lo dejó la otra persona.
    expect(server.writes()[1]?.body).toEqual({
      baseText: '¿Ya llegó el pollo, jefe?',
      baseSpeaker: 'A',
      text: '¿Ya llegó el pollo?',
    });
  });

  it('«Usar el mío» no regresa el texto que la otra persona cambió', async () => {
    const server = fakeServer();
    server.replies.push(conflict());
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    // La otra persona lo corrige mientras tanto; como en el servidor, el
    // texto nuevo ya no trae las palabras dudosas del de la máquina.
    const other = server.segments[1];
    if (other) Object.assign(other, { text: '¿Ya llegó el pollo, jefe?', doubts: [] });
    fireEvent.click(screen.getByRole('radio', { name: 'Otra persona (C)' }));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Usar el mío de todos modos' }));
    await waitFor(() => {
      expect(server.writes()).toHaveLength(2);
    });
    // Solo cambió el hablante: el texto se queda como lo dejó la otra persona.
    expect(server.writes()[1]?.body).toEqual({
      baseText: '¿Ya llegó el pollo, jefe?',
      baseSpeaker: 'B',
      speaker: 'C',
    });
    await waitFor(() => {
      // El texto de la otra persona, sin la duda de «polo?» de la máquina: al
      // cambiar el texto, el servidor la borró.
      expect(row(1).querySelector('p')?.textContent).toBe('¿Ya llegó el pollo, jefe?');
    });
  });

  it('con el aviso abierto, Ctrl+Enter usa el mío contra lo que dice ahora', async () => {
    const server = fakeServer();
    server.replies.push(conflict());
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    fireEvent.change(textField(), { target: { value: '¿Ya llegó el pollo?' } });
    fireEvent.keyDown(textField(), { key: 'Enter', ctrlKey: true });
    await screen.findByRole('alert');
    fireEvent.keyDown(textField(), { key: 'Enter', ctrlKey: true });
    await waitFor(() => {
      expect(server.writes()).toHaveLength(2);
    });
    // Contra lo que dice ahora: si fuera contra lo de antes, chocaría otra vez.
    expect(server.writes()[1]?.body).toEqual({
      baseText: '¿Ya llegó el pollo, jefe?',
      baseSpeaker: 'B',
      text: '¿Ya llegó el pollo?',
    });
  });

  it('«Descartar el mío» cierra sin mandar otra vez', async () => {
    const server = fakeServer();
    server.replies.push(conflict());
    await renderHarness(options());
    fireEvent.click(pencil('0:02'));
    fireEvent.change(textField(), { target: { value: 'Otra cosa.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Descartar el mío' }));
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(server.writes()).toHaveLength(1);
  });
});

describe('restaurar el original', () => {
  it('pregunta antes y regresa lo que escribió la máquina', async () => {
    const server = fakeServer([FIRST, EDITED]);
    const correction = options();
    await renderHarness(correction);
    fireEvent.click(
      screen.getByRole('button', { name: 'Restaurar original del renglón del minuto 0:02' }),
    );
    expect(server.writes()).toHaveLength(0);
    expect(
      screen.getByRole('group', { name: 'Confirmar: restaurar del renglón del minuto 0:02' }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Sí, restaurar' }));
    await waitFor(() => {
      expect(within(row(1)).queryByText('Corregido a mano')).toBeNull();
    });
    expect(server.writes()).toEqual([
      {
        method: 'POST',
        url: expect.stringMatching(/audios\/7\/segments\/1\/restore$/) as unknown,
        body: undefined,
      },
    ]);
    expect(within(row(1)).getByText('¿Ya llegó el polo?')).toBeTruthy();
    expect(correction.onCorrected).toHaveBeenCalledWith(1);
  });

  it('al restaurar, el foco regresa al lápiz de ese renglón', async () => {
    fakeServer([FIRST, EDITED]);
    await renderHarness(options());
    fireEvent.click(
      screen.getByRole('button', { name: 'Restaurar original del renglón del minuto 0:02' }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Sí, restaurar' }));
    await waitFor(() => {
      expect(within(row(1)).queryByText('Corregido a mano')).toBeNull();
    });
    await waitFor(() => {
      expect(document.activeElement).toBe(pencil('0:02'));
    });
  });

  it('apagado dice por qué y no pregunta', async () => {
    fakeServer([FIRST, EDITED]);
    await renderHarness(options('Se está volviendo a transcribir: se corrige cuando termine.'));
    const button = within(row(1)).getByRole('button', { name: /^Restaurar original/ });
    expect(button.getAttribute('aria-disabled')).toBe('true');
    expect(button.getAttribute('title')).toBe(
      'Se está volviendo a transcribir: se corrige cuando termine.',
    );
    fireEvent.click(button);
    expect(screen.queryByRole('group', { name: /^Confirmar/ })).toBeNull();
  });
});
