// @vitest-environment jsdom
/**
 * `LiveUpdatesProvider`: con un aviso del servidor se vuelven a pedir las
 * listas de TanStack Query y se anota la etapa de cada audio (del
 * localizador, su ADR-0007).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AUDIOS_KEY, CASES_KEY, DICTIONARY_KEY } from '../hooks/liveKeys';
import { INVALIDATE_WAIT_MS } from '../hooks/liveUpdates';
import { CREDITS_KEY } from '../hooks/useCredits';
import { useLiveStore } from '../store/live';
import { LiveUpdatesProvider } from './LiveUpdatesProvider';

/** Un `EventSource` de mentira: la prueba manda los avisos. */
class FakeSource {
  closed = false;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, (event: MessageEvent) => void>();

  readonly url: string;

  constructor(url: string) {
    this.url = url;
  }

  addEventListener(type: string, listener: (event: MessageEvent) => void): void {
    this.listeners.set(type, listener);
  }

  close(): void {
    this.closed = true;
  }

  emit(type: string, id: string, data: unknown): void {
    this.listeners.get(type)?.(
      new MessageEvent(type, { data: JSON.stringify(data), lastEventId: id }),
    );
  }
}

let sources: FakeSource[] = [];
const open = (url: string) => {
  const source = new FakeSource(url);
  sources.push(source);
  return source as unknown as EventSource;
};

function mount() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  const view = render(
    <QueryClientProvider client={client}>
      <LiveUpdatesProvider open={open}>
        <p>Pantalla</p>
      </LiveUpdatesProvider>
    </QueryClientProvider>,
  );
  const [source] = sources;
  if (!source) throw new Error('No se abrió el flujo de avisos.');
  return { invalidate, view, source };
}

function invalidatedKeys(invalidate: { mock: { calls: unknown[][] } }): unknown[] {
  return invalidate.mock.calls.map((call) => (call[0] as { queryKey: unknown[] }).queryKey[0]);
}

beforeEach(() => {
  vi.useFakeTimers();
  sources = [];
  useLiveStore.setState(useLiveStore.getInitialState(), true);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('LiveUpdatesProvider', () => {
  it('un audio que avanza en el servidor se ve sin recargar', () => {
    const { invalidate, source } = mount();
    expect(source.url).toBe('/api/v1/events');

    act(() => {
      source.emit('change', '2-0', { type: 'audio', id: 40, mine: true, stage: 'analyzing' });
      vi.advanceTimersByTime(INVALIDATE_WAIT_MS);
    });

    expect(new Set(invalidatedKeys(invalidate))).toEqual(new Set([AUDIOS_KEY, CASES_KEY]));
    expect(useLiveStore.getState().stages).toEqual({ 40: 'analyzing' });
  });

  it('al terminar un audio también se vuelve a pedir el saldo', () => {
    const { invalidate, source } = mount();

    act(() => {
      source.emit('change', '2-0', { type: 'audio', id: 41, mine: true, stage: 'done' });
      vi.advanceTimersByTime(INVALIDATE_WAIT_MS);
    });

    expect(invalidatedKeys(invalidate)).toContain(CREDITS_KEY);
    expect(useLiveStore.getState().stages[41]).toBe('done');
  });

  it('un cambio del diccionario de otra persona vuelve a pedir el diccionario', () => {
    const { invalidate, source } = mount();

    act(() => {
      source.emit('change', '2-0', { type: 'dictionary', id: 3, mine: false, stage: '' });
      vi.advanceTimersByTime(INVALIDATE_WAIT_MS);
    });

    expect(invalidatedKeys(invalidate)).toEqual([DICTIONARY_KEY]);
    expect(useLiveStore.getState().stages).toEqual({});
  });

  it('al desmontarse (salir o cambiar de persona) cierra la conexión', () => {
    const { view, source } = mount();

    view.unmount();

    expect(source.closed).toBe(true);
  });
});
