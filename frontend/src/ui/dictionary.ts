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
 * - quién agregó cada palabra;
 * - (F9) en cuántos audios salió cada palabra, buscar entre las palabras de
 *   un tema y leer una lista pegada («clave = significado», una por renglón).
 *
 * Lo usa `components/Dictionary/`. No hace: no pide nada al servidor.
 */
import {
  type Dictionary,
  type KeywordDraft,
  type KeywordUsage,
  MEANING_MAX_CHARS,
  TERM_MAX_CHARS,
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

/** Sin mayúsculas, acentos ni signos: como compara el servidor (`normalized_term`). */
export function foldTerm(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

/** En cuántos audios salió cada palabra: «tema|palabra» → cuenta. */
export function usageIndex(usage: readonly KeywordUsage[]): ReadonlyMap<string, number> {
  return new Map(usage.map((item) => [`${String(item.topicId)}|${item.term}`, item.audios]));
}

/** En cuántos audios salió esta palabra (0 si nunca). */
export function usageOf(index: ReadonlyMap<string, number>, keyword: Keyword): number {
  return index.get(`${String(keyword.topicId)}|${keyword.term}`) ?? 0;
}

/** Las palabras cuyo texto o significado trae lo buscado (sin acentos ni mayúsculas). */
export function searchKeywords(keywords: readonly Keyword[], query: string): Keyword[] {
  const wanted = foldTerm(query);
  if (wanted === '') return [...keywords];
  return keywords.filter(
    (keyword) =>
      foldTerm(keyword.term).includes(wanted) || foldTerm(keyword.meaning).includes(wanted),
  );
}

/** Cuántos renglones se leen de una lista pegada (más no se revisan bien de un vistazo). */
export const PASTE_MAX_LINES = 200;

/** Lo que separa la clave de su significado en un renglón pegado. */
const PASTE_SEPARATOR = /\s*(?:=|:|\t|\s[-–—]\s)\s*/u;

/** Una lista pegada, ya leída. */
export interface PastedList {
  /** Las que se van a agregar. */
  drafts: KeywordDraft[];
  /** Las que ya están en el tema o se repiten en la lista. */
  repeated: string[];
  /** Las que no caben (clave o significado muy largos). */
  tooLong: string[];
  /** Renglones que sobraron del tope. */
  extra: number;
}

/**
 * Lee una lista pegada: un renglón por clave, con su significado después de
 * «=», «:», un tabulador o « - » («el pollo = cocaína»). Sin significado
 * también sirve. Con significado entra como clave; sin él, como frase o
 * palabra según tenga espacios.
 */
export function parsePasted(text: string, existing: readonly Keyword[]): PastedList {
  const lines = text
    .split(/\r?\n/u)
    .map((line) => line.trim())
    .filter((line) => line !== '');
  const seen = new Set(existing.map((keyword) => foldTerm(keyword.term)));
  const list: PastedList = {
    drafts: [],
    repeated: [],
    tooLong: [],
    extra: Math.max(0, lines.length - PASTE_MAX_LINES),
  };
  for (const line of lines.slice(0, PASTE_MAX_LINES)) {
    const cut = PASTE_SEPARATOR.exec(line);
    const term = (cut ? line.slice(0, cut.index) : line).replace(/\s+/gu, ' ').trim();
    const meaning = cut
      ? line
          .slice(cut.index + cut[0].length)
          .replace(/\s+/gu, ' ')
          .trim()
      : '';
    const folded = foldTerm(term);
    if (folded === '') continue;
    if (seen.has(folded)) {
      list.repeated.push(term);
    } else if (term.length > TERM_MAX_CHARS || meaning.length > MEANING_MAX_CHARS) {
      list.tooLong.push(term);
    } else {
      seen.add(folded);
      const kind = meaning !== '' ? 'code' : term.includes(' ') ? 'phrase' : 'word';
      list.drafts.push({ term, meaning, kind });
    }
  }
  return list;
}

/** Los temas a los que quien ve les puede agregar una sugerida, los del equipo primero. */
export function topicsToAdd(topics: readonly Topic[]): Topic[] {
  const groups = topicGroups(topics);
  return [...groups.shared, ...groups.mine];
}
