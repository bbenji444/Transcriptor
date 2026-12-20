/**
 * Reglas de presentación de los audios: revisar un archivo antes de subirlo,
 * el renglón que suena, el color de cada hablante, la onda, el texto para
 * copiar y las etapas de la cola; F7: cuánto habla cada uno, sus turnos
 * sobre la onda y la ayuda de la cola (sin decir con qué se transcribe).
 */
import { describe, expect, it } from 'vitest';

import { type AudioLimits, NOT_EDITED, type Segment } from '../services/audios';
import {
  ago,
  checkAudioFile,
  checkDuration,
  extensionOf,
  formatDate,
  formatSize,
  isActive,
  miniWave,
  languageName,
  QUEUE_STEP_COUNT,
  queueHintFor,
  queuePercent,
  queueSteps,
  SEGMENT_TAIL_SECONDS,
  segmentAt,
  segmentStarted,
  shownStatus,
  SPEAKER_COLORS,
  speakerColor,
  speakerShares,
  speakerStrips,
  splitName,
  STATUS_TONE,
  statusLabel,
  transcriptText,
  waveHeights,
} from './audios';
import { TRANSCRIBE_TEXTS } from './texts';

const LIMITS: AudioLimits = {
  maxMb: 25,
  maxMinutes: 30,
  retentionDays: 90,
  extensions: ['opus'],
  engine: '',
  separatesSpeakers: null,
};
const MB = 1024 * 1024;

