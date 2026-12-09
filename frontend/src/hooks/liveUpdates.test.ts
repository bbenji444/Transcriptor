/**
 * `LiveUpdates`: qué se vuelve a pedir con cada aviso, cómo se juntan y cómo
 * se reconecta (del localizador, su ADR-0007).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { LiveChange } from '../services/events';
import {
  HIDDEN_CLOSE_MS,
  INVALIDATE_WAIT_MS,
  keysFor,
  LIVE_KEYS,
  type LiveHandlers,
  LiveUpdates,
  RECONNECT_FIRST_MS,
  RECONNECT_MAX_MS,
} from './liveUpdates';
import { AUDIOS_KEY, CASES_KEY, DICTIONARY_KEY } from './liveKeys';
import { CREDITS_KEY } from './useCredits';

/** Un `EventSource` de mentira: la prueba manda los eventos. */
class FakeEventSource {
  static opened: FakeEventSource[] = [];
  closed = false;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, ((event: MessageEvent) => void)[]>();

  readonly url: string;

  constructor(url: string) {
    this.url = url;
    FakeEventSource.opened.push(this);
  }

  addEventListener(type: string, listener: (event: MessageEvent) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  close(): void {
    this.closed = true;
  }

  emit(type: string, id: string, data: unknown = {}): void {
    const event = new MessageEvent(type, { data: JSON.stringify(data), lastEventId: id });
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }

  fail(): void {
    this.onerror?.();
  }

  static last(): FakeEventSource {
    const last = FakeEventSource.opened.at(-1);
    if (!last) throw new Error('No se abrió ningún flujo.');
    return last;
  }
}

const open = (url: string) => new FakeEventSource(url) as unknown as EventSource;

function change(overrides: Partial<LiveChange>): LiveChange {
  return { type: 'audio', id: 1, mine: true, stage: 'transcribing', ...overrides };
}

function handlers() {
  return {
    invalidate: vi.fn<LiveHandlers['invalidate']>(),
    audioStage: vi.fn<LiveHandlers['audioStage']>(),
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  FakeEventSource.opened = [];
});

afterEach(() => {
  vi.useRealTimers();
});

describe('keysFor', () => {
  it('un audio que avanza vuelve a pedir los audios y las carpetas', () => {
    expect(keysFor(change({}))).toEqual([AUDIOS_KEY, CASES_KEY]);
  });

  it('un audio que termina también vuelve a pedir el saldo (se cobró)', () => {
    expect(keysFor(change({ stage: 'done' }))).toEqual([AUDIOS_KEY, CASES_KEY, CREDITS_KEY]);
  });

  it('carpetas y diccionario', () => {
    expect(keysFor(change({ type: 'case', stage: '' }))).toEqual([CASES_KEY]);
    expect(keysFor(change({ type: 'dictionary', stage: '', mine: false }))).toEqual([
      DICTIONARY_KEY,
    ]);
  });
});

describe('LiveUpdates', () => {
  it('junta los avisos que llegan juntos en una sola vuelta', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();
    const source = FakeEventSource.last();
    source.emit('ready', '1-0');

    source.emit('change', '2-0', change({ id: 10 }));
    source.emit('change', '3-0', change({ id: 11, type: 'case' }));
    expect(calls.invalidate).not.toHaveBeenCalled();
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.invalidate).toHaveBeenCalledOnce();
    expect(new Set(calls.invalidate.mock.calls[0]?.[0])).toEqual(new Set([AUDIOS_KEY, CASES_KEY]));
    live.stop();
  });

