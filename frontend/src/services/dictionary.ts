/**
 * El diccionario (F4, ADR-0003): los temas y sus palabras, frases y claves
 * («el pollo» = cocaína) que se buscan en cada audio.
 *
 * Dos niveles: lo **del equipo** (lo usan todos y solo un superusuario lo
 * cambia) y lo **personal** de cada analista («Mis claves»: solo esa persona
 * lo ve y solo se busca en sus audios). Cada elemento dice si quien pide lo
 * puede cambiar (`canEdit`), para no ofrecer lo que la API va a rechazar.
 *
 * El contrato con el servidor (`backend/app/api/v1/dictionary.py`), en
 * camelCase y con `Cache-Control: no-store`:
 *
 * - `GET    dictionary` → `{items, colors, canEditShared}`;
 * - `POST   dictionary/topics` `{name, color, shared}` → el tema (201);
 * - `PATCH  dictionary/topics/{id}` `{name, color}` → el tema;
 * - `DELETE dictionary/topics/{id}` → 204 (con todas sus palabras);
 * - `POST   dictionary/topics/{id}/keywords` `{term, meaning, kind, shared}`
 *   → la palabra (201);
 * - `PATCH  dictionary/keywords/{id}` `{term, meaning, kind}` → la palabra;
 * - `DELETE dictionary/keywords/{id}` → 204;
 * - `POST   dictionary/keywords/{id}/share` → la palabra, ya del equipo
 *   (solo superusuario y solo si `canShare`);
 * - `GET    dictionary/insights` (F9) → `{usage, suggestions}`: en cuántos
 *   de mis audios salió cada palabra y las claves sugeridas por los audios
 *   ya analizados que no he agregado ni descartado;
 * - `POST   dictionary/suggestions/dismiss` `{term}` → 204 (solo para mí).
 *
 * Errores: 409 `keyword_taken` y `topic_name_taken`; 403
 * `dictionary_forbidden`; 404 `dictionary_not_found`; 422
 * `invalid_dictionary` con `details.field` (`name`, `color`, `term`,
 * `meaning`, `kind`, `shared`) para poner el mensaje junto a su campo
 * (`fieldOf`).
 *
 * Cambiar el diccionario no vuelve a analizar los audios: eso es
 * `analyzeAllAudios` (`services/audios.ts`).
 *
 * Lo usa `hooks/useDictionary.ts`. No hace: no decide quién puede cambiar
 * qué (lo decide el servidor) ni busca las palabras en el texto.
 */
import { apiUrl } from '../config/api';
import { ApiError, badFormat, requestJson } from './http';

/** Qué es la entrada (solo para mostrarla; se busca igual). */
export type KeywordKind = 'word' | 'phrase' | 'code';

/** Los tipos, en el orden del selector (la clave primero: es lo que más se agrega). */
export const KEYWORD_KINDS: readonly KeywordKind[] = ['code', 'word', 'phrase'];

/** Los colores de los temas (`TOPIC_COLORS` de `domain/dictionary.py`). */
export const TOPIC_COLORS: readonly string[] = ['violet', 'amber', 'red', 'green', 'cyan', 'slate'];

/** El color de un tema nuevo (`DEFAULT_TOPIC_COLOR`): los propios van en cian. */
export const DEFAULT_TOPIC_COLOR = 'cyan';

/** Largo máximo del nombre de un tema (`MAX_TOPIC_NAME_CHARS`). */
export const TOPIC_NAME_MAX_CHARS = 60;
/** Largo máximo de una palabra, frase o clave (`MAX_TERM_CHARS`). */
export const TERM_MAX_CHARS = 80;
/** Largo máximo del significado (`MAX_MEANING_CHARS`). */
export const MEANING_MAX_CHARS = 200;

/** Una palabra, frase o clave de un tema. */
export interface Keyword {
  id: number;
  topicId: number;
  /** Como se escribió («el pollo»). */
  term: string;
  /** Qué significa («Cocaína»), o vacío. */
  meaning: string;
  kind: KeywordKind;
  /** Del equipo (la usan todos) o personal. */
  shared: boolean;
  /** Si la agregó quien está viendo (y es personal). */
  mine: boolean;
  canEdit: boolean;
  /** Un superusuario la puede pasar al equipo (personal, en un tema del equipo). */
  canShare: boolean;
  /** Quién la agregó («Sistema» para las de inicio). */
  createdByName: string;
  /** Cuándo (ISO 8601). */
  createdAt: string;
}

