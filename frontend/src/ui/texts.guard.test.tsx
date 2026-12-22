// @vitest-environment jsdom
/**
 * Guarda de la regla de Benji (11-12/12/2026, «de verdad muy muy
 * importante»): nada de lo que ve un analista dice cómo ni con qué se hizo
 * algo. Ni «IA», ni el proveedor, ni el modelo, ni «motor», ni tokens, ni
 * costos en dinero. Los reportes son de fiscalía y se entregan a terceros.
 *
 * Las palabras salen de `backend/app/domain/technical_words.json`, la misma
 * lista que revisan los reportes PDF y HTML y los errores del backend; una
 * palabra nueva va ahí, con su ejemplo.
 *
 * Revisa:
 *
 * - todas las frases de `ui/texts.ts`: las cadenas y, cada función, llamada
 *   con argumentos de ejemplo (números, palabras, listas, sí/no/nulo);
 * - lo que dibujan las pantallas principales con datos inventados: el audio
 *   abierto con su análisis completo (tema, valoración, hablantes, temas para
 *   la fiscalía, posibles claves, palabras dudosas, un renglón corregido con
 *   su original abierto) y su ventana «Volver a transcribir»; el audio con el
 *   resumen de respaldo y volviendo a transcribirse; el de una letra unida a
 *   mano con otra («Letras unidas a mano», «Separar») y la ventana «Unir
 *   letras» con su aviso «Deshacer»; el que falló y el que
 *   no se pudo volver a transcribir, con su motivo como lo manda la API; el
 *   análisis sin tema ni temas para la fiscalía, y analizándose otra vez; la
 *   cola «En proceso» con un audio en cada etapa; la tabla de «Audios» con
 *   uno en cada estado; y una carpeta abierta con su tabla y «Generar
 *   reporte». El texto, y también `title`, `aria-label`, `placeholder`,
 *   `alt` y `aria-description`.
 *
 * Queda fuera la bitácora de superusuarios (`components/Access/auditText.ts`):
 * solo la ven ellos y ahí sí va lo técnico. Si esta prueba falla, la frase
 * nueva tiene que decirse sin el método.
 */
import { readFileSync } from 'node:fs';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AudioTable } from '../components/Audios/AudioTable';
import { AudioView } from '../components/Audios/AudioView';
import { CaseFolder } from '../components/Cases/CaseFolder';
import { QueuePanel } from '../components/Transcribe/QueuePanel';
import {
  type AiInsight,
  type Audio,
  type AudioAnalysis,
  type AudioLimits,
  type AudioStatus,
  NOT_EDITED,
  type Segment,
} from '../services/audios';
import type { Case } from '../services/cases';
import * as texts from './texts';

/** La lista de palabras del método, la misma de los reportes y los errores del backend. */
interface TechnicalWords {
  patterns: string[];
  caught: string[];
  allowed: string[];
}

// Vitest corre en la carpeta frontend/ (`npm run test`).
const WORDS = JSON.parse(
  readFileSync('../backend/app/domain/technical_words.json', 'utf8'),
) as TechnicalWords;

/** Lo que no puede decir la pantalla. */
const FORBIDDEN = new RegExp(WORDS.patterns.join('|'), 'i');

/** Los atributos que se leen o se ven al pasar el ratón. */
const READ_ATTRIBUTES = ['title', 'aria-label', 'placeholder', 'alt', 'aria-description'];

/** Argumentos de ejemplo: cada posición de una función prueba todos. */
const SAMPLE_ARGS: readonly unknown[] = [
  0,
  1,
  3,
  'high',
  'none',
  'Ana',
  ['Ana', 'Pepe'],
  true,
  false,
  null,
];

/** Todas las combinaciones de `SAMPLE_ARGS` para `arity` argumentos. */
function argumentSets(arity: number): unknown[][] {
  let sets: unknown[][] = [[]];
  for (let position = 0; position < arity; position += 1) {
    sets = sets.flatMap((set) => SAMPLE_ARGS.map((arg) => [...set, arg]));
  }
  return sets;
}

