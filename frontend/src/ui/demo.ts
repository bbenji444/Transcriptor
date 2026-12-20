/**
 * La demostración del proceso (ADR-0013): el guion con el que un audio ya
 * listo vuelve a recorrer los pasos en pantalla (se sube, espera su turno,
 * se transcribe, se separan las voces, se analiza y queda listo), para
 * enseñar el recorrido completo sin volver a procesarlo.
 *
 * Aquí solo está el reloj del guion: cuánto dura cada paso y en cuál va
 * según el tiempo que pasó. Lo usan `store/demo.ts` y la fila de la
 * demostración de `QueuePanel`. No hace: no pide nada al servidor, no gasta
 * créditos y no toca el audio.
 */

/** Un paso del guion: la subida y luego las etapas de la cola. */
export type DemoStage =
  'uploading' | 'queued' | 'transcribing' | 'diarizing' | 'analyzing' | 'done';

interface DemoStep {
  stage: DemoStage;
  /** Cuánto se queda en pantalla, en milisegundos. */
  ms: number;
}

/**
 * El guion. Los tiempos son de presentación (decisión del 20/12/2026): lo
 * bastante largos para leer cada paso y lo bastante cortos para no aburrir;
 * transcribir dura más, como en la vida real. Unos 21 segundos en total.
 */
export const DEMO_STEPS: readonly DemoStep[] = [
  { stage: 'uploading', ms: 2600 },
  { stage: 'queued', ms: 1600 },
  { stage: 'transcribing', ms: 7000 },
  { stage: 'diarizing', ms: 4200 },
  { stage: 'analyzing', ms: 4200 },
  { stage: 'done', ms: 1400 },
];

/** Lo que dura el guion completo. */
export const DEMO_TOTAL_MS = DEMO_STEPS.reduce((total, step) => total + step.ms, 0);

/** En qué va la demostración en un momento dado. */
export interface DemoMoment {
  stage: DemoStage;
  /** Qué parte del paso ya pasó, de 0 a 1. */
  fraction: number;
  /** Cuándo empezó el paso, en milisegundos desde el inicio del guion. */
  stageStartMs: number;
  /** Si ya se acabó el guion. */
  finished: boolean;
}

/**
 * En qué paso va el guion.
 *
 * @param elapsedMs Milisegundos desde que empezó la demostración.
 * @returns El paso, qué tanto lleva y si ya terminó todo.
 */
export function demoMomentAt(elapsedMs: number): DemoMoment {
  const elapsed = Math.max(elapsedMs, 0);
  let start = 0;
  for (const step of DEMO_STEPS) {
    if (elapsed < start + step.ms) {
      return {
        stage: step.stage,
        fraction: (elapsed - start) / step.ms,
        stageStartMs: start,
        finished: false,
      };
    }
    start += step.ms;
  }
  const last = DEMO_STEPS[DEMO_STEPS.length - 1];
  return {
    stage: 'done',
    fraction: 1,
    stageStartMs: DEMO_TOTAL_MS - (last?.ms ?? 0),
    finished: true,
  };
}
