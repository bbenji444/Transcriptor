/**
 * Reglas de presentación del análisis de la IA (F7): el color de cada
 * categoría de delito, el título de cada hablante con su papel, el tema del
 * diccionario que conviene para una posible clave y el porcentaje de una
 * palabra dudosa.
 *
 * Lo usan la tarjeta «Tema de la conversación», la leyenda de hablantes, los
 * temas de la IA, las posibles claves y el texto del audio. No hace: no pide
 * nada al servidor ni toca el DOM; lo que dijo la IA ya viene aterrizado y
 * revisado (`parseInsight` en services/audios.ts).
 */
import type { CSSProperties } from 'react';

import type { AiInsight, CrimeCategory, Doubt, SpeakerProfile } from '../services/audios';
import type { Topic } from '../services/dictionary';
import { topicStyle } from './analysis';
import { foldText } from './select';
import { INSIGHT_TEXTS } from './texts';

/**
 * El color de cada categoría: los del diccionario de inicio (narcotráfico
 * violeta, extorsión ámbar, homicidio rojo, lavado verde) y, para las que no
 * tienen tema propio, el más cercano en gravedad; gris lo que no es delito.
 */
export const CATEGORY_COLOR: Readonly<Record<CrimeCategory, string>> = {
  drug_trafficking: 'violet',
  extortion_kidnapping: 'amber',
  homicide_weapons: 'red',
  laundering_fraud: 'green',
  fuel_theft: 'cyan',
  human_trafficking: 'red',
  corruption: 'amber',
  other_crime: 'slate',
  none: 'slate',
};

/** Lo que corresponde a 100 % en una probabilidad de 0 a 1. */
const PERCENT = 100;

/**
 * El estilo que pinta una pieza con el color de su categoría (`--tema`,
 * igual que los temas del diccionario).
 */
export function categoryStyle(category: CrimeCategory): CSSProperties {
  return topicStyle(CATEGORY_COLOR[category]);
}

/**
 * Lo que dijo la IA de cada hablante, por su letra. Si la IA repitió una
 * letra, se queda la primera.
 *
 * @param insight El análisis de la IA, o `null` si no lo hay.
 * @returns Un mapa letra → perfil (vacío sin análisis de la IA).
 */
export function profilesBySpeaker(insight: AiInsight | null): ReadonlyMap<string, SpeakerProfile> {
  const profiles = new Map<string, SpeakerProfile>();
  for (const profile of insight?.speakers ?? []) {
    if (!profiles.has(profile.label)) profiles.set(profile.label, profile);
  }
  return profiles;
}

/**
 * El título de un hablante: con el nombre que le puso la persona
 * («A · Juan Pérez»); si no, con su papel («A · Quien llama»); si no,
 * «Hablante A». Como `speaker_title` de los reportes.
 *
 * @param letter La letra.
 * @param profile Lo que dijo el análisis de esa voz, si dijo algo.
 * @param name El nombre que le puso la persona (16/12/2026), o nada.
 */
export function speakerTitle(
  letter: string,
  profile: SpeakerProfile | undefined,
  name?: string,
): string {
  if (name) return INSIGHT_TEXTS.speakerTitle(letter, name);
  const role = profile ? INSIGHT_TEXTS.roles[profile.role] : '';
  return INSIGHT_TEXTS.speakerTitle(letter, role);
}

/**
 * El tema del diccionario que conviene para una posible clave: el que se
 * llama como su categoría («Narcotráfico» para `drug_trafficking`),
 * comparando sin acentos ni mayúsculas; si ninguno, el primero.
 *
 * @param category La categoría que propuso la IA.
 * @param topics Los temas donde se puede agregar (los que puede editar).
 * @returns El tema, o `undefined` si no hay ninguno.
 */
export function defaultTopicFor(
  category: CrimeCategory,
  topics: readonly Topic[],
): Topic | undefined {
  const wanted = foldText(INSIGHT_TEXTS.categories[category]).trim();
  return topics.find((topic) => foldText(topic.name).trim() === wanted) ?? topics[0];
}

/**
 * La probabilidad de una palabra dudosa en porcentaje entero (0.42 → 42),
 * para «Palabra dudosa (42 %)».
 */
export function doubtPercent(doubt: Doubt): number {
  return Math.round(Math.min(Math.max(0, doubt.probability), 1) * PERCENT);
}