const SEGMENTS: Segment[] = [
  { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
  { speaker: 'B', start: 2.5, end: 6, text: '¿Ya está?', doubts: [], ...NOT_EDITED },
  { speaker: 'A', start: 20, end: 25, text: 'El jueves.', doubts: [], ...NOT_EDITED },
];

describe('nombres de archivo', () => {
  it('la extensión, en minúsculas y sin punto', () => {
    expect(extensionOf('Llamada 3.OPUS')).toBe('opus');
    expect(extensionOf('sin_extension')).toBe('');
    expect(extensionOf('.oculto')).toBe('');
    expect(extensionOf('termina.')).toBe('');
  });

  it('al renombrar, la extensión se separa para conservarla', () => {
    expect(splitName('llamada 3.opus')).toEqual({ stem: 'llamada 3', extension: 'opus' });
    expect(splitName('a.b.mp3')).toEqual({ stem: 'a.b', extension: 'mp3' });
    expect(splitName('sin')).toEqual({ stem: 'sin', extension: '' });
  });
});

describe('revisión antes de subir', () => {
  it('acepta un archivo con formato y tamaño válidos', () => {
    expect(checkAudioFile({ name: 'a.OPUS', size: 10 }, LIMITS)).toBeNull();
  });

  it('dice por qué no se puede subir', () => {
    expect(checkAudioFile({ name: 'a', size: 10 }, LIMITS)).toBe(
      'El archivo no tiene extensión de audio.',
    );
    expect(checkAudioFile({ name: 'a.mp4', size: 10 }, LIMITS)).toBe(
      'No se acepta «.mp4». Se aceptan: OPUS.',
    );
    expect(checkAudioFile({ name: 'a.opus', size: 0 }, LIMITS)).toBe('El archivo está vacío.');
    expect(checkAudioFile({ name: 'a.opus', size: 25 * MB + 1 }, LIMITS)).toBe(
      'Pesa más de 25 MB. Recórtalo o conviértelo a MP3 u OPUS.',
    );
  });

  it('la duración tope es la del servidor', () => {
    expect(checkDuration(30 * 60, LIMITS)).toBeNull();
    expect(checkDuration(30 * 60 + 1, LIMITS)).toBe('Dura más de 30 minutos. Córtalo en partes.');
  });
});

describe('formatos cortos', () => {
  it('tamaños en KB o MB', () => {
    expect(formatSize(500)).toBe('1 KB');
    expect(formatSize(850 * 1024)).toBe('850 KB');
    expect(formatSize(3.44 * MB)).toBe('3.4 MB');
  });

  it('hace cuánto', () => {
    const now = Date.parse('2026-12-09T18:00:00Z');
    expect(ago('2026-12-09T17:59:30Z', now)).toBe('hace un momento');
    expect(ago('2026-12-09T17:55:00Z', now)).toBe('hace 5 min');
    expect(ago('2026-12-09T15:00:00Z', now)).toBe('hace 3 h');
    expect(ago('2026-12-07T18:00:00Z', now)).toBe('07/12/2026, 12:00');
  });

  it('solo la fecha, en la Ciudad de México', () => {
    expect(formatDate('2027-03-09T04:00:00Z')).toBe('08/03/2027');
  });

  it('el nombre del idioma', () => {
    expect(languageName('es')).toBe('Español');
    expect(languageName('fr')).toBe('FR');
  });
});

describe('hablantes', () => {
  it('A y B toman los dos primeros colores; lo demás, uno fijo', () => {
    expect(speakerColor('A')).toBe(SPEAKER_COLORS[0]);
    expect(speakerColor('b')).toBe(SPEAKER_COLORS[1]);
    expect(speakerColor('Hablante 9')).toBe(speakerColor('Hablante 9'));
    expect(SPEAKER_COLORS).toContain(speakerColor('Z'));
  });
});

describe('segmentAt', () => {
  it('el último renglón que ya empezó', () => {
    expect(segmentAt(SEGMENTS, 0)).toBe(0);
    expect(segmentAt(SEGMENTS, 2.2)).toBe(0);
    expect(segmentAt(SEGMENTS, 3)).toBe(1);
    expect(segmentAt(SEGMENTS, 21)).toBe(2);
  });

  it('en un silencio largo no marca ninguno', () => {
    expect(segmentAt(SEGMENTS, 6 + SEGMENT_TAIL_SECONDS)).toBe(1);
    expect(segmentAt(SEGMENTS, 10)).toBe(-1);
    expect(segmentAt([], 3)).toBe(-1);
  });
});

describe('segmentStarted', () => {
  it('mientras suena un renglón, es ese', () => {
    expect(segmentStarted(SEGMENTS, 0)).toBe(0);
    expect(segmentStarted(SEGMENTS, 3)).toBe(1);
    expect(segmentStarted(SEGMENTS, 21)).toBe(2);
  });

  it('en un silencio largo se queda en el último que se dijo', () => {
    expect(segmentStarted(SEGMENTS, 10)).toBe(1);
    expect(segmentStarted(SEGMENTS, 29)).toBe(2);
  });

  it('antes del primero no hay ninguno', () => {
    expect(segmentStarted(SEGMENTS.slice(2), 5)).toBe(-1);
    expect(segmentStarted([], 3)).toBe(-1);
  });
});

describe('waveHeights', () => {
  it('sube donde hay habla y queda baja en el silencio', () => {
    const heights = waveHeights(SEGMENTS, 30, 10, 7);
    expect(heights).toHaveLength(10);
    // Rayitas de 3 s: 0–3 y 3–6 hablan; 6–18 callan; 18–27 hablan; 27–30 calla.
    const speech = heights.map((height) => height > 0.2);
    expect(speech).toEqual([true, true, false, false, false, false, true, true, true, false]);
    // El mismo audio se dibuja igual cada vez.
    expect(waveHeights(SEGMENTS, 30, 10, 7)).toEqual(heights);
  });

  it('sin texto, toda la onda queda baja', () => {
    expect(new Set(waveHeights([], 30, 5, 1)).size).toBe(1);
  });
});

it('el texto para copiar lleva tiempo y hablante', () => {
  expect(transcriptText(SEGMENTS.slice(0, 2))).toBe(
    '[0:00] Hablante A: Bueno.\n[0:02] Hablante B: ¿Ya está?',
  );
});

describe('cola', () => {
  it('son cinco pasos, cada uno con su nombre', () => {
    expect(QUEUE_STEP_COUNT).toBe(5);
    expect(TRANSCRIBE_TEXTS.stepNames).toHaveLength(QUEUE_STEP_COUNT);
    expect(TRANSCRIBE_TEXTS.stepTitles).toHaveLength(QUEUE_STEP_COUNT);
  });

  it('cuántos pasos lleva en cada uno de los seis estados', () => {
    expect(queueSteps('queued')).toEqual({ done: 1, current: -1 });
    expect(queueSteps('transcribing')).toEqual({ done: 1, current: 1 });
    // F7: «Separando hablantes» va entre «Transcribiendo» y «Analizando».
    expect(queueSteps('diarizing')).toEqual({ done: 2, current: 2 });
    expect(queueSteps('analyzing')).toEqual({ done: 3, current: 3 });
    expect(queueSteps('done')).toEqual({ done: QUEUE_STEP_COUNT, current: -1 });
    expect(queueSteps('failed')).toEqual({ done: 1, current: -1 });
  });

  it('separar hablantes sigue en la cola, en cian, con su nombre', () => {
    expect(isActive('diarizing')).toBe(true);
    expect(STATUS_TONE.diarizing).toBe('cyan');
    expect(statusLabel('diarizing')).toBe('Separando hablantes');
  });

  it('el aviso en vivo solo adelanta dentro de la cola', () => {
    expect(shownStatus('queued', 'transcribing')).toBe('transcribing');
    expect(shownStatus('transcribing', 'queued')).toBe('transcribing');
    expect(shownStatus('queued', 'done')).toBe('queued');
    expect(shownStatus('done', 'queued')).toBe('done');
    expect(shownStatus('queued', undefined)).toBe('queued');
  });

  it('el aviso de separar hablantes adelanta a transcribiendo, no a analizando', () => {
    expect(shownStatus('transcribing', 'diarizing')).toBe('diarizing');
    expect(shownStatus('queued', 'diarizing')).toBe('diarizing');
    expect(shownStatus('diarizing', 'analyzing')).toBe('analyzing');
    expect(shownStatus('analyzing', 'diarizing')).toBe('analyzing');
    expect(shownStatus('diarizing', 'transcribing')).toBe('diarizing');
  });
});

/** Un renglón de prueba (sin dudas). */
function said(speaker: string, start: number, end: number): Segment {
  return { speaker, start, end, text: '…', doubts: [], ...NOT_EDITED };
}

describe('hablantes (F7)', () => {
  it('qué parte del tiempo con habla dice cada uno, en orden de aparición', () => {
    const shares = speakerShares([said('B', 0, 2), said('A', 2, 8), said('B', 10, 12)]);
    expect(shares.map((item) => item.speaker)).toEqual(['B', 'A']);
    expect(shares[0]?.share).toBeCloseTo(0.4);
    expect(shares[1]?.share).toBeCloseTo(0.6);
  });

  it('si nadie habla (o los tiempos vienen raros), todos quedan en 0', () => {
    expect(speakerShares([said('A', 3, 3), said('B', 5, 4)])).toEqual([
      { speaker: 'A', share: 0 },
      { speaker: 'B', share: 0 },
    ]);
    expect(speakerShares([])).toEqual([]);
  });

  it('los tramos sobre la onda juntan los renglones seguidos del mismo hablante', () => {
    const strips = speakerStrips(
      [said('A', 0, 2), said('A', 2.5, 5), said('B', 5, 8), said('A', 8, 10)],
      20,
    );
    expect(strips).toEqual([
      { speaker: 'A', x: 0, w: 25 },
      { speaker: 'B', x: 25, w: 15 },
      { speaker: 'A', x: 40, w: 10 },
    ]);
  });

  it('los tramos no se salen del audio; sin duración no hay tramos', () => {
    expect(speakerStrips([said('A', 18, 25)], 20)).toEqual([{ speaker: 'A', x: 90, w: 10 }]);
    expect(speakerStrips([said('A', 0, 2)], 0)).toEqual([]);
    expect(speakerStrips([said('A', 30, 40)], 20)).toEqual([]);
  });
});

describe('la ayuda de la cola (F7)', () => {
  it('cambia con el servicio de hoy, sin decir cuál es', () => {
    expect(queueHintFor('openai/gpt-transcribe+gpt-4o-transcribe-diarize')).toBe(
      'Tarda un poco menos de lo que dura el audio. No hace falta recargar.',
    );
    expect(queueHintFor('whisper/large-v3-turbo')).toBe(TRANSCRIBE_TEXTS.queueHint);
    expect(queueHintFor('')).toBe(TRANSCRIBE_TEXTS.queueHint);
  });
});

describe('queuePercent (F8, «Cabina»)', () => {
  it('listo es 100 y fallido es 0', () => {
    expect(queuePercent('done', 5, 30)).toBe(100);
    expect(queuePercent('failed', 5, 30)).toBe(0);
  });

  it('dentro de una etapa sube con el tiempo sin llegar a su tope', () => {
    const early = queuePercent('transcribing', 2, 36);
    const late = queuePercent('transcribing', 30, 36);
    expect(early).toBeGreaterThanOrEqual(8);
    expect(late).toBeGreaterThan(early);
    expect(queuePercent('transcribing', 100000, 36)).toBeLessThan(55);
  });

  it('nunca retrocede al cambiar de etapa', () => {
    const stuck = queuePercent('transcribing', 100000, 36);
    expect(queuePercent('diarizing', 0, 36)).toBeGreaterThanOrEqual(stuck);
    expect(queuePercent('analyzing', 0, 36)).toBeGreaterThanOrEqual(
      queuePercent('diarizing', 100000, 36),
    );
    expect(queuePercent('analyzing', 100000, 36)).toBeLessThan(100);
  });

  it('un audio muy corto o un reloj atrasado no rompen el cálculo', () => {
    expect(queuePercent('queued', -5, 0)).toBe(2);
  });
});

describe('miniWave', () => {
  it('da las rayitas pedidas, entre 0.2 y 1', () => {
    const wave = miniWave(20, 26);
    expect(wave).toHaveLength(26);
    expect(wave.every((height) => height >= 0.2 && height <= 1)).toBe(true);
  });

  it('el mismo audio siempre sale igual y otro sale distinto', () => {
    expect(miniWave(20, 26)).toEqual(miniWave(20, 26));
    expect(miniWave(20, 26)).not.toEqual(miniWave(21, 26));
  });
});