/** Un tema con las palabras que ve quien pide. */
export interface Topic {
  id: number;
  name: string;
  /** Uno de `TOPIC_COLORS`. */
  color: string;
  /** Del equipo o personal. */
  shared: boolean;
  /** Si es un tema personal de quien está viendo. */
  mine: boolean;
  /** De quién es, si es personal (vacío si es del equipo). */
  ownerName: string;
  canEdit: boolean;
  keywords: Keyword[];
}

/** El diccionario que ve quien pide. */
export interface Dictionary {
  topics: Topic[];
  /** Los colores que se pueden elegir. */
  colors: string[];
  /** Si puede cambiar lo del equipo (superusuario). */
  canEditShared: boolean;
}

/** Lo que se escribe de un tema. */
export interface TopicDraft {
  name: string;
  color: string;
}

/** Lo que se escribe de una palabra. */
export interface KeywordDraft {
  term: string;
  meaning: string;
  kind: KeywordKind;
}

/** Los campos que la API puede señalar en un error (`details.field`). */
export type DictionaryField = 'name' | 'color' | 'term' | 'meaning' | 'kind' | 'shared';

const FIELDS: readonly string[] = ['name', 'color', 'term', 'meaning', 'kind', 'shared'];
const KINDS: readonly string[] = KEYWORD_KINDS;
const BASE = 'dictionary';

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1;
}

function textOr(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

/**
 * Revisa la forma de una palabra.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseKeyword(body: unknown): Keyword {
  if (!isObject(body)) throw badFormat();
  const { id, topicId, term, kind, createdAt } = body;
  if (!isId(id) || !isId(topicId) || typeof term !== 'string') throw badFormat();
  if (typeof kind !== 'string' || !KINDS.includes(kind)) throw badFormat();
  if (typeof createdAt !== 'string') throw badFormat();
  return {
    id,
    topicId,
    term,
    meaning: textOr(body.meaning),
    kind: kind as KeywordKind,
    shared: body.shared === true,
    mine: body.mine === true,
    canEdit: body.canEdit === true,
    canShare: body.canShare === true,
    createdByName: textOr(body.createdByName),
    createdAt,
  };
}

/**
 * Revisa la forma de un tema.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseTopic(body: unknown): Topic {
  if (!isObject(body)) throw badFormat();
  const { id, name, color, keywords } = body;
  if (!isId(id) || typeof name !== 'string' || typeof color !== 'string') throw badFormat();
  if (!Array.isArray(keywords)) throw badFormat();
  return {
    id,
    name,
    color,
    shared: body.shared === true,
    mine: body.mine === true,
    ownerName: textOr(body.ownerName),
    canEdit: body.canEdit === true,
    keywords: keywords.map(parseKeyword),
  };
}

/**
 * Revisa la forma del diccionario.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseDictionary(body: unknown): Dictionary {
  if (!isObject(body) || !Array.isArray(body.items)) throw badFormat();
  const colors = Array.isArray(body.colors)
    ? body.colors.filter((color): color is string => typeof color === 'string')
    : [];
  return {
    topics: body.items.map(parseTopic),
    colors: colors.length > 0 ? colors : [...TOPIC_COLORS],
    canEditShared: body.canEditShared === true,
  };
}

/**
 * El campo al que se refiere un error de la API, para poner su mensaje
 * junto a él.
 *
 * - 422 con `details.field`: ese campo;
 * - 409 `keyword_taken`: la palabra; 409 `topic_name_taken`: el nombre;
 * - lo demás (sin permiso, ya no existe, sin red): ninguno (va arriba).
 */
export function fieldOf(error: unknown): DictionaryField | null {
  if (!(error instanceof ApiError)) return null;
  if (error.code === 'keyword_taken') return 'term';
  if (error.code === 'topic_name_taken') return 'name';
  const field = error.details.field;
  return typeof field === 'string' && FIELDS.includes(field) ? (field as DictionaryField) : null;
}

function topicPath(id: number, rest = ''): string {
  return apiUrl(`${BASE}/topics/${encodeURIComponent(String(id))}${rest}`);
}

function keywordPath(id: number, rest = ''): string {
  return apiUrl(`${BASE}/keywords/${encodeURIComponent(String(id))}${rest}`);
}

/** El diccionario: los temas del equipo y los míos (al superusuario, también los de los demás). */
export async function getDictionary(signal?: AbortSignal): Promise<Dictionary> {
  return parseDictionary(await requestJson(apiUrl(BASE), { signal }));
}

/**
 * Crea un tema.
 *
 * @param shared Del equipo (solo un superusuario; si no, 403).
 * @throws {ApiError} 409 `topic_name_taken`, 422 con el campo.
 */
export async function createTopic(draft: TopicDraft, shared: boolean): Promise<Topic> {
  return parseTopic(
    await requestJson(apiUrl(`${BASE}/topics`), {
      method: 'POST',
      body: { name: draft.name, color: draft.color, shared },
    }),
  );
}

/** Cambia el nombre y el color de un tema. */
export async function updateTopic(id: number, draft: TopicDraft): Promise<Topic> {
  return parseTopic(
    await requestJson(topicPath(id), {
      method: 'PATCH',
      body: { name: draft.name, color: draft.color },
    }),
  );
}

/** Borra un tema con todas sus palabras (los audios ya analizados conservan lo hallado). */
export async function deleteTopic(id: number): Promise<void> {
  await requestJson(topicPath(id), { method: 'DELETE' });
}

/**
 * Agrega una palabra, frase o clave a un tema.
 *
 * @param shared Del equipo (solo un superusuario y en un tema del equipo).
 * @throws {ApiError} 409 `keyword_taken`, 422 con el campo, 403.
 */
export async function addKeyword(
  topicId: number,
  draft: KeywordDraft,
  shared: boolean,
): Promise<Keyword> {
  return parseKeyword(
    await requestJson(topicPath(topicId, '/keywords'), {
      method: 'POST',
      body: { term: draft.term, meaning: draft.meaning, kind: draft.kind, shared },
    }),
  );
}

/** Cambia una palabra (completa: palabra, significado y tipo). */
export async function updateKeyword(id: number, draft: KeywordDraft): Promise<Keyword> {
  return parseKeyword(
    await requestJson(keywordPath(id), {
      method: 'PATCH',
      body: { term: draft.term, meaning: draft.meaning, kind: draft.kind },
    }),
  );
}

/** Borra una palabra: deja de buscarse en los audios nuevos y al volver a analizar. */
export async function deleteKeyword(id: number): Promise<void> {
  await requestJson(keywordPath(id), { method: 'DELETE' });
}

/** Pasa al equipo una palabra personal (solo superusuario). */
export async function shareKeyword(id: number): Promise<Keyword> {
  return parseKeyword(await requestJson(keywordPath(id, '/share'), { method: 'POST' }));
}

/** En cuántos de mis audios salió una palabra de un tema (F9). */
export interface KeywordUsage {
  topicId: number;
  term: string;
  audios: number;
}

/** Una clave que los audios ya analizados sugieren agregar (F9). */
export interface Suggestion {
  term: string;
  /** Lo que podría significar, o vacío. */
  meaning: string;
  /** En cuántos audios distintos salió. */
  audios: number;
  /** El más reciente, para ir a escucharla. */
  audioId: number;
}

/** Lo que el diccionario aprende de mis audios. */
export interface DictionaryInsights {
  usage: KeywordUsage[];
  suggestions: Suggestion[];
}

function isCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0;
}

