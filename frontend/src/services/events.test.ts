/**
 * Los avisos en vivo: la lectura del cuerpo de un `change` y, desde la F7,
 * la etapa «Separando hablantes» (`diarizing`).
 */
import { describe, expect, it } from 'vitest';

import { parseChange } from './events';

describe('parseChange', () => {
  it('lee la etapa de un audio, también «Separando hablantes»', () => {
    for (const stage of ['queued', 'transcribing', 'diarizing', 'analyzing', 'done', 'failed']) {
      expect(parseChange(JSON.stringify({ type: 'audio', id: 3, mine: true, stage }))).toEqual({
        type: 'audio',
        id: 3,
        mine: true,
        stage,
      });
    }
  });

  it('una etapa que no conoce queda vacía; un cuerpo roto se ignora', () => {
    expect(parseChange(JSON.stringify({ type: 'audio', id: 3, stage: 'volando' }))?.stage).toBe('');
    expect(parseChange('{roto')).toBeNull();
    expect(parseChange(JSON.stringify({ type: 'otro', id: 3 }))).toBeNull();
  });
});
