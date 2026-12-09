// @vitest-environment jsdom
/**
 * Cambiar de persona en la misma pestaña no deja nada de la anterior
 * (Benji, 05/12/2026: el sistema es 100 % multiusuario).
 *
 * Detrás de Oráculo no hay «Salir» de por medio: si en la misma pestaña
 * llega la llave de otra persona, `/auth/me` responde otro usuario al volver
 * a preguntar (al regresar a la pestaña). Lo de la anterior (caché de
 * TanStack Query y lo que vive en memoria) se tiene que olvidar igual que
 * al salir. Solo datos simulados.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Me } from '../services/auth';
import { useLiveStore } from '../store/live';
import { useMe } from './useAuth';

const getMe = vi.hoisted(() => vi.fn<() => Promise<Me>>());
vi.mock('../services/auth', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../services/auth')>()),
  getMe,
}));

function person(username: string): Me {
  return { username, display_name: username, role: 'user', sections: [] } as unknown as Me;
}

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, ...renderHook(() => useMe(), { wrapper }) };
}

/** Deja en memoria lo que la persona anterior tenía abierto. */
function leaveTraces(client: QueryClient): void {
  client.setQueryData(['cases'], { items: [{ id: 7 }] });
  useLiveStore.getState().noteStage(41, 'transcribing');
}

describe('useMe', () => {
  beforeEach(() => {
    getMe.mockReset();
  });

  afterEach(() => {
    useLiveStore.setState(useLiveStore.getInitialState(), true);
  });

  it('si /auth/me responde otra persona, olvida todo lo de la anterior', async () => {
    let who = 'ana';
    getMe.mockImplementation(() => Promise.resolve(person(who)));
    const { client, result } = setup();
    await waitFor(() => {
      expect(result.current.data?.username).toBe('ana');
    });
    leaveTraces(client);

    who = 'beto';
    await act(async () => {
      await result.current.refetch();
    });

    await waitFor(() => {
      expect(result.current.data?.username).toBe('beto');
    });
    expect(client.getQueryData(['cases'])).toBeUndefined();
    expect(useLiveStore.getState().stages).toEqual({});
  });

  it('la misma persona al volver a la pestaña conserva lo que tenía', async () => {
    getMe.mockResolvedValue(person('ana'));
    const { client, result } = setup();
    await waitFor(() => {
      expect(result.current.data?.username).toBe('ana');
    });
    leaveTraces(client);

    await act(async () => {
      await result.current.refetch();
    });

    expect(client.getQueryData(['cases'])).toEqual({ items: [{ id: 7 }] });
    expect(useLiveStore.getState().stages).toEqual({ 41: 'transcribing' });
  });
});
