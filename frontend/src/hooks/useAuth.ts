/**
 * La sesión de la persona con TanStack Query (ADR-0042 y ADR-0043).
 *
 * `useMe` dice quién entró: `null` si no hay sesión (la pantalla muestra
 * «Entrar»). Al entrar, salir o vencerse la sesión se **vacía toda la caché**:
 * en un equipo compartido, la siguiente persona no debe ver ni un dato de la
 * anterior.
 */
import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';

import { type Me, type Section, changePassword, getMe, logout } from '../services/auth';
import { ApiError, isSessionHeld, SESSION_EXPIRED_EVENT } from '../services/http';
import { useAutomaticDraftStore } from '../store/automaticDraft';
import { useCasesStore } from '../store/cases';
import { useCoincidenceRadiusStore } from '../store/coincidenceRadius';
import { useGlobeStore } from '../store/globe';
import { useLiveStore } from '../store/live';
import { useSessionStore } from '../store/session';

export const ME_KEY = ['auth', 'me'] as const;

/**
 * Cambia de persona (o a nadie) y borra todo lo demás de la caché.
 *
 * Primero se cambia `me` (la pantalla deja de mostrar el módulo) y después se
 * borra lo demás; `me` no se borra, solo se reemplaza, para que la pantalla
 * que lo observa se entere.
 */
function switchPerson(client: QueryClient, me: Me | null): void {
  client.setQueryData(ME_KEY, me);
  forgetPerson(client);
}

/**
 * Olvida lo de la persona anterior: la caché (menos `me`) y lo que vive en
 * memoria de la pestaña.
 *
 * Los almacenes de Zustand viven fuera de React: montar todo de nuevo
 * (`key` en `App.tsx`) no los vacía. Cada uno vuelve a como nació.
 */
function forgetPerson(client: QueryClient): void {
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== ME_KEY[0] });
  // La ubicación abierta en el globo y el historial eran de la persona anterior.
  useGlobeStore.getState().setTarget(null);
  useSessionStore.getState().clear();
  // Carpeta abierta y sus números a la vista, el número que «Automatizar»
  // dejó para el formulario, el radio de cada carpeta y las búsquedas
  // nuevas del equipo: también eran de la anterior.
  useCasesStore.setState(useCasesStore.getInitialState(), true);
  useAutomaticDraftStore.setState(useAutomaticDraftStore.getInitialState(), true);
  useCoincidenceRadiusStore.setState(useCoincidenceRadiusStore.getInitialState(), true);
  useLiveStore.setState(useLiveStore.getInitialState(), true);
}

async function meOrNull(signal?: AbortSignal): Promise<Me | null> {
  try {
    return await getMe(signal);
  } catch (error) {
    // Mientras copia su propia llave nueva, se queda quien estaba (holdSession).
    if (error instanceof ApiError && error.code === 'auth_required' && !isSessionHeld()) {
      return null;
    }
    throw error;
  }
}

/** Quién soy (`null` sin sesión). Escucha cuando la API dice que la sesión terminó. */
export function useMe() {
  const client = useQueryClient();
  useEffect(() => {
    const onExpired = () => {
      // Un 401 de /auth/me sin sesión es lo normal: solo cuenta si había alguien.
      if (client.getQueryData(ME_KEY)) switchPerson(client, null);
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
    };
  }, [client]);
  return useQuery({
    queryKey: ME_KEY,
    queryFn: async ({ signal }) => {
      const me = await meOrNull(signal);
      // Detrás de Oráculo no hay «Salir» de por medio: si en esta pestaña
      // ya entra otra persona (otra llave), lo de la anterior se olvida
      // igual que al salir (Benji, 05/12/2026: 100 % multiusuario).
      const before = client.getQueryData<Me | null>(ME_KEY);
      if (before && before.username !== me?.username) forgetPerson(client);
      return me;
    },
    retry: false,
    staleTime: Infinity,
    // Al volver a la pestaña se pregunta otra vez quién es: si ya se salió de
    // Oráculo en otra pestaña, la pantalla se cierra en ese momento (ADR-0123).
    refetchOnWindowFocus: 'always',
  });
}

/**
 * Para el último paso del ingreso: deja entrar a la persona que respondió la
 * API (y olvida todo lo de la anterior).
 */
/**
 * Usuario de quien usa la pantalla, leído de lo ya cargado (sin pedirlo).
 *
 * Returns:
 *   El `username`, o `null` si todavía no se sabe quién entró.
 */
export function useSignedInUsername(): string | null {
  return useQueryClient().getQueryData<Me>(ME_KEY)?.username ?? null;
}

/**
 * Si el rol de quien usa la pantalla tiene una sección, leído de lo ya
 * cargado (sin pedirlo). Al cambiar de persona se monta todo de nuevo
 * (`App.tsx`), así que no hace falta escuchar cambios.
 *
 * Returns:
 *   `false` también si todavía no se sabe quién entró.
 */
export function useHasSection(section: Section): boolean {
  return useQueryClient().getQueryData<Me>(ME_KEY)?.sections.includes(section) ?? false;
}

export function useOpenSession(): (me: Me) => void {
  const client = useQueryClient();
  return (me) => {
    switchPerson(client, me);
  };
}

/** Cambiar mi contraseña (las demás sesiones de la persona se cierran). */
export function useChangePassword() {
  return useMutation({
    mutationFn: ({ current, next }: { current: string; next: string }) =>
      changePassword(current, next),
  });
}

/** Salir: cierra la sesión y olvida todo lo cargado. */
export function useLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: logout,
    onSettled: () => {
      switchPerson(client, null);
    },
  });
}
