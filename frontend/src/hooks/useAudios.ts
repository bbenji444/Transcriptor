/**
 * Los audios con TanStack Query (F3): los límites de subida, la lista por
 * páginas, la cola «En proceso», un audio con su texto, y renombrar, mover,
 * reintentar, borrar y subir. F4: su análisis y «Volver a analizar» (uno o
 * todos). F7: «Volver a transcribir».
 *
 * Las llaves empiezan con `AUDIOS_KEY` (`liveKeys.ts`): cada aviso en vivo
 * de un audio las vuelve a pedir, así la cola avanza sola. Quien ve una
 * carpeta compartida no recibe esos avisos (solo la dueña y el
 * superusuario): a esa persona le basta con que TanStack Query vuelva a
 * pedir al regresar a la ventana, y con el respaldo de cada minuto mientras
 * haya audios en la cola (`FALLBACK_REFRESH_MS`).
 *
 * Los límites usan otra llave a propósito: no cambian con los avisos.
 *
 * No hace: no dibuja nada ni sube por su cuenta (`hooks/uploadQueue.ts`).
 */
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import { useCallback } from 'react';

import {
  analyzeAllAudios,
  analyzeAudio,
  type Audio,
  type AudioFilters,
  type AudioPatch,
  deleteAudio,
  getAudio,
  getAudioLimits,
  listAudios,
  MAX_PAGE,
  retranscribeAudio,
  retryAudio,
  updateAudio,
} from '../services/audios';
import type { Me } from '../services/auth';
import { ApiError } from '../services/http';
import { isActive } from '../ui/audios';
import { useUploadsStore } from '../store/uploads';
import { AUDIOS_KEY, CASES_KEY } from './liveKeys';
import { ME_KEY } from './useAuth';
import { uploadQueue } from './uploadQueue';

/** La llave de los límites de subida (fuera de `AUDIOS_KEY`: no cambian con los avisos). */
export const AUDIO_LIMITS_KEY = ['audio-limits'] as const;
/**
 * Cada cuánto se vuelve a pedir lo que sigue en la cola si los avisos en
 * vivo no llegan (el mismo respaldo de un minuto de `hooks/liveUpdates.ts`).
 */
export const FALLBACK_REFRESH_MS = 60_000;
/** Cuántos de los más recientes se revisan para «En proceso» además de los de la cola. */
export const QUEUE_RECENT = 8;
/** Cuánto se queda en «En proceso» un audio que ya terminó (o falló). */
export const QUEUE_RECENT_MS = 24 * 60 * 60 * 1000;
/** Reintentos de una consulta que falló por la red (un 404 no se reintenta). */
const MAX_RETRIES = 2;

const NO_FILTERS: AudioFilters = { status: null, caseId: null, mine: true, q: '' };

/** No reintenta lo que no va a cambiar (no existe o no se puede ver). */
function retryUnlessMissing(count: number, error: Error): boolean {
  if (error instanceof ApiError && error.status !== null && error.status < 500) return false;
  return count < MAX_RETRIES;
}

/** Lo que se acepta al subir y los días que se guarda el archivo. */
export function useAudioLimits() {
  return useQuery({
    queryKey: AUDIO_LIMITS_KEY,
    queryFn: ({ signal }) => getAudioLimits(signal),
    staleTime: Infinity,
  });
}

/** La lista por páginas, del más nuevo al más viejo («Cargar más» = `fetchNextPage`). */
export function useAudioList(filters: AudioFilters) {
  return useInfiniteQuery({
    queryKey: [AUDIOS_KEY, 'list', filters],
    queryFn: ({ pageParam, signal }) => listAudios(filters, pageParam, signal),
    initialPageParam: null as number | null,
    getNextPageParam: (last) => last.nextBefore,
  });
}

/**
 * Los audios de «En proceso»: todos los míos que siguen en la cola, más los
 * más recientes que terminaron o fallaron hace poco (o que subió esta
 * pestaña), del más nuevo al más viejo.
 *
 * @param now Ahora (de `useNow`), para saber qué es «hace poco».
 */
