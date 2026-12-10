/**
 * Reglas de presentación del «Diccionario» (F4), sin React para probarlas
 * solas:
 *
 * - los temas en tres grupos: «Del equipo», «Mis temas» y, al superusuario,
 *   «De otras personas»;
 * - el tema elegido (o el primero, si el elegido ya no está);
 * - el filtro de las palabras de un tema del equipo («Todas · Del equipo ·
 *   Mis claves»);
 * - a qué tema se le pueden agregar palabras y si se ofrece «Para todo el
 *   equipo» (lo mismo que acepta el servidor, para no ofrecer un 403);
 * - quién agregó cada palabra.
 *
 * Lo usa `components/Dictionary/`. No hace: no pide nada al servidor.
 */
import {
  type Dictionary,
  type Keyword,
  KEYWORD_KINDS,
  type KeywordKind,
  type Topic,
} from '../services/dictionary';
import { formatDate } from './audios';
import { DICTIONARY_TEXTS } from './texts';

/** Los tipos para el selector, en su orden («Clave · Palabra · Frase»). */
export const KIND_OPTIONS: readonly { value: KeywordKind; label: string }[] = KEYWORD_KINDS.map(
  (kind) => ({ value: kind, label: DICTIONARY_TEXTS.kinds[kind] }),
);

/** El nombre de un color («Ámbar»), o el color tal cual si no se conoce. */
export function colorName(color: string): string {
  return DICTIONARY_TEXTS.colors[color] ?? color;
}

/** Los temas en sus grupos, en el orden en que llegan (por nombre). */
export interface TopicGroups {
  shared: Topic[];
  mine: Topic[];
  /** Temas personales de otras personas (solo los ve un superusuario). */
  others: Topic[];
}

/** Reparte los temas en «Del equipo», «Mis temas» y «De otras personas». */
export function topicGroups(topics: readonly Topic[]): TopicGroups {
  return {
    shared: topics.filter((topic) => topic.shared),
    mine: topics.filter((topic) => !topic.shared && topic.mine),
    others: topics.filter((topic) => !topic.shared && !topic.mine),
  };
}

/**
 * El tema que se muestra: el elegido si sigue ahí; si no (se borró o nunca
 * se eligió), el primero de la lista como se ve (equipo, míos, de otros).
 */
export function pickTopic(topics: readonly Topic[], selectedId: number | null): Topic | null {
  const chosen = topics.find((topic) => topic.id === selectedId);
  if (chosen) return chosen;
  const groups = topicGroups(topics);
  return groups.shared[0] ?? groups.mine[0] ?? groups.others[0] ?? null;
}

/** Qué palabras de un tema del equipo se ven. */
export type KeywordFilter = 'all' | 'shared' | 'personal';

/** Las palabras que pasan el filtro («Mis claves»: las personales que veo). */
export function filterKeywords(keywords: readonly Keyword[], filter: KeywordFilter): Keyword[] {
  if (filter === 'shared') return keywords.filter((keyword) => keyword.shared);
  if (filter === 'personal') return keywords.filter((keyword) => !keyword.shared);
  return [...keywords];
}

/**
 * Si se le pueden agregar palabras: a un tema del equipo (las propias, o
 * del equipo si es superusuario) y a uno personal propio. El personal de
 * otra persona solo lo lee (el servidor dice 403).
 */
export function canAddTo(topic: Topic): boolean {
  return topic.shared || topic.mine;
}

/**
 * Si se ofrece «Para todo el equipo» al agregar: solo un superusuario y
 * solo en un tema del equipo (en uno personal, el servidor dice 422).
 */
export function canAddShared(dictionary: Dictionary, topic: Topic): boolean {
  return dictionary.canEditShared && topic.shared;
}

/** «Sistema» (las de inicio) o «Nombre · dd/mm/aaaa». */
export function addedByText(keyword: Keyword): string {
  const name = keyword.createdByName.trim();
  if (name === '' || name === DICTIONARY_TEXTS.system) return DICTIONARY_TEXTS.system;
  return DICTIONARY_TEXTS.addedBy(name, formatDate(keyword.createdAt));
}

/** Lo que es el tema: «Tema del equipo», «Tema personal» o «Tema personal de Ana». */
export function topicKind(topic: Topic): string {
  if (topic.shared) return DICTIONARY_TEXTS.topicShared;
  if (topic.mine) return DICTIONARY_TEXTS.topicMine;
  return DICTIONARY_TEXTS.topicOf(topic.ownerName);
}
