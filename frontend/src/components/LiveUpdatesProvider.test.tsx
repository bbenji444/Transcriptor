// @vitest-environment jsdom
/**
 * `LiveUpdatesProvider`: con un aviso del servidor se vuelven a pedir las
 * listas de TanStack Query, sube el globito del historial y, a un
 * superusuario, se le avisa de búsquedas nuevas del equipo (ADR-0007).
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { INVALIDATE_WAIT_MS } from '../hooks/liveUpdates';
import { AUTOMATIC_KEY } from '../hooks/useAutomaticLookups';
import { CASES_KEY } from '../hooks/useCases';
import { CREDITS_KEY } from '../hooks/useCredits';
import { LOOKUP_HISTORY_KEY } from '../hooks/useLookupHistory';
import type { LookupResult } from '../services/lookups';
import { useLiveStore } from '../store/live';
import { unseenArrivals, useSessionStore } from '../store/session';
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

// Una consulta simulada (número de prueba, coordenadas junto al Zócalo).
function found(lookupId: number): LookupResult {
  return {
    lookupId,
    status: 'found',
    query: '5550008888',
    source: 'fuente_a',
    cellId: null,
    lac: null,
    mcc: null,
    mnc: null,
    imei: null,
    deviceModel: null,
    lat: 19.43,
    lng: -99.13,
    radiusM: null,
    externalUrl: null,
  };
}

const findLookup = vi.fn((lookupId: number) =>
  Promise.resolve<LookupResult | null>(found(lookupId)),
);

function mount(superuser: boolean) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  const view = render(
    <QueryClientProvider client={client}>
      <LiveUpdatesProvider superuser={superuser} open={open} findLookup={findLookup}>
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
  findLookup.mockClear();
  useSessionStore.getState().clear();
  useLiveStore.getState().teamSeen();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('LiveUpdatesProvider', () => {
  it('una automática que corrió en el servidor aparece sin recargar', () => {
    const { invalidate, source } = mount(false);
    expect(source.url).toBe('/api/v1/events');

    act(() => {
      source.emit('change', '2-0', {
        type: 'lookup',
        id: 40,
        mine: true,
        automatic: true,
        located: true,
      });
      vi.advanceTimersByTime(INVALIDATE_WAIT_MS);
    });

    expect(new Set(invalidatedKeys(invalidate))).toEqual(
      new Set([CASES_KEY, LOOKUP_HISTORY_KEY, AUTOMATIC_KEY, CREDITS_KEY]),
    );
    expect(unseenArrivals(useSessionStore.getState())).toBe(1);
    expect(useLiveStore.getState().teamNews).toBe(0);
  });

  it('el resultado de una automática sale en «Localizar» sin mover lo elegido (Benji, 04/12/2026)', async () => {
    useSessionStore.getState().recall(found(7));
    useSessionStore.getState().select(7);
    const { source } = mount(false);

    await act(async () => {
      source.emit('change', '2-0', {
        type: 'lookup',
        id: 42,
        mine: true,
        automatic: true,
        located: false,
      });
      await Promise.resolve();
    });

    expect(findLookup).toHaveBeenCalledWith(42);
    const state = useSessionStore.getState();
    expect(state.selectedIds).toEqual([7, 42]);
    expect(state.selectedId).toBe(7);
    expect(state.openId).toBe(7);
    expect(state.history.some((item) => item.lookupId === 42)).toBe(true);
    // Sin ubicación no sube el globito.
    expect(unseenArrivals(state)).toBe(0);
  });

  it('una consulta hecha a mano no se busca otra vez', () => {
    const { source } = mount(false);

    act(() => {
      source.emit('change', '2-0', {
        type: 'lookup',
        id: 43,
        mine: true,
        automatic: false,
        located: true,
      });
    });

    expect(findLookup).not.toHaveBeenCalled();
  });

  it('al superusuario le avisa de las búsquedas nuevas del equipo', () => {
    const { source } = mount(true);

    act(() => {
      source.emit('change', '2-0', {
        type: 'lookup',
        id: 41,
        mine: false,
        automatic: false,
        located: true,
      });
    });

    expect(useLiveStore.getState().teamNews).toBe(1);
    // No es suya: su globito no sube.
    expect(unseenArrivals(useSessionStore.getState())).toBe(0);
  });

  it('al desmontarse (salir o cambiar de persona) cierra la conexión', () => {
    const { view, source } = mount(false);

    view.unmount();

    expect(source.closed).toBe(true);
  });
});