export function useQueue(now: number) {
  const uploadedIds = useUploadsStore((state) => state.uploadedIds);
  const active = useQuery({
    queryKey: [AUDIOS_KEY, 'queue', 'active'],
    queryFn: ({ signal }) =>
      listAudios({ ...NO_FILTERS, status: 'active' }, null, signal, MAX_PAGE),
    refetchInterval: (query) =>
      (query.state.data?.items.length ?? 0) > 0 ? FALLBACK_REFRESH_MS : false,
  });
  const recent = useQuery({
    queryKey: [AUDIOS_KEY, 'queue', 'recent'],
    queryFn: ({ signal }) => listAudios(NO_FILTERS, null, signal, QUEUE_RECENT),
  });
  const byId = new Map<number, Audio>();
  for (const audio of recent.data?.items ?? []) {
    const finished = Date.parse(audio.finishedAt ?? audio.createdAt);
    if (
      isActive(audio.status) ||
      uploadedIds.includes(audio.id) ||
      now - finished < QUEUE_RECENT_MS
    ) {
      byId.set(audio.id, audio);
    }
  }
  // Lo de la cola manda: es la lista completa de lo que sigue en proceso.
  for (const audio of active.data?.items ?? []) byId.set(audio.id, audio);
  return {
    items: [...byId.values()].sort((a, b) => b.id - a.id),
    isPending: active.isPending || recent.isPending,
    error: active.error ?? recent.error,
  };
}

/**
 * Un audio con su texto y su análisis. Mientras siga en la cola o espere a
 * que lo vuelvan a analizar, se vuelve a pedir cada minuto de respaldo.
 */
export function useAudio(id: number) {
  return useQuery({
    queryKey: [AUDIOS_KEY, 'detail', id],
    queryFn: ({ signal }) => getAudio(id, signal),
    retry: retryUnlessMissing,
    refetchInterval: (query) => {
      const audio = query.state.data?.audio;
      if (!audio) return false;
      return isActive(audio.status) || audio.analysisRequested ? FALLBACK_REFRESH_MS : false;
    },
  });
}

/** Vuelve a pedir los audios y las carpetas (la cuenta de audios de cada una). */
function refreshAudios(client: QueryClient): Promise<unknown> {
  return Promise.all([
    client.invalidateQueries({ queryKey: [AUDIOS_KEY] }),
    client.invalidateQueries({ queryKey: [CASES_KEY] }),
  ]);
}

/** Renombra o mueve un audio propio. */
export function useUpdateAudio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: AudioPatch }) => updateAudio(id, patch),
    onSuccess: () => refreshAudios(client),
  });
}

/** Vuelve a poner en la cola un audio propio que falló. */
export function useRetryAudio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => retryAudio(id),
    onSuccess: () => refreshAudios(client),
  });
}

/**
 * Si quien usa la pantalla es superusuario, leído de lo ya cargado (sin
 * pedirlo): puede volver a analizar los audios de todos. Al cambiar de
 * persona se monta todo de nuevo (`App.tsx`).
 */
export function useIsSuperuser(): boolean {
  return useQueryClient().getQueryData<Me>(ME_KEY)?.role === 'superuser';
}

/** Pide volver a analizar un audio listo con el diccionario de hoy. */
export function useAnalyzeAudio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => analyzeAudio(id),
    onSuccess: () => refreshAudios(client),
  });
}

/**
 * Pide volver a transcribir un audio listo con el motor de hoy (F7). Al
 * salir bien vuelve a pedir lo mismo que «Reintentar»: el audio, la lista y
 * la cola (vuelve a «En proceso»).
 */
export function useRetranscribeAudio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => retranscribeAudio(id),
    onSuccess: () => refreshAudios(client),
  });
}

/** Pide volver a analizar todos los audios listos (los míos; al superusuario, los de todos). */
export function useAnalyzeAll() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => analyzeAllAudios(),
    onSuccess: () => refreshAudios(client),
  });
}

/** Borra un audio propio. */
export function useDeleteAudio() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => deleteAudio(id),
    onSuccess: (_result, id) => {
      // Que la vista abierta no vuelva a pedir un audio que ya no existe.
      client.removeQueries({ queryKey: [AUDIOS_KEY, 'detail', id] });
      return refreshAudios(client);
    },
  });
}

/**
 * Sube archivos ya revisados (de uno en uno) y, al terminar cada uno, vuelve
 * a pedir la cola.
 */
export function useStartUploads() {
  const client = useQueryClient();
  return useCallback(
    (files: readonly File[], caseId: number | null) => {
      void uploadQueue.enqueue(files, caseId, () => {
        void refreshAudios(client);
      });
    },
    [client],
  );
}