/**
 * Revisa la forma de `dictionary/insights`.
 *
 * @throws {ApiError} `bad_format` si falta algo.
 */
export function parseInsights(body: unknown): DictionaryInsights {
  if (!isObject(body) || !Array.isArray(body.usage) || !Array.isArray(body.suggestions)) {
    throw badFormat();
  }
  return {
    usage: body.usage.map((item: unknown) => {
      if (!isObject(item) || !isId(item.topicId) || typeof item.term !== 'string') {
        throw badFormat();
      }
      if (!isCount(item.audios)) throw badFormat();
      return { topicId: item.topicId, term: item.term, audios: item.audios };
    }),
    suggestions: body.suggestions.map((item: unknown) => {
      if (!isObject(item) || typeof item.term !== 'string' || !isId(item.audioId)) {
        throw badFormat();
      }
      if (!isCount(item.audios)) throw badFormat();
      return {
        term: item.term,
        meaning: textOr(item.meaning),
        audios: item.audios,
        audioId: item.audioId,
      };
    }),
  };
}

/** El uso de cada palabra y las claves sugeridas (solo lee lo ya analizado). */
export async function getInsights(signal?: AbortSignal): Promise<DictionaryInsights> {
  return parseInsights(await requestJson(apiUrl(`${BASE}/insights`), { signal }));
}

/** Descarta una clave sugerida: a mí ya no me sale (a los demás sí). */
export async function dismissSuggestion(term: string): Promise<void> {
  await requestJson(apiUrl(`${BASE}/suggestions/dismiss`), { method: 'POST', body: { term } });
}
