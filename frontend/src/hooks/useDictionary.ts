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
 * Desde la F9 también: el uso de cada palabra y las claves sugeridas
 * (`useDictionaryInsights`, que se vuelve a pedir con cada cambio del
 * diccionario porque cuelga de la misma llave), descartar una sugerida y
 * agregar varias palabras de golpe (`useAddKeywords`).
 *
 * No hace: no dibuja nada ni decide quién puede cambiar qué (el servidor).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  addKeyword,
  createTopic,
  deleteKeyword,
  deleteTopic,
  dismissSuggestion,
  getDictionary,
  getInsights,
  type Keyword,
  type KeywordDraft,
  shareKeyword,
  type TopicDraft,
  updateKeyword,
  updateTopic,
} from '../services/dictionary';
import { ApiError } from '../services/http';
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

/** El uso de cada palabra y las claves sugeridas por mis audios (F9). */
export function useDictionaryInsights() {
  return useQuery({
    // Cuelga de la llave del diccionario: cada cambio la vuelve a pedir.
    queryKey: [DICTIONARY_KEY, 'insights'],
    queryFn: ({ signal }) => getInsights(signal),
  });
}

/** Descarta una clave sugerida (solo para mí). */
export function useDismissSuggestion() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: (term: string) => dismissSuggestion(term),
    onSuccess: refresh,
  });
}

/** Lo que pasó al agregar varias palabras de golpe. */
export interface BulkResult {
  added: Keyword[];
  /** Las que ya estaban en el tema (el servidor dijo `keyword_taken`). */
  repeated: string[];
  /** La que falló por otra cosa, con su mensaje; ahí se detuvo. */
  failed: { term: string; message: string } | null;
}

/**
 * Agrega varias palabras a un tema, una tras otra (cada una queda en la
 * bitácora como si se hubiera escrito a mano). Una repetida se salta; con
 * cualquier otro error se detiene y dice hasta dónde llegó.
 */
export function useAddKeywords() {
  const refresh = useRefreshDictionary();
  return useMutation({
    mutationFn: async ({
      topicId,
      drafts,
      shared,
    }: {
      topicId: number;
      drafts: readonly KeywordDraft[];
      shared: boolean;
    }): Promise<BulkResult> => {
      const result: BulkResult = { added: [], repeated: [], failed: null };
      for (const draft of drafts) {
        try {
          result.added.push(await addKeyword(topicId, draft, shared));
        } catch (error) {
          if (error instanceof ApiError && error.code === 'keyword_taken') {
            result.repeated.push(draft.term);
            continue;
          }
          const message = error instanceof Error ? error.message : String(error);
          result.failed = { term: draft.term, message };
          break;
        }
      }
      return result;
    },
    // También si se detuvo a medias: lo que sí entró tiene que verse.
    onSettled: refresh,
  });
}