/**
 * Las frases de un valor de `texts.ts`, con su ruta («AUDIO_TEXTS.noSpeech»).
 * Una función se llama con cada combinación de ejemplo; las que truenan
 * (un tipo que no le toca) se saltan, pero cada función tiene que dar al
 * menos una frase.
 */
function phrasesOf(value: unknown, path: string, out: [string, string][]): void {
  if (typeof value === 'string') {
    out.push([path, value]);
  } else if (typeof value === 'function') {
    const fn = value as (...args: unknown[]) => unknown;
    let produced = 0;
    for (const args of argumentSets(fn.length)) {
      let result: unknown;
      try {
        result = fn(...args);
      } catch {
        continue;
      }
      const before = out.length;
      phrasesOf(result, `${path}(${args.map((arg) => JSON.stringify(arg)).join(', ')})`, out);
      produced += out.length - before;
    }
    if (produced === 0) out.push([path, '<la función no dio ninguna frase>']);
  } else if (Array.isArray(value)) {
    value.forEach((item, index) => {
      phrasesOf(item, `${path}[${String(index)}]`, out);
    });
  } else if (value !== null && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) phrasesOf(item, `${path}.${key}`, out);
  }
}

/** El texto y los atributos que se leen de todo lo dibujado. */
function shownTexts(root: HTMLElement): string[] {
  const shown = [root.textContent];
  root.querySelectorAll('*').forEach((element) => {
    for (const name of READ_ATTRIBUTES) {
      const value = element.getAttribute(name);
      if (value) shown.push(value);
    }
  });
  return shown;
}

function offenders(shown: readonly string[]): string[] {
  return shown.filter((text) => FORBIDDEN.test(text));
}

describe('la guarda misma', () => {
  it('atrapa lo que no se puede decir y deja pasar lo neutro', () => {
    for (const bad of [
      ...WORDS.caught,
      // Lo que la lista de antes dejaba pasar (revisión del 14/12/2026).
      'Los motores en la nube separan hablantes',
      'ElevenLabs separa hablantes',
      'según los modelos',
      'large-v3-turbo',
      '1,200 tokens',
      'gratis',
      'de pago',
      'Claude',
      'Ollama',
      'I.A.',
    ]) {
      expect(FORBIDDEN.test(bad), bad).toBe(true);
    }
    for (const good of WORDS.allowed) {
      expect(FORBIDDEN.test(good), good).toBe(false);
    }
  });
});

describe('ui/texts.ts', () => {
  it('ninguna frase dice cómo ni con qué se hizo algo', () => {
    const phrases: [string, string][] = [];
    for (const [name, value] of Object.entries(texts)) phrasesOf(value, name, phrases);

    // Que de verdad recorrió todo (las secciones grandes y sus funciones).
    expect(phrases.length).toBeGreaterThan(500);
    expect(phrases.filter(([, text]) => text.startsWith('<la función'))).toEqual([]);
    expect(phrases.filter(([, text]) => FORBIDDEN.test(text))).toEqual([]);
  });
});

// --- Las pantallas, con la API simulada ---------------------------------------

const AUDIO: Audio = {
  id: 7,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  caseId: null,
  name: 'llamada-sintetica.opus',
  mimeType: 'audio/ogg',
  sizeBytes: 48_000,
  durationSeconds: 37,
  status: 'done',
  cost: 1,
  // Lo técnico sigue llegando de la API; la pantalla no lo pinta.
  engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize',
  language: 'es',
  speakers: 2,
  error: '',
  attempts: 1,
  createdAt: '2026-12-14T18:00:00Z',
  finishedAt: '2026-12-14T18:00:10Z',
  purgeAt: '2027-03-14T18:00:00Z',
  playable: true,
  interestLevel: 70,
  interestLabel: 'high',
  topics: [],
  findingCount: 1,
  analysisRequested: false,
  subject: 'Entrega del jueves',
  category: 'drug_trafficking',
  aiLevel: 'high',
  redoPending: false,
};

