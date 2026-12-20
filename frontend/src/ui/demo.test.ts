/**
 * El guion de la demostración: los pasos en orden, sin huecos, y cuándo
 * termina.
 */
import { describe, expect, it } from 'vitest';

import { DEMO_STEPS, DEMO_TOTAL_MS, demoMomentAt } from './demo';

describe('demoMomentAt', () => {
  it('empieza subiendo, desde cero', () => {
    expect(demoMomentAt(0)).toEqual({
      stage: 'uploading',
      fraction: 0,
      stageStartMs: 0,
      finished: false,
    });
  });

  it('recorre los pasos en el orden de la cola', () => {
    const seen: string[] = [];
    for (let ms = 0; ms < DEMO_TOTAL_MS; ms += 100) {
      const { stage } = demoMomentAt(ms);
      if (seen[seen.length - 1] !== stage) seen.push(stage);
    }
    expect(seen).toEqual(['uploading', 'queued', 'transcribing', 'diarizing', 'analyzing', 'done']);
  });

  it('dentro de un paso avanza de 0 a 1', () => {
    const upload = DEMO_STEPS[0]?.ms ?? 0;
    expect(demoMomentAt(upload / 2).fraction).toBeCloseTo(0.5);
    const next = demoMomentAt(upload);
    expect(next.stage).toBe('queued');
    expect(next.fraction).toBe(0);
    expect(next.stageStartMs).toBe(upload);
  });

  it('al acabarse el guion queda en «listo» y terminado', () => {
    expect(demoMomentAt(DEMO_TOTAL_MS - 1).finished).toBe(false);
    const end = demoMomentAt(DEMO_TOTAL_MS);
    expect(end.stage).toBe('done');
    expect(end.finished).toBe(true);
    expect(demoMomentAt(DEMO_TOTAL_MS * 3).finished).toBe(true);
  });

  it('un tiempo negativo (el reloj se atrasó) cuenta como el inicio', () => {
    expect(demoMomentAt(-500).stage).toBe('uploading');
    expect(demoMomentAt(-500).fraction).toBe(0);
  });
});