  it('cada etapa de un audio se anota; una carpeta no', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();
    const source = FakeEventSource.last();

    source.emit('change', '2-0', change({ stage: 'queued' }));
    source.emit('change', '3-0', change({ stage: 'done' }));
    source.emit('change', '4-0', change({ type: 'case', stage: '' }));

    expect(calls.audioStage.mock.calls.map(([item]) => item.stage)).toEqual(['queued', 'done']);
    live.stop();
  });

  it('una etapa rara se lee como vacía y no se anota', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();

    FakeEventSource.last().emit('change', '2-0', { type: 'audio', id: 3, stage: 'volando' });
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.audioStage).not.toHaveBeenCalled();
    expect(calls.invalidate).toHaveBeenCalledOnce();
    live.stop();
  });

  it('ignora un aviso con forma rara', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();

    FakeEventSource.last().emit('change', '2-0', { type: 'otra', id: 'x' });
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.invalidate).not.toHaveBeenCalled();
    live.stop();
  });

  it('resync vuelve a pedir todo', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();

    FakeEventSource.last().emit('resync', '9-0');
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.invalidate).toHaveBeenCalledWith(LIVE_KEYS);
    live.stop();
  });

  it('si se cae, reconecta con espera creciente y con el último id', () => {
    const live = new LiveUpdates(handlers(), open);
    live.start();
    const first = FakeEventSource.last();
    first.emit('ready', '5-0');
    first.emit('change', '6-0', change({}));

    first.fail();
    expect(first.closed).toBe(true);
    vi.advanceTimersByTime(RECONNECT_FIRST_MS - 1);
    expect(FakeEventSource.opened).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeEventSource.last().url).toBe('/api/v1/events?after=6-0');

    // Sigue caído: cada vez espera el doble.
    FakeEventSource.last().fail();
    vi.advanceTimersByTime(RECONNECT_FIRST_MS * 2 - 1);
    expect(FakeEventSource.opened).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeEventSource.opened).toHaveLength(3);

    // Al conectar, la espera vuelve a empezar.
    FakeEventSource.last().emit('ready', '6-0');
    FakeEventSource.last().fail();
    vi.advanceTimersByTime(RECONNECT_FIRST_MS);
    expect(FakeEventSource.opened).toHaveLength(4);
    live.stop();
  });

  it('la espera no pasa del tope', () => {
    const live = new LiveUpdates(handlers(), open);
    live.start();
    for (let attempt = 0; attempt < 12; attempt += 1) {
      FakeEventSource.last().fail();
      vi.advanceTimersByTime(RECONNECT_MAX_MS);
    }

    expect(FakeEventSource.opened).toHaveLength(13);
    live.stop();
  });

  it('si nunca supo desde dónde seguir, al conectar vuelve a pedir todo', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();
    FakeEventSource.last().fail();
    vi.advanceTimersByTime(RECONNECT_FIRST_MS);

    FakeEventSource.last().emit('ready', '3-0');
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(FakeEventSource.last().url).toBe('/api/v1/events');
    expect(calls.invalidate).toHaveBeenCalledWith(LIVE_KEYS);
    live.stop();
  });

  it('con la pestaña oculta un rato se cierra y al volver se pone al día', () => {
    const live = new LiveUpdates(handlers(), open);
    live.start();
    FakeEventSource.last().emit('ready', '7-0');

    live.setVisible(false);
    vi.advanceTimersByTime(HIDDEN_CLOSE_MS);
    expect(live.connected).toBe(false);
    expect(FakeEventSource.last().closed).toBe(true);

    live.setVisible(true);
    expect(live.connected).toBe(true);
    expect(FakeEventSource.last().url).toBe('/api/v1/events?after=7-0');
    live.stop();
  });

  it('un cambio rápido de pestaña no cierra la conexión', () => {
    const live = new LiveUpdates(handlers(), open);
    live.start();

    live.setVisible(false);
    vi.advanceTimersByTime(HIDDEN_CLOSE_MS - 1);
    live.setVisible(true);
    vi.advanceTimersByTime(HIDDEN_CLOSE_MS);

    expect(FakeEventSource.opened).toHaveLength(1);
    expect(live.connected).toBe(true);
    live.stop();
  });

  it('al detenerse cierra y ya no reconecta ni pide nada', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, open);
    live.start();
    const source = FakeEventSource.last();
    source.emit('change', '2-0', change({}));

    live.stop();
    source.fail();
    vi.advanceTimersByTime(RECONNECT_MAX_MS);

    expect(source.closed).toBe(true);
    expect(FakeEventSource.opened).toHaveLength(1);
    expect(calls.invalidate).not.toHaveBeenCalled();
  });

  it('sin EventSource en el navegador no rompe nada', () => {
    const live = new LiveUpdates(handlers(), () => {
      throw new ReferenceError('EventSource is not defined');
    });

    live.start();

    expect(live.connected).toBe(false);
    live.stop();
  });
});
