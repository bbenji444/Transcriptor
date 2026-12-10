/**
 * Las carpetas de casos con TanStack Query (F3): la lista, una carpeta, con
 * quién se puede compartir, y crear, editar, compartir y borrar.
 *
 * Escrito de nuevo con la forma del `useCases.ts` del localizador (lo suyo
 * eran números con trayecto). Las llaves empiezan con `CASES_KEY`
 * (`liveKeys.ts`): los avisos en vivo de carpetas y de audios (la cuenta de
 * audios) las vuelven a pedir.
 *
 * No hace: no dibuja nada ni decide quién puede cambiar qué (el servidor).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  type CaseDraft,
  type CaseStatus,
  createCase,
  deleteCase,
  getCase,
  listCases,
  listSharePeople,
  shareCase,
  updateCase,
} from '../services/cases';
import { ApiError } from '../services/http';
import { AUDIOS_KEY, CASES_KEY } from './liveKeys';

/** Reintentos de una consulta que falló por la red (un 404 no se reintenta). */
const MAX_RETRIES = 2;

function retryUnlessMissing(count: number, error: Error): boolean {
  if (error instanceof ApiError && error.status !== null && error.status < 500) return false;
  return count < MAX_RETRIES;
}

/**
 * Las carpetas que veo.
 *
 * @param mine Solo las propias (para subir o mover un audio: el servidor
 *   solo deja usar carpetas propias).
 */
export function useCases(mine = false) {
  return useQuery({
    queryKey: [CASES_KEY, 'list', mine],
    queryFn: ({ signal }) => listCases(mine, signal),
  });
}

/** Una carpeta. */
export function useCase(id: number) {
  return useQuery({
    queryKey: [CASES_KEY, 'detail', id],
    queryFn: ({ signal }) => getCase(id, signal),
    retry: retryUnlessMissing,
  });
}

/** Con quién se puede compartir (sin una misma). */
export function useSharePeople(enabled: boolean) {
  return useQuery({
    queryKey: [CASES_KEY, 'people'],
    queryFn: ({ signal }) => listSharePeople(signal),
    enabled,
  });
}

function useRefreshCases() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: [CASES_KEY] });
}

export function useCreateCase() {
  const refresh = useRefreshCases();
  return useMutation({
    mutationFn: (draft: CaseDraft) => createCase(draft),
    onSuccess: refresh,
  });
}

export function useUpdateCase() {
  const refresh = useRefreshCases();
  return useMutation({
    mutationFn: ({ id, draft }: { id: number; draft: CaseDraft & { status: CaseStatus } }) =>
      updateCase(id, draft),
    onSuccess: refresh,
  });
}

export function useShareCase() {
  const refresh = useRefreshCases();
  return useMutation({
    mutationFn: ({ id, userIds }: { id: number; userIds: readonly number[] }) =>
      shareCase(id, userIds),
    onSuccess: refresh,
  });
}

/** Borra una carpeta: sus audios quedan sueltos (por eso también se vuelven a pedir). */
export function useDeleteCase() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => deleteCase(id),
    onSuccess: (_result, id) => {
      client.removeQueries({ queryKey: [CASES_KEY, 'detail', id] });
      return Promise.all([
        client.invalidateQueries({ queryKey: [CASES_KEY] }),
        client.invalidateQueries({ queryKey: [AUDIOS_KEY] }),
      ]);
    },
  });
}
