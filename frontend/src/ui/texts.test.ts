/**
 * Las frases de la F7 que arman algo con sus datos: «Volver a transcribir»
 * (costo, motivo de la falla), la valoración y los hablantes. Las demás
 * frases se prueban con su pantalla, y `texts.guard.test.tsx` revisa que
 * ninguna diga cómo ni con qué se hizo algo.
 */
import { describe, expect, it } from 'vitest';

import { AUDIO_TEXTS, INSIGHT_TEXTS } from './texts';

describe('volver a transcribir', () => {
  it('dice el costo como un audio nuevo, en singular o plural', () => {
    expect(AUDIO_TEXTS.retranscribeCost(1)).toMatch(/^Cuesta 1 crédito, como un audio nuevo\./);
    expect(AUDIO_TEXTS.retranscribeCost(3)).toMatch(/^Cuesta 3 créditos,/);
  });

  it('si falla, dice el motivo solo si lo hay, sin doblar el punto', () => {
    expect(AUDIO_TEXTS.redoFailed('')).toBe(
      'No se pudo volver a transcribir. Se conserva la transcripción anterior y no se cobró.',
    );
    expect(AUDIO_TEXTS.redoFailed('No se pudo transcribir por ahora; se reintenta solo.')).toBe(
      'No se pudo volver a transcribir: No se pudo transcribir por ahora; se reintenta solo. Se conserva la transcripción anterior y no se cobró.',
    );
  });

  it('dice si se separan hablantes sin decir con qué', () => {
    expect(AUDIO_TEXTS.retranscribeBody(true)).toBe(
      'Se transcribe otra vez, separando hablantes, y se vuelve a analizar.',
    );
    expect(AUDIO_TEXTS.retranscribeBody(false)).toBe(
      'Se transcribe otra vez, sin separar hablantes, y se vuelve a analizar.',
    );
    expect(AUDIO_TEXTS.retranscribeBody(null)).toBe(
      'Se transcribe otra vez y se vuelve a analizar.',
    );
  });
});

describe('el análisis de la conversación', () => {
  it('la valoración, aparte del nivel del diccionario, en femenino', () => {
    expect(INSIGHT_TEXTS.aiLevelChip(INSIGHT_TEXTS.aiLevels.high)).toBe('Valoración: Alta');
    expect(INSIGHT_TEXTS.aiLevelChip(INSIGHT_TEXTS.aiLevels.medium)).toBe('Valoración: Media');
    expect(INSIGHT_TEXTS.aiLevelChip(INSIGHT_TEXTS.aiLevels.low)).toBe('Valoración: Baja');
    expect(INSIGHT_TEXTS.aiLevelChip(INSIGHT_TEXTS.aiLevels.none)).toBe('Valoración: Ninguna');
  });

  it('la trata y el tráfico de personas van juntos', () => {
    expect(INSIGHT_TEXTS.categories.human_trafficking).toBe('Trata o tráfico de personas');
  });

  it('quien habla muy poco habla «<1 %», no «0 %»', () => {
    expect(INSIGHT_TEXTS.sharePercent(0, true)).toBe('<1 %');
    expect(INSIGHT_TEXTS.sharePercent(0, false)).toBe('0 %');
    expect(INSIGHT_TEXTS.sharePercent(1, true)).toBe('1 %');
    expect(INSIGHT_TEXTS.shareTitle('Hablante C', 0, true)).toBe(
      'Hablante C habla menos del 1 % del tiempo',
    );
    expect(INSIGHT_TEXTS.shareTitle('A · Quien llama', 80, true)).toBe(
      'A · Quien llama habla el 80 % del tiempo',
    );
  });

  it('el hablante con papel o sin él, y la palabra dudosa', () => {
    expect(INSIGHT_TEXTS.speakerTitle('A', INSIGHT_TEXTS.roles.caller)).toBe('A · Quien llama');
    expect(INSIGHT_TEXTS.speakerTitle('B', INSIGHT_TEXTS.roles.unknown)).toBe('Hablante B');
    expect(INSIGHT_TEXTS.doubt(42)).toBe('Palabra dudosa (42 %): revísala en el audio');
  });
});
