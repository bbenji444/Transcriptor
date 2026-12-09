/**
 * `LiveUpdates`: qué se vuelve a pedir con cada aviso, cómo se juntan y cómo
 * se reconecta (ADR-0007).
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
import { AUTOMATIC_KEY } from './useAutomaticLookups';
import { CASES_KEY } from './useCases';
import { CREDITS_KEY } from './useCredits';
import { LOOKUP_HISTORY_KEY } from './useLookupHistory';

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
  return { type: 'lookup', id: 1, mine: true, automatic: false, located: true, ...overrides };
}

function handlers() {
  return {
    invalidate: vi.fn<LiveHandlers['invalidate']>(),
    automaticArrived: vi.fn<LiveHandlers['automaticArrived']>(),
    teamChanged: vi.fn<LiveHandlers['teamChanged']>(),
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
  it('una consulta propia vuelve a pedir el historial, las carpetas y el saldo', () => {
    expect(keysFor(change({}))).toEqual([CASES_KEY, LOOKUP_HISTORY_KEY, CREDITS_KEY]);
  });

  it('una consulta propia de una automática también vuelve a pedir «Automáticas»', () => {
    expect(keysFor(change({ automatic: true }))).toEqual([
      CASES_KEY,
      LOOKUP_HISTORY_KEY,
      AUTOMATIC_KEY,
      CREDITS_KEY,
    ]);
  });

  it('una consulta ajena (superusuario) toca las carpetas y los saldos de «Accesos»', () => {
    expect(keysFor(change({ mine: false, automatic: true }))).toEqual([CASES_KEY, CREDITS_KEY]);
  });

  it('automáticas y carpetas', () => {
    expect(keysFor(change({ type: 'automatic' }))).toEqual([AUTOMATIC_KEY, CASES_KEY]);
    expect(keysFor(change({ type: 'automatic', mine: false }))).toEqual([CASES_KEY]);
    expect(keysFor(change({ type: 'case' }))).toEqual([CASES_KEY]);
  });
});

describe('LiveUpdates', () => {
  it('junta los avisos que llegan juntos en una sola vuelta', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, false, open);
    live.start();
    const source = FakeEventSource.last();
    source.emit('ready', '1-0');

    source.emit('change', '2-0', change({ id: 10 }));
    source.emit('change', '3-0', change({ id: 11, type: 'case' }));
    expect(calls.invalidate).not.toHaveBeenCalled();
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.invalidate).toHaveBeenCalledOnce();
    expect(new Set(calls.invalidate.mock.calls[0]?.[0])).toEqual(
      new Set([CASES_KEY, LOOKUP_HISTORY_KEY, CREDITS_KEY]),
    );
    live.stop();
  });

  it('cada automática propia se avisa (con o sin ubicación); las hechas a mano no', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, false, open);
    live.start();
    const source = FakeEventSource.last();

    source.emit('change', '2-0', change({ automatic: true }));
    source.emit('change', '3-0', change({ automatic: true, located: false }));
    source.emit('change', '4-0', change({ automatic: false }));

    expect(calls.automaticArrived).toHaveBeenCalledTimes(2);
    expect(calls.automaticArrived.mock.calls.map(([item]) => item.located)).toEqual([true, false]);
    expect(calls.teamChanged).not.toHaveBeenCalled();
    live.stop();
  });

  it('al superusuario le avisa que hay búsquedas nuevas del equipo', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, true, open);
    live.start();

    FakeEventSource.last().emit('change', '2-0', change({ mine: false }));

    expect(calls.teamChanged).toHaveBeenCalledOnce();
    live.stop();
  });

  it('ignora un aviso con forma rara', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, false, open);
    live.start();

    FakeEventSource.last().emit('change', '2-0', { type: 'otra', id: 'x' });
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.invalidate).not.toHaveBeenCalled();
    live.stop();
  });

  it('resync vuelve a pedir todo', () => {
    const calls = handlers();
    const live = new LiveUpdates(calls, true, open);
    live.start();

    FakeEventSource.last().emit('resync', '9-0');
    vi.advanceTimersByTime(INVALIDATE_WAIT_MS);

    expect(calls.invalidate).toHaveBeenCalledWith(LIVE_KEYS);
    expect(calls.teamChanged).toHaveBeenCalledOnce();
    live.stop();
  });

  it('si se cae, reconecta con espera creciente y con el último id', () => {
    const live = new LiveUpdates(handlers(), false, open);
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
    const live = new LiveUpdates(handlers(), false, open);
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
    const live = new LiveUpdates(calls, false, open);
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
    const live = new LiveUpdates(handlers(), false, open);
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
    const live = new LiveUpdates(handlers(), false, open);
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
    const live = new LiveUpdates(calls, false, open);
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
    const live = new LiveUpdates(handlers(), false, () => {
      throw new ReferenceError('EventSource is not defined');
    });

    live.start();

    expect(live.connected).toBe(false);
    live.stop();
  });
});
