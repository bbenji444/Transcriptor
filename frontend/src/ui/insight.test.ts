/**
 * Reglas de presentación del análisis de la IA (F7): el título de cada
 * hablante, sus perfiles por letra, el tema que conviene para una posible
 * clave (sin acentos ni mayúsculas), el color de cada categoría y el
 * porcentaje de una palabra dudosa.
 */
import { describe, expect, it } from 'vitest';

import { type AiInsight, CRIME_CATEGORIES, type SpeakerProfile } from '../services/audios';
import type { Topic } from '../services/dictionary';
import { topicStyle } from './analysis';
import {
  CATEGORY_COLOR,
  categoryStyle,
  defaultTopicFor,
  doubtPercent,
  profilesBySpeaker,
  speakerTitle,
} from './insight';

function profile(label: string, more: Partial<SpeakerProfile> = {}): SpeakerProfile {
  return {
    label,
    role: 'caller',
    description: '',
    alias: null,
    aliasConfidence: 'low',
    evidence: null,
    sameAs: null,
    ...more,
  };
}

function insight(speakers: SpeakerProfile[]): AiInsight {
  return {
    subject: { title: 'Entrega', description: '' },
    category: 'drug_trafficking',
    aiLevel: 'high',
    aiLevelReason: '',
    speakers,
    topics: [],
    codeSuggestions: [],
    places: [],
    times: [],
    discarded: 0,
  };
}

function topic(id: number, name: string): Topic {
  return {
    id,
    name,
    color: 'violet',
    shared: true,
    mine: false,
    ownerName: '',
    canEdit: true,
    keywords: [],
  };
}

describe('speakerTitle', () => {
  it('con papel: «A · Quien llama»', () => {
    expect(speakerTitle('A', profile('A'))).toBe('A · Quien llama');
    expect(speakerTitle('B', profile('B', { role: 'callee' }))).toBe('B · Quien contesta');
    expect(speakerTitle('C', profile('C', { role: 'participant' }))).toBe('C · Participa');
  });

  it('sin papel o sin perfil: «Hablante A»', () => {
    expect(speakerTitle('A', profile('A', { role: 'unknown' }))).toBe('Hablante A');
    expect(speakerTitle('A', undefined)).toBe('Hablante A');
  });
});

describe('profilesBySpeaker', () => {
  it('cada perfil por su letra; si la IA repite una letra, se queda la primera', () => {
    const first = profile('A', { alias: 'Chuy' });
    const map = profilesBySpeaker(insight([first, profile('B'), profile('A', { alias: 'Otro' })]));
    expect([...map.keys()]).toEqual(['A', 'B']);
    expect(map.get('A')).toBe(first);
  });

  it('sin análisis de la IA, vacío', () => {
    expect(profilesBySpeaker(null).size).toBe(0);
  });
});

describe('defaultTopicFor', () => {
  const topics = [topic(1, 'Mis claves'), topic(2, 'NARCOTRAFICO'), topic(3, 'Lavado y fraude')];

  it('elige el tema que se llama como la categoría, sin acentos ni mayúsculas', () => {
    expect(defaultTopicFor('drug_trafficking', topics)?.id).toBe(2);
    expect(defaultTopicFor('laundering_fraud', topics)?.id).toBe(3);
  });

  it('si ninguno se llama así, el primero; sin temas, ninguno', () => {
    expect(defaultTopicFor('corruption', topics)?.id).toBe(1);
    expect(defaultTopicFor('none', [])).toBeUndefined();
  });
});

describe('categoryStyle', () => {
  it('cada categoría tiene su color del diccionario', () => {
    for (const category of CRIME_CATEGORIES) {
      expect(categoryStyle(category)).toEqual(topicStyle(CATEGORY_COLOR[category]));
    }
    expect(categoryStyle('drug_trafficking')).toEqual({ '--tema': 'var(--hud-violet)' });
    expect(categoryStyle('none')).toEqual({ '--tema': 'var(--hud-muted)' });
  });
});

describe('doubtPercent', () => {
  it('la probabilidad en porcentaje entero, sin salirse de 0 a 100', () => {
    expect(doubtPercent({ start: 0, end: 1, probability: 0.42 })).toBe(42);
    expect(doubtPercent({ start: 0, end: 1, probability: 0.005 })).toBe(1);
    expect(doubtPercent({ start: 0, end: 1, probability: 1.4 })).toBe(100);
    expect(doubtPercent({ start: 0, end: 1, probability: -1 })).toBe(0);
  });
});