const LIMITS: AudioLimits = {
  maxMb: 25,
  maxMinutes: 60,
  retentionDays: 90,
  extensions: ['mp3', 'opus'],
  engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize',
  separatesSpeakers: true,
};

const SEGMENTS: Segment[] = [
  {
    speaker: 'A',
    start: 0,
    end: 3,
    text: '¿Ya llegó el pollo a la bodega?',
    // «pollo»: una palabra dudosa, con su porcentaje.
    doubts: [{ start: 12, end: 17, probability: 0.42 }],
    ...NOT_EDITED,
  },
  {
    speaker: 'B',
    start: 3,
    end: 6,
    text: 'Sí, el jueves en la central.',
    doubts: [],
    // Corregido antes del análisis: su marca y su original, sin nota de «viejo».
    edited: true,
    editedBy: 'Ana López',
    editedAt: '2026-12-14T18:00:30Z',
    originalText: 'Sí, el jueves en la centrar.',
    originalSpeaker: 'B',
    changedAt: '2026-12-14T18:00:30Z',
    joined: 0,
  },
];

const INSIGHT: AiInsight = {
  subject: { title: 'Entrega del jueves', description: 'Acuerdan una entrega en la central.' },
  category: 'drug_trafficking',
  aiLevel: 'high',
  aiLevelReason: 'Hablan de una entrega en clave.',
  speakers: [
    {
      label: 'A',
      role: 'caller',
      description: 'Pide la entrega.',
      alias: 'Chuy',
      aliasConfidence: 'low',
      evidence: { segment: 0, seconds: 0, quote: 'Ya llegó el pollo' },
      sameAs: null,
    },
    {
      label: 'B',
      role: 'unknown',
      description: '',
      alias: null,
      aliasConfidence: 'high',
      evidence: null,
      sameAs: 'A',
    },
  ],
  topics: [
    {
      category: 'drug_trafficking',
      term: 'el pollo',
      meaning: 'Cocaína',
      confidence: 'medium',
      evidence: { segment: 0, seconds: 0, quote: 'llegó el pollo' },
    },
  ],
  codeSuggestions: [
    {
      category: 'drug_trafficking',
      term: 'la central',
      meaning: 'Punto de entrega',
      confidence: 'low',
      evidence: { segment: 1, seconds: 3, quote: 'el jueves en la central' },
    },
  ],
  places: [{ text: 'la bodega', segment: 0, seconds: 0 }],
  times: [{ text: 'el jueves', segment: 1, seconds: 3 }],
  // Hubo descartados: la pantalla no lo dice (es del método).
  discarded: 3,
};

const ANALYSIS: AudioAnalysis = {
  level: 70,
  label: 'high',
  summary: 'Acuerdan una entrega para el jueves.',
  summaryEngine: 'openai/gpt-6-luna',
  topics: [{ topicId: 1, name: 'Narcotráfico', color: 'violet', hits: 1, distinct: 1, score: 70 }],
  findings: [
    {
      segment: 0,
      start: 12,
      end: 17,
      seconds: 0,
      term: 'pollo',
      meaning: 'Cocaína',
      topicId: 1,
      topicName: 'Narcotráfico',
      color: 'violet',
    },
  ],
  analyzedAt: '2026-12-14T18:01:00Z',
  insight: INSIGHT,
};

const FOLDER: Case = {
  id: 3,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  name: 'Carpeta de prueba',
  notes: 'Llamadas del 8 de diciembre.',
  status: 'open',
  audioCount: 8,
  valuation: { high: 1, medium: 0, low: 1, none: 0, pending: 0 },
  durationSeconds: 120,
  topTopic: null,
  sharedWith: [],
  createdAt: '2026-12-01T18:00:00Z',
  updatedAt: '2026-12-02T18:00:00Z',
};

// Los motivos de falla, tal como los manda la API: ya neutros
// (`shown_error` y las frases de `backend/app/domain/transcription.py`).
const UNTRANSCRIBED = 'No se pudo transcribir este audio.';
const UNAVAILABLE_GAVE_UP =
  'El servicio de transcripción no está disponible; avisa a un superusuario.';

