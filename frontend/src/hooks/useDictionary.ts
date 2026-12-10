/**
 * El diccionario con TanStack Query (F4): los temas con sus palabras, y
 * crear, cambiar, borrar y pasar al equipo.
 *
 * La llave es `DICTIONARY_KEY` (`liveKeys.ts`): el aviso en vivo
 * `dictionary` (alguien cambió el diccionario) la vuelve a pedir, y cada
 * cambio propio también. Se pide de nuevo al volver a la ventana (lo normal
 * de TanStack Query), por si los avisos no llegan.
 *
 * Cambiar el diccionario no vuelve a analizar los audios: eso lo ofrece la
 * pantalla con `useAnalyzeAll` (`hooks/useAudios.ts`).
 *
 * No hace: no dibuja nada ni decide quién puede cambiar qué (el servidor).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  addKeyword,
  createTopic,
  deleteKeyword,
  deleteTopic,
  getDictionary,
  type KeywordDraft,
  shareKeyword,
  type TopicDraft,
  updateKeyword,
  updateTopic,
} from '../services/dictionary';
import { DICTIONARY_KEY } from './liveKeys';

/** El diccionario que veo. */
export function useDictionary() {
  return useQuery({
    queryKey: [DICTIONARY_KEY],
    queryFn: ({ signal }) => getDictionary(signal),
  });
}

function useRefreshDictionary() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: [DICTIONARY_KEY] });
}

/** Crea un tema (del equipo solo si lo pide un superusuario). */
export function useCreateTopic() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: ({ draft, shared }: { draft: TopicDraft; shared: boolean }) =>
      createTopic(draft, shared),
    onSuccess: refresh,
  });
}

/** Cambia el nombre y el color de un tema. */
export function useUpdateTopic() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: ({ id, draft }: { id: number; draft: TopicDraft }) => updateTopic(id, draft),
    onSuccess: refresh,
  });
}

/** Borra un tema con sus palabras. */
export function useDeleteTopic() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: (id: number) => deleteTopic(id),
    onSuccess: refresh,
  });
}

/** Agrega una palabra, frase o clave a un tema. */
export function useAddKeyword() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: ({
      topicId,
      draft,
      shared,
    }: {
      topicId: number;
      draft: KeywordDraft;
      shared: boolean;
    }) => addKeyword(topicId, draft, shared),
    onSuccess: refresh,
  });
}

/** Cambia una palabra. */
export function useUpdateKeyword() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: ({ id, draft }: { id: number; draft: KeywordDraft }) => updateKeyword(id, draft),
    onSuccess: refresh,
  });
}

/** Borra una palabra. */
export function useDeleteKeyword() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: (id: number) => deleteKeyword(id),
    onSuccess: refresh,
  });
}

/** Pasa al equipo una palabra personal (solo superusuario). */
export function useShareKeyword() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: (id: number) => shareKeyword(id),
    onSuccess: refresh,
  });
}
