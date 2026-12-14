/**
 * Las frases de la F7 que arman algo con sus datos: «Volver a transcribir»
 * (costo, motivo de la falla), los datos descartados de la IA y la
 * valoración de la IA. Las demás frases se prueban con su pantalla.
 */
import { describe, expect, it } from 'vitest';

import { AUDIO_TEXTS, INSIGHT_TEXTS } from './texts';

describe('volver a transcribir', () => {
  it('dice el costo como un audio nuevo, en singular o plural', () => {
    expect(AUDIO_TEXTS.retranscribeCost(1)).toMatch(/^Cuesta 1 crédito, como un audio nuevo\./);
    expect(AUDIO_TEXTS.retranscribeCost(3)).toMatch(/^Cuesta 3 créditos,/);
  });

  it('si falla, dice el motivo solo si lo hay', () => {
    expect(AUDIO_TEXTS.redoFailed('')).toBe(
      'No se pudo volver a transcribir. Se conserva la transcripción anterior y no se cobró.',
    );
    expect(AUDIO_TEXTS.redoFailed('OpenAI no respondió')).toBe(
      'No se pudo volver a transcribir: OpenAI no respondió. Se conserva la transcripción anterior y no se cobró.',
    );
  });
});

describe('lo que dijo la IA', () => {
  it('los datos descartados, en singular o plural', () => {
    expect(INSIGHT_TEXTS.discarded(1)).toBe(
      'Se descartó 1 dato de la IA que no estaba en el texto.',
    );
    expect(INSIGHT_TEXTS.discarded(4)).toBe(
      'Se descartaron 4 datos de la IA que no estaban en el texto.',
    );
  });

  it('el hablante con papel o sin él, y la palabra dudosa', () => {
    expect(INSIGHT_TEXTS.speakerTitle('A', INSIGHT_TEXTS.roles.caller)).toBe('A · Quien llama');
    expect(INSIGHT_TEXTS.speakerTitle('B', INSIGHT_TEXTS.roles.unknown)).toBe('Hablante B');
    expect(INSIGHT_TEXTS.doubt(42)).toBe('Palabra dudosa (42 %): revísala en el audio');
  });
});