/** La lista de «Audios»: uno en cada estado, con y sin interés, analizándose y uno que falló. */
const LISTED: Audio[] = [
  ...(['queued', 'transcribing', 'diarizing', 'analyzing'] as const).map((status, index) => ({
    ...AUDIO,
    id: 200 + index,
    name: `audio-${status}.opus`,
    status,
    interestLevel: null,
    interestLabel: null,
    subject: '',
    category: null,
    aiLevel: null,
  })),
  {
    ...AUDIO,
    id: 210,
    caseId: FOLDER.id,
    topics: [
      { topicId: 1, name: 'Narcotráfico', color: 'violet', hits: 1, distinct: 1, score: 70 },
    ],
  },
  { ...AUDIO, id: 211, name: 'reanalizando.opus', analysisRequested: true },
  {
    ...AUDIO,
    id: 212,
    name: 'sin-interes.opus',
    interestLevel: null,
    interestLabel: null,
    category: null,
    aiLevel: null,
  },
  {
    ...AUDIO,
    id: 213,
    name: 'fallo.opus',
    status: 'failed',
    error: UNTRANSCRIBED,
    interestLevel: null,
    interestLabel: null,
    subject: '',
    category: null,
    aiLevel: null,
  },
];

const api = vi.hoisted(() => ({
  audio: null as Audio | null,
  segments: [] as Segment[],
  analysis: null as AudioAnalysis | null,
  queue: [] as Audio[],
  list: [] as Audio[],
  folder: null as Case | null,
}));

vi.mock('../hooks/useAudios', () => {
  const idle = () => ({ mutate: vi.fn(), reset: vi.fn(), isPending: false, error: null });
  return {
    useAudioList: () => ({
      data: { pages: [{ items: api.list, nextBefore: null }] },
      isPending: false,
      error: null,
      hasNextPage: false,
      isFetchingNextPage: false,
      fetchNextPage: vi.fn(),
    }),
    useAudio: () => ({
      data: {
        audio: api.audio,
        segments: api.segments,
        analysis: api.analysis,
        editedSegments: api.segments.filter((segment) => segment.edited).length,
        canEdit: true,
        speakerNames: {},
      },
      error: null,
    }),
    useAudioLimits: () => ({ data: LIMITS }),
    useQueue: () => ({ items: api.queue, isPending: false, error: null }),
    useRetryAudio: idle,
    useDeleteAudio: idle,
    useAnalyzeAudio: idle,
    useUpdateAudio: idle,
    useEditSegment: idle,
    useRestoreSegment: idle,
    useMergeSpeakers: () => ({
      mutate: (_request: unknown, options: { onSuccess: (result: unknown) => void }) => {
        options.onSuccess({ lines: 1, positions: [1] });
      },
      reset: vi.fn(),
      isPending: false,
      error: null,
    }),
    useSplitSpeaker: idle,
    useJoinSegment: idle,
    useUnjoinSegment: idle,
    useNameSpeaker: idle,
    useIsSuperuser: () => false,
    useRetranscribeAudio: idle,
  };
});

vi.mock('../hooks/useCases', () => ({
  useCases: () => ({ data: api.folder ? [api.folder] : [] }),
  useCase: () => ({ data: api.folder, error: null, isPending: false }),
  useDeleteCase: () => ({ mutate: vi.fn(), isPending: false, error: null }),
}));

function renderAudio() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AudioView id={AUDIO.id} onDeleted={vi.fn()} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  api.audio = AUDIO;
  api.segments = SEGMENTS;
  api.analysis = ANALYSIS;
  api.queue = [];
  api.list = LISTED;
  api.folder = FOLDER;
});

afterEach(() => {
  cleanup();
});

/**
 * Las palabras prohibidas en toda la ficha del audio. Desde la F8 va de
 * corrido, sin pestañas: se abren los datos del archivo (plegados) y se
 * revisa todo de una vez.
 */
function offendersInWholeSheet(): string[] {
  for (const fold of document.querySelectorAll('details')) fold.open = true;
  expect(document.querySelectorAll('.tr-notas-panel > *').length).toBeGreaterThan(0);
  return offenders(shownTexts(document.body));
}

describe('las pantallas', () => {
  it('el audio abierto con todo su análisis y su original abierto', () => {
    renderAudio();
    // Que sí dibujó lo que importa.
    // El tema es el título del audio y, en la ficha, de qué trata.
    expect(screen.getByRole('heading', { level: 3, name: 'Entrega del jueves' })).toBeTruthy();
    expect(
      within(screen.getByRole('region', { name: 'Tema de la conversación' })).getByText(
        'Acuerdan una entrega en la central.',
      ),
    ).toBeTruthy();
    expect(
      within(screen.getByRole('region', { name: 'Valoración' })).getByText('Alta'),
    ).toBeTruthy();
    expect(screen.getAllByText('posiblemente la misma voz que A').length).toBeGreaterThan(0);
    // El resumen va al final de la ficha, antes de los datos del archivo.
    expect(
      screen.getByText('Revísalo contra el audio.', { selector: '.tr-summary-note' }),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Ver original' }));
    expect(screen.getByText('Texto original', { exact: false })).toBeTruthy();

    expect(offendersInWholeSheet()).toEqual([]);
    expect(document.body.textContent).not.toMatch(/descart/);
  });

  it('una letra unida a mano, la ventana «Unir letras» y su aviso «Deshacer»', () => {
    // A y B se ofrecen para unir; C ya se unió con A.
    api.segments = [
      ...SEGMENTS,
      {
        speaker: 'A',
        start: 6,
        end: 8,
        text: 'Va.',
        doubts: [],
        edited: true,
        editedBy: 'Ana López',
        editedAt: '2026-12-14T18:00:40Z',
        originalText: 'Va.',
        originalSpeaker: 'C',
        changedAt: '2026-12-14T18:00:40Z',
        joined: 0,
      },
    ];
    renderAudio();
    expect(screen.getByText('Letras unidas a mano: C → A')).toBeTruthy();
    expect(
      screen.getByRole('button', { name: 'Separar C: sus renglones regresan a C' }),
    ).toBeTruthy();
    // B es «la misma voz» que A: el botón directo.
    fireEvent.click(screen.getByRole('button', { name: 'Unir con A: letra B' }));
    const dialog = screen.getByRole('dialog', { name: 'Unir letras' });
    expect(within(dialog).getByText(/pasará a A/)).toBeTruthy();
    expect(offenders(shownTexts(dialog))).toEqual([]);

    fireEvent.click(within(dialog).getByRole('button', { name: 'Unir' }));
    // Lo dicen el aviso y la región del lector de pantalla.
    expect(screen.getAllByText('B se unió con A.')).toHaveLength(2);
    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('la ventana «Volver a transcribir»', () => {
    renderAudio();
    fireEvent.click(screen.getByRole('button', { name: 'Más acciones' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Volver a transcribir' }));
    const dialog = screen.getByRole('dialog', { name: '¿Volver a transcribir?' });
    expect(within(dialog).getByText(/separando hablantes/)).toBeTruthy();

    expect(offenders(shownTexts(dialog))).toEqual([]);
  });

  it('el resumen de respaldo y el audio que se vuelve a transcribir', () => {
    api.audio = { ...AUDIO, redoPending: true };
    api.analysis = {
      ...ANALYSIS,
      summaryEngine: 'extractivo (sin IA: el motor no respondió)',
      insight: null,
    };
    renderAudio();
    expect(screen.getByText('Resumen breve: las frases con más hallazgos.')).toBeTruthy();
    expect(screen.getByText(/^Volviendo a transcribir\./)).toBeTruthy();

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('un audio sin habla y sin análisis', () => {
    api.segments = [];
    api.analysis = null;
    renderAudio();
    expect(screen.getByText('No se encontró habla en este audio.')).toBeTruthy();

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('la cola «En proceso», con un audio en cada etapa', () => {
    const stages: AudioStatus[] = [
      'queued',
      'transcribing',
      'diarizing',
      'analyzing',
      'done',
      'failed',
    ];
    api.queue = stages.map((status, index) => ({
      ...AUDIO,
      id: 100 + index,
      name: `audio-${status}.opus`,
      status,
      error: status === 'failed' ? 'No se pudo transcribir este audio.' : '',
    }));
    render(<QueuePanel selectedId={null} onSelect={vi.fn()} onFinished={vi.fn()} />);
    expect(screen.getByText(/Separando hablantes/)).toBeTruthy();
    expect(
      screen.getByText('Tarda un poco menos de lo que dura el audio. No hace falta recargar.'),
    ).toBeTruthy();

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('un audio que falló, con su motivo', () => {
    api.audio = {
      ...AUDIO,
      status: 'failed',
      error: UNTRANSCRIBED,
      finishedAt: null,
      interestLevel: null,
      interestLabel: null,
      subject: '',
    };
    api.segments = [];
    api.analysis = null;
    renderAudio();
    const shown = document.body.textContent;
    expect(shown).toContain(texts.AUDIO_TEXTS.failedTitle);
    expect(shown).toContain(UNTRANSCRIBED);
    expect(shown).toContain(texts.AUDIO_TEXTS.failedNoCharge);

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('«No se pudo volver a transcribir», con su motivo', () => {
    api.audio = { ...AUDIO, error: UNAVAILABLE_GAVE_UP };
    renderAudio();
    expect(screen.getByText(texts.AUDIO_TEXTS.redoFailed(UNAVAILABLE_GAVE_UP))).toBeTruthy();

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('el análisis sin tema ni temas para la fiscalía, y analizándose otra vez', () => {
    api.analysis = {
      ...ANALYSIS,
      level: 0,
      label: 'none',
      summary: '',
      topics: [],
      findings: [],
      insight: {
        ...INSIGHT,
        subject: { title: '', description: '' },
        topics: [],
        codeSuggestions: [],
        places: [],
        times: [],
      },
    };
    renderAudio();
    expect(screen.getByText(texts.INSIGHT_TEXTS.subjectMissing)).toBeTruthy();
    expect(offendersInWholeSheet()).toEqual([]);
    expect(screen.getByText(texts.AUDIO_TEXTS.evidenceEmpty)).toBeTruthy();
    cleanup();

    api.audio = { ...AUDIO, analysisRequested: true };
    renderAudio();
    expect(screen.getByText(texts.ANALYSIS_TEXTS.analyzingNote)).toBeTruthy();
    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('la tabla de «Audios», con un audio en cada estado', () => {
    render(
      <AudioTable
        filters={{ status: null, caseId: null, mine: false, q: '' }}
        emptyText={texts.CASE_TEXTS.noAudios}
      />,
    );
    // Con la carpeta y quién lo subió, un audio analizándose y el motivo del que falló.
    expect(screen.getAllByText(texts.AUDIO_TEXTS.noFolder).length).toBeGreaterThan(0);
    expect(screen.getByText(texts.ANALYSIS_TEXTS.analyzing)).toBeTruthy();
    expect(screen.getByText(UNTRANSCRIBED)).toBeTruthy();
    // La valoración del análisis, con su categoría.
    expect(screen.getAllByTitle(/Valoración: Alta/).length).toBeGreaterThan(0);

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });

  it('una carpeta abierta, con su tabla y «Generar reporte»', () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <CaseFolder id={FOLDER.id} />
      </QueryClientProvider>,
    );
    expect(screen.getByRole('heading', { level: 2, name: FOLDER.name })).toBeTruthy();
    expect(screen.getByText(UNTRANSCRIBED)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(texts.REPORT_TEXTS.generate) }));
    expect(screen.getByRole('dialog')).toBeTruthy();

    expect(offenders(shownTexts(document.body))).toEqual([]);
  });
});
