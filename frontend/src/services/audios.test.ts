/**
 * El cliente de `/audios` (F3): la forma de lo que llega, la dirección de la
 * lista con sus filtros, y la subida con su avance (el nombre del archivo va
 * en el encabezado `X-Audio-Name`, nunca en la dirección) y, desde la F4,
 * el análisis, el filtro por interés y «Volver a analizar». F7: lo que dijo
 * la IA (leído con tolerancia), las palabras dudosas, el motor de hoy y
 * «Volver a transcribir»; y (parte 2) corregir a mano un renglón,
 * restaurar su original y unir dos letras de hablante (y separarlas).
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { apiUrl } from '../config/api';
import {
  analyzeAllAudios,
  analyzeAudio,
  type AudioFilters,
  changedSegment,
  deleteAudio,
  editSegment,
  getAudio,
  getAudioLimits,
  joinSegment,
  listAudios,
  listUrl,
  mergeSpeakers,
  nameSpeaker,
  MAX_PAGE,
  NOT_EDITED,
  parseAnalysis,
  parseAudio,
  parseDoubt,
  parseFinding,
  parseInsight,
  parseSegment,
  restoreSegment,
  retranscribeAudio,
  retryAudio,
  splitSpeaker,
  unjoinSegment,
  updateAudio,
  uploadAudio,
} from './audios';
import { ApiError } from './http';

const AUDIO = {
  id: 7,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  caseId: null,
  name: 'llamada 1.opus',
  mimeType: 'audio/ogg',
  sizeBytes: 48_000,
  durationSeconds: 12.5,
  status: 'done',
  cost: 1,
  engine: 'whisper/large-v3-turbo',
  language: 'es',
  speakers: 1,
  error: '',
  attempts: 1,
  createdAt: '2026-12-09T18:00:00Z',
  finishedAt: '2026-12-09T18:00:20Z',
  purgeAt: '2027-03-09T18:00:00Z',
  playable: true,
  interestLevel: 82,
  interestLabel: 'high',
  topics: [{ topicId: 1, name: 'Narcotráfico', color: 'violet', hits: 2, distinct: 1, score: 82 }],
  findingCount: 2,
  analysisRequested: false,
  subject: '',
  category: null,
  aiLevel: null,
  redoPending: false,
};

const NO_FILTERS: AudioFilters = { status: null, caseId: null, mine: false, q: '' };

function reply(body: unknown, status = 200) {
  const spy = vi.fn<typeof fetch>(() =>
    Promise.resolve(
      status === 204
        ? new Response(null, { status })
        : new Response(JSON.stringify(body), {
            status,
            headers: { 'Content-Type': 'application/json' },
          }),
    ),
  );
  vi.stubGlobal('fetch', spy);
  return spy;
}

function sent(spy: ReturnType<typeof reply>) {
  const [url, init] = spy.mock.calls[0] ?? [];
  return {
    url: url as string,
    method: init?.method ?? 'GET',
    body: init?.body ? (JSON.parse(init.body as string) as unknown) : undefined,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('parseAudio', () => {
  it('acepta un audio completo', () => {
    expect(parseAudio(AUDIO)).toEqual(AUDIO);
  });

  it('acepta la etapa «Separando hablantes» (F7)', () => {
    expect(parseAudio({ ...AUDIO, status: 'diarizing' }).status).toBe('diarizing');
  });

  it('rechaza un estado que no conoce', () => {
    expect(() => parseAudio({ ...AUDIO, status: 'perdido' })).toThrow(ApiError);
  });

  it('rechaza un audio sin nombre o sin fechas', () => {
    expect(() => parseAudio({ ...AUDIO, name: 3 })).toThrow(ApiError);
    expect(() => parseAudio({ ...AUDIO, purgeAt: null })).toThrow(ApiError);
  });

  it('lo que no viene queda vacío, sin romperse', () => {
    const audio = parseAudio({ ...AUDIO, engine: undefined, error: undefined, mine: undefined });
    expect(audio).toMatchObject({ engine: '', error: '', mine: false });
  });

  it('sin análisis (o de un servidor de antes de la F4), el interés queda vacío', () => {
    const audio = parseAudio({
      ...AUDIO,
      interestLevel: null,
      interestLabel: undefined,
      topics: undefined,
      findingCount: undefined,
      analysisRequested: undefined,
    });
    expect(audio).toMatchObject({
      interestLevel: null,
      interestLabel: null,
      topics: [],
      findingCount: 0,
      analysisRequested: false,
    });
  });

  it('trae el tema, la categoría de la IA y si se está volviendo a transcribir (F7)', () => {
    const audio = parseAudio({
      ...AUDIO,
      subject: 'Entrega de diez kilos',
      category: 'drug_trafficking',
      aiLevel: 'medium',
      redoPending: true,
    });
    expect(audio).toMatchObject({
      subject: 'Entrega de diez kilos',
      category: 'drug_trafficking',
      aiLevel: 'medium',
      redoPending: true,
    });
  });

  it('de un servidor de antes de la F7, sin tema, sin categoría y sin pedido', () => {
    const audio = parseAudio({
      ...AUDIO,
      subject: undefined,
      category: 'piratería',
      aiLevel: 'altísima',
      redoPending: 'sí',
    });
    expect(audio).toMatchObject({
      subject: '',
      category: null,
      aiLevel: null,
      redoPending: false,
    });
  });

  it('un nivel fuera de 0 a 100 o una etiqueta que no conoce no se muestran', () => {
    expect(parseAudio({ ...AUDIO, interestLevel: 120, interestLabel: 'enorme' })).toMatchObject({
      interestLevel: null,
      interestLabel: null,
    });
  });
});

const FINDING = {
  segment: 0,
  start: 4,
  end: 12,
  seconds: 1.5,
  term: 'el pollo',
  meaning: 'Cocaína',
  topicId: 1,
  topicName: 'Narcotráfico',
  color: 'violet',
};

const ANALYSIS = {
  level: 82,
  label: 'high',
  summary: 'Hablan de una entrega.',
  summaryEngine: 'extractivo',
  topics: AUDIO.topics,
  findings: [FINDING],
  analyzedAt: '2026-12-09T18:01:00Z',
  insight: null,
};

/** Lo que dijo la IA de una llamada sintética, como lo manda la API (B.4 de la F7). */
const EVIDENCE = { segment: 4, seconds: 11.2, quote: '¿y la merca viene limpia?' };
const INSIGHT = {
  subject: {
    title: 'Entrega de diez kilos en una bodega',
    description: 'B avisa a A que la mercancía llega el jueves.',
  },
  category: 'drug_trafficking',
  aiLevel: 'high',
  aiLevelReason: 'Hablan de recibir y repartir diez kilos evitando a la policía.',
  speakers: [
    {
      label: 'A',
      role: 'callee',
      description: 'Pregunta por la mercancía.',
      alias: 'Chuy',
      aliasConfidence: 'medium',
      evidence: { segment: 0, seconds: 0.54, quote: '¿qué onda, Chuy?' },
      sameAs: null,
    },
    {
      label: 'B',
      role: 'caller',
      description: 'Avisa de la entrega.',
      alias: null,
      aliasConfidence: 'low',
      evidence: null,
      sameAs: 'A',
    },
  ],
  topics: [
    {
      category: 'drug_trafficking',
      term: 'la merca',
      meaning: 'Probablemente droga.',
      confidence: 'high',
      evidence: EVIDENCE,
    },
  ],
  codeSuggestions: [
    {
      category: 'drug_trafficking',
      term: 'cortar',
      meaning: 'Diluir la droga.',
      confidence: 'medium',
      evidence: EVIDENCE,
    },
  ],
  places: [{ text: 'la bodega de la colonia Industrial', segment: 2, seconds: 6.1 }],
  times: [{ text: 'a las seis', segment: 9, seconds: 31 }],
  discarded: 1,
};

describe('parseAnalysis', () => {
  it('acepta un análisis completo', () => {
    expect(parseAnalysis(ANALYSIS)).toEqual(ANALYSIS);
  });

  it('de un servidor de antes de la F7 (sin insight), la IA queda en null', () => {
    const old: Record<string, unknown> = { ...ANALYSIS };
    delete old.insight;
    expect(parseAnalysis(old)?.insight).toBeNull();
  });

  it('trae lo que dijo la IA', () => {
    expect(parseAnalysis({ ...ANALYSIS, insight: INSIGHT })?.insight).toEqual(INSIGHT);
  });

  it('todavía sin análisis es null', () => {
    expect(parseAnalysis(null)).toBeNull();
    expect(parseAnalysis(undefined)).toBeNull();
  });

  it('rechaza un nivel o una etiqueta que no conoce', () => {
    expect(() => parseAnalysis({ ...ANALYSIS, level: -1 })).toThrow(ApiError);
    expect(() => parseAnalysis({ ...ANALYSIS, label: 'enorme' })).toThrow(ApiError);
    expect(() => parseAnalysis({ ...ANALYSIS, findings: 'no' })).toThrow(ApiError);
  });

  it('un hallazgo de un tema que ya se borró no tiene id; sin significado queda vacío', () => {
    expect(parseFinding({ ...FINDING, topicId: null, meaning: undefined })).toMatchObject({
      topicId: null,
      meaning: '',
    });
    expect(() => parseFinding({ ...FINDING, start: -1 })).toThrow(ApiError);
    expect(() => parseFinding({ ...FINDING, term: 3 })).toThrow(ApiError);
  });
});

describe('parseInsight', () => {
  it('acepta un análisis de la IA completo', () => {
    expect(parseInsight(INSIGHT)).toEqual(INSIGHT);
  });

  it('sin objeto, sin tema o sin categoría no hay análisis de la IA', () => {
    expect(parseInsight(null)).toBeNull();
    expect(parseInsight('texto')).toBeNull();
    expect(parseInsight({ ...INSIGHT, subject: undefined })).toBeNull();
    expect(parseInsight({ ...INSIGHT, category: undefined })).toBeNull();
    expect(parseInsight({ ...INSIGHT, category: null })).toBeNull();
  });

  it('un elemento con mala forma se salta sin romper lo demás', () => {
    const insight = parseInsight({
      ...INSIGHT,
      speakers: [INSIGHT.speakers[0], { label: 'C', role: 'jefe', aliasConfidence: 'low' }, 7],
      topics: [
        INSIGHT.topics[0],
        { ...INSIGHT.topics[0], category: 'piratería' },
        { ...INSIGHT.topics[0], confidence: 'total' },
        { ...INSIGHT.topics[0], evidence: { segment: -1, seconds: 0, quote: 'x' } },
        { ...INSIGHT.topics[0], term: '' },
      ],
      codeSuggestions: 'no es lista',
      places: [{ text: '', segment: 0, seconds: 0 }, INSIGHT.places[0]],
      times: [{ text: 'a las seis', segment: 'nueve', seconds: 31 }],
    });
    expect(insight?.speakers).toEqual([INSIGHT.speakers[0]]);
    expect(insight?.topics).toEqual(INSIGHT.topics);
    expect(insight?.codeSuggestions).toEqual([]);
    expect(insight?.places).toEqual(INSIGHT.places);
    expect(insight?.times).toEqual([]);
  });

  it('sameAs: otra letra; null si no viene (servidor de antes) o no es texto', () => {
    // Un hablante como lo manda un servidor de antes del 14/12/2026: sin sameAs.
    const old: Record<string, unknown> = { ...INSIGHT.speakers[0] };
    delete old.sameAs;
    const insight = parseInsight({
      ...INSIGHT,
      speakers: [old, { ...old, label: 'C', sameAs: 7 }, { ...old, label: 'D', sameAs: '' }],
    });
    expect(insight?.speakers.map((s) => [s.label, s.sameAs])).toEqual([
      ['A', null],
      ['C', null],
      ['D', null],
    ]);
  });

  it('una categoría que no conoce queda como «otro posible delito»', () => {
    expect(parseInsight({ ...INSIGHT, category: 'piratería' })?.category).toBe('other_crime');
  });

  it('lo que falta queda vacío; una cita rota deja al hablante sin cita', () => {
    const insight = parseInsight({
      subject: { title: 7 },
      category: 'none',
      aiLevel: 'altísimo',
      speakers: [{ ...INSIGHT.speakers[0], alias: '', evidence: { quote: 3 } }],
      discarded: -2,
    });
    expect(insight).toEqual({
      subject: { title: '', description: '' },
      category: 'none',
      aiLevel: 'none',
      aiLevelReason: '',
      speakers: [{ ...INSIGHT.speakers[0], alias: null, evidence: null }],
      topics: [],
      codeSuggestions: [],
      places: [],
      times: [],
      discarded: 0,
    });
  });
});

describe('palabras dudosas', () => {
  const SEGMENT = { speaker: 'A', start: 0.54, end: 2.54, text: 'Bueno, ¿qué onda, Chuy?' };

  it('un renglón sin doubts (de antes de la F7) queda con la lista vacía', () => {
    expect(parseSegment(SEGMENT)).toEqual({ ...SEGMENT, doubts: [], ...NOT_EDITED });
  });

  it('lee las dudas y salta las que no cuadran', () => {
    const doubt = { start: 18, end: 22, probability: 0.42 };
    expect(
      parseSegment({
        ...SEGMENT,
        doubts: [
          doubt,
          { start: 5, end: 5, probability: 0.3 },
          { start: 1, end: 3, probability: 1.5 },
          { start: -1, end: 3, probability: 0.2 },
          'x',
        ],
      }).doubts,
    ).toEqual([doubt]);
    expect(parseDoubt({ start: 0, end: 4, probability: Number.NaN })).toBeNull();
  });
});

describe('listUrl', () => {
  it('sin filtros solo lleva el límite', () => {
    expect(listUrl(NO_FILTERS, null)).toBe(`${apiUrl('audios')}?limit=50`);
  });

  it('lleva estado, carpeta, solo míos, búsqueda y cursor', () => {
    const url = new URL(
      listUrl({ status: 'active', caseId: 3, mine: true, q: '  llamada ' }, 120, 20),
      'http://x/',
    );
    expect(Object.fromEntries(url.searchParams)).toEqual({
      status: 'active',
      caseId: '3',
      mine: 'true',
      q: 'llamada',
      before: '120',
      limit: '20',
    });
  });

  it('el interés se repite por cada nivel elegido', () => {
    const url = new URL(listUrl({ ...NO_FILTERS, interest: ['high', 'none'] }, null), 'http://x/');
    expect(url.searchParams.getAll('interest')).toEqual(['high', 'none']);
    expect(listUrl({ ...NO_FILTERS, interest: [] }, null)).not.toContain('interest');
  });

  it('no pide más de lo que da el servidor', () => {
    expect(listUrl(NO_FILTERS, null, 1000)).toContain(`limit=${String(MAX_PAGE)}`);
  });
});

describe('llamadas', () => {
  it('lee los límites de subida', async () => {
    reply({ maxMb: 25, maxMinutes: 30, retentionDays: 90, extensions: ['OPUS', 'mp3', 4] });
    await expect(getAudioLimits()).resolves.toEqual({
      maxMb: 25,
      maxMinutes: 30,
      retentionDays: 90,
      extensions: ['opus', 'mp3'],
      engine: '',
      separatesSpeakers: null,
    });
  });

  it('los límites dicen con qué motor se transcribe hoy (F7)', async () => {
    const engine = 'openai/gpt-transcribe+gpt-4o-transcribe-diarize';
    reply({
      maxMb: 25,
      maxMinutes: 60,
      retentionDays: 90,
      extensions: ['mp3'],
      engine,
      separatesSpeakers: true,
    });
    await expect(getAudioLimits()).resolves.toMatchObject({ engine, separatesSpeakers: true });
  });

  it('pide una página y su cursor', async () => {
    reply({ items: [AUDIO], nextBefore: 7 });
    await expect(listAudios(NO_FILTERS, null)).resolves.toEqual({
      items: [AUDIO],
      nextBefore: 7,
    });
  });

  it('pide un audio con su texto', async () => {
    const spy = reply({
      audio: AUDIO,
      segments: [{ speaker: 'A', start: 0, end: 2, text: 'Hola' }],
    });
    const detail = await getAudio(7);
    expect(sent(spy).url).toBe(apiUrl('audios/7'));
    expect(detail.segments).toEqual([
      { speaker: 'A', start: 0, end: 2, text: 'Hola', doubts: [], ...NOT_EDITED },
    ]);
    expect(detail).toMatchObject({ editedSegments: 0, canEdit: false });
    expect(detail.analysis).toBeNull();
  });

  it('el audio llega con su análisis', async () => {
    reply({ audio: AUDIO, segments: [], analysis: ANALYSIS });
    const detail = await getAudio(7);
    expect(detail.analysis).toMatchObject({ level: 82, label: 'high', findings: [FINDING] });
  });

  it('volver a analizar uno o todos se pide con POST', async () => {
    let spy = reply({ ...AUDIO, analysisRequested: true });
    await expect(analyzeAudio(7)).resolves.toMatchObject({ analysisRequested: true });
    expect(sent(spy)).toMatchObject({ url: apiUrl('audios/7/analyze'), method: 'POST' });
    spy = reply({ count: 3 });
    await expect(analyzeAllAudios()).resolves.toEqual({ count: 3 });
    expect(sent(spy)).toMatchObject({ url: apiUrl('audios/analyze'), method: 'POST' });
    reply({ count: 'muchos' });
    await expect(analyzeAllAudios()).rejects.toBeInstanceOf(ApiError);
  });

  it('volver a transcribir se pide con POST y regresa el audio en la cola (F7)', async () => {
    const spy = reply({ ...AUDIO, status: 'queued', redoPending: true }, 202);
    await expect(retranscribeAudio(7)).resolves.toMatchObject({
      status: 'queued',
      redoPending: true,
    });
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/retranscribe'),
      method: 'POST',
      body: undefined,
    });
  });

  it('volver a transcribir uno que no está listo llega con el mensaje del servidor', async () => {
    reply(
      {
        error: {
          code: 'audio_not_retranscribable',
          message: 'Solo se vuelve a transcribir un audio ya transcrito y con su archivo.',
        },
      },
      409,
    );
    await expect(retranscribeAudio(7)).rejects.toMatchObject({
      code: 'audio_not_retranscribable',
      status: 409,
    });
  });

  it('renombra o mueve con PATCH y solo lo que cambia', async () => {
    const spy = reply({ ...AUDIO, caseId: 3 });
    await updateAudio(7, { caseId: 3 });
    expect(sent(spy)).toEqual({ url: apiUrl('audios/7'), method: 'PATCH', body: { caseId: 3 } });
  });

  it('reintenta con POST y borra con DELETE', async () => {
    let spy = reply({ ...AUDIO, status: 'queued' });
    await retryAudio(7);
    expect(sent(spy)).toMatchObject({ url: apiUrl('audios/7/retry'), method: 'POST' });
    spy = reply(null, 204);
    await deleteAudio(7);
    expect(sent(spy)).toMatchObject({ url: apiUrl('audios/7'), method: 'DELETE' });
  });

  it('muestra el mensaje del servidor tal cual', async () => {
    reply(
      { error: { code: 'insufficient_credits', message: 'No te alcanzan los créditos.' } },
      409,
    );
    await expect(retryAudio(7)).rejects.toMatchObject({
      code: 'insufficient_credits',
      message: 'No te alcanzan los créditos.',
      status: 409,
    });
  });
});

describe('corrección a mano (F7, parte 2)', () => {
  const EDITED = {
    speaker: 'B',
    start: 2,
    end: 4,
    text: '¿Ya llegó el pollo?',
    doubts: [],
    edited: true,
    editedBy: 'Ana López',
    editedAt: '2026-12-14T19:05:00Z',
    originalText: '¿Ya llegó el polo?',
    originalSpeaker: 'A',
    changedAt: '2026-12-14T19:05:00Z',
    joined: 0,
  };

  it('un renglón corregido trae quién, cuándo y lo de la máquina', () => {
    expect(parseSegment(EDITED)).toEqual(EDITED);
  });

  it('uno sin corregir (o de un servidor de antes) queda sin corrección', () => {
    // Restaurado: ya no está corregido, pero cambió (sus hallazgos viejos no cuadran).
    expect(parseSegment({ ...EDITED, edited: false })).toEqual({
      ...EDITED,
      ...NOT_EDITED,
      changedAt: '2026-12-14T19:05:00Z',
      joined: 0,
    });
    expect(parseSegment({ ...EDITED, edited: false, changedAt: undefined })).toMatchObject(
      NOT_EDITED,
    );
    expect(parseSegment({ ...EDITED, edited: 'sí' }).edited).toBe(false);
  });

  it('un dato de la corrección con mala forma queda vacío, sin romper el renglón', () => {
    expect(parseSegment({ ...EDITED, editedBy: 3, editedAt: 5, originalText: null })).toMatchObject(
      { edited: true, editedBy: null, editedAt: null, originalText: null },
    );
  });

  it('el detalle dice cuántos renglones se corrigieron y si se puede corregir', async () => {
    reply({ audio: { ...AUDIO, editedSegments: 2, canEdit: true }, segments: [EDITED] });
    const detail = await getAudio(7);
    expect(detail).toMatchObject({ editedSegments: 2, canEdit: true });
    expect(detail.segments[0]?.edited).toBe(true);
  });

  it('corregir manda PATCH al renglón con el texto de la pantalla', async () => {
    const spy = reply({ ...EDITED, position: 3, analysisPending: true });
    const result = await editSegment(7, 3, {
      text: '¿Ya llegó el pollo?',
      baseText: 'x',
      baseSpeaker: 'A',
    });
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/segments/3'),
      method: 'PATCH',
      body: { text: '¿Ya llegó el pollo?', baseText: 'x', baseSpeaker: 'A' },
    });
    expect(result).toEqual({ position: 3, segment: EDITED, analysisPending: true });
  });

  it('restaurar manda POST a …/restore', async () => {
    const spy = reply({ ...EDITED, ...NOT_EDITED, position: 0, analysisPending: true });
    const result = await restoreSegment(7, 0);
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/segments/0/restore'),
      method: 'POST',
      body: undefined,
    });
    expect(result.segment.edited).toBe(false);
  });

  it('una respuesta sin su número de renglón no se acepta', async () => {
    reply({ ...EDITED, analysisPending: true });
    await expect(restoreSegment(7, 0)).rejects.toMatchObject({ code: 'bad_format' });
  });

  it('si alguien más lo cambió, dice lo que dice ahora', async () => {
    reply(
      {
        error: {
          code: 'segment_changed',
          message: 'Alguien más cambió este renglón mientras lo editabas.',
          details: { current_text: 'Ya cambió.', current_speaker: 'B' },
        },
      },
      409,
    );
    const error: unknown = await editSegment(7, 0, {
      text: 'Mío',
      baseText: 'Antes',
      baseSpeaker: 'A',
    }).catch((caught: unknown) => caught);
    expect(changedSegment(error)).toEqual({ text: 'Ya cambió.', speaker: 'B' });
    expect(changedSegment(new ApiError('Ocupado', 'audio_busy', {}, 409))).toBeNull();
    expect(changedSegment(new ApiError('x', 'segment_changed', {}, 409))).toBeNull();
    expect(
      changedSegment(new ApiError('x', 'segment_changed', { current_text: 'y' }, 409)),
    ).toEqual({ text: 'y', speaker: null });
    expect(changedSegment(new Error('x'))).toBeNull();
  });
});

/** Un XMLHttpRequest de mentira: guarda lo que se manda y deja responder. */
class FakeXhr {
  static last: FakeXhr | null = null;
  method = '';
  url = '';
  headers: Record<string, string> = {};
  body: unknown = null;
  status = 0;
  responseText = '';
  responseURL = '';
  upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;

  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader(name: string, value: string) {
    this.headers[name] = value;
  }
  getResponseHeader() {
    return 'application/json';
  }
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.onabort?.();
  }
  progress(loaded: number, total: number) {
    this.upload.onprogress?.({ lengthComputable: true, loaded, total } as ProgressEvent);
  }
  respond(status: number, body: unknown) {
    this.status = status;
    this.responseText = JSON.stringify(body);
    this.onload?.();
  }
}

describe('uploadAudio', () => {
  function stubXhr() {
    FakeXhr.last = null;
    vi.stubGlobal('XMLHttpRequest', FakeXhr);
  }
  function current(): FakeXhr {
    if (!FakeXhr.last) throw new Error('No se abrió ninguna subida.');
    return FakeXhr.last;
  }

  it('manda el archivo crudo con su tipo y el nombre en el encabezado, no en la dirección', async () => {
    stubXhr();
    const file = new File(['abc'], 'llamada ñ 1.opus', { type: 'audio/ogg' });
    const progress: number[] = [];
    const done = uploadAudio(file, 3, (value) => progress.push(value));
    const xhr = current();
    xhr.progress(1, 4);
    xhr.progress(4, 4);
    xhr.respond(201, { ...AUDIO, status: 'queued', caseId: 3 });

    await expect(done).resolves.toMatchObject({ id: 7, status: 'queued', caseId: 3 });
    expect(xhr.method).toBe('POST');
    expect(xhr.url).toBe(`${apiUrl('audios')}?caseId=3`);
    expect(xhr.url).not.toContain('llamada');
    expect(xhr.headers).toMatchObject({
      'Content-Type': 'audio/ogg',
      'X-Audio-Name': encodeURIComponent('llamada ñ 1.opus'),
    });
    expect(xhr.body).toBe(file);
    expect(progress).toEqual([0.25, 1]);
  });

  it('sin tipo conocido manda application/octet-stream y sin carpeta no lleva caseId', async () => {
    stubXhr();
    const done = uploadAudio(new File(['abc'], 'nota.amr'), null);
    const xhr = current();
    xhr.respond(201, AUDIO);
    await done;
    expect(xhr.url).toBe(apiUrl('audios'));
    expect(xhr.headers['Content-Type']).toBe('application/octet-stream');
  });

  it('un error del servidor llega con su mensaje', async () => {
    stubXhr();
    const done = uploadAudio(new File(['abc'], 'nota.opus'), null);
    current().respond(422, {
      error: { code: 'audio_too_long', message: 'El audio dura más de 30 minutos.' },
    });
    await expect(done).rejects.toMatchObject({
      code: 'audio_too_long',
      message: 'El audio dura más de 30 minutos.',
      status: 422,
    });
  });

  it('cancelar corta la subida', async () => {
    stubXhr();
    const controller = new AbortController();
    const done = uploadAudio(new File(['abc'], 'nota.opus'), null, undefined, controller.signal);
    controller.abort();
    await expect(done).rejects.toMatchObject({ name: 'AbortError' });
  });
});

describe('unir letras (F7, parte 2)', () => {
  const MOVED = {
    speaker: 'A',
    start: 4,
    end: 6,
    text: 'Ah, ¿y qué pasó?',
    doubts: [],
    edited: true,
    editedBy: 'Ana López',
    editedAt: '2026-12-14T19:05:00Z',
    originalText: 'Ah, ¿y qué pasó?',
    originalSpeaker: 'C',
    changedAt: '2026-12-14T19:05:00Z',
    joined: 0,
  };
  const DETAIL = {
    audio: { ...AUDIO, analysisRequested: true, editedSegments: 1, canEdit: true },
    segments: [MOVED],
    analysis: null,
  };

  it('unir manda POST a …/speakers/merge y trae el audio como quedó', async () => {
    const spy = reply({ lines: 1, positions: [2], detail: DETAIL });
    const result = await mergeSpeakers(7, 'C', 'A');
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/speakers/merge'),
      method: 'POST',
      body: { from: 'C', into: 'A' },
    });
    expect(result.lines).toBe(1);
    expect(result.positions).toEqual([2]);
    expect(result.detail).toMatchObject({ editedSegments: 1, canEdit: true });
    expect(result.detail.audio.analysisRequested).toBe(true);
    expect(result.detail.segments).toEqual([MOVED]);
  });

  it('nombrar manda PUT a …/speakers/{letra}/name y trae los nombres', async () => {
    const spy = reply({ speakerNames: { A: 'Juan Pérez', B: 7 } });
    const names = await nameSpeaker(7, 'A', 'Juan Pérez');
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/speakers/A/name'),
      method: 'PUT',
      body: { name: 'Juan Pérez' },
    });
    // Lo que no es texto se ignora.
    expect(names).toEqual({ A: 'Juan Pérez' });
  });

  it('el detalle trae los nombres; uno de antes, sin ellos', async () => {
    reply({ ...DETAIL, audio: { ...DETAIL.audio, speakerNames: { B: 'El Chuy' } } });
    expect((await getAudio(7)).speakerNames).toEqual({ B: 'El Chuy' });
    reply(DETAIL);
    expect((await getAudio(7)).speakerNames).toEqual({});
  });

  it('separar manda POST a …/speakers/split con la letra', async () => {
    const spy = reply({ lines: 0, positions: [], detail: DETAIL });
    const result = await splitSpeaker(7, 'C');
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/speakers/split'),
      method: 'POST',
      body: { letter: 'C' },
    });
    expect(result.lines).toBe(0);
  });

  it('una respuesta sin el audio o con renglones raros no se acepta', async () => {
    reply({ lines: 1, positions: [2] });
    await expect(mergeSpeakers(7, 'C', 'A')).rejects.toMatchObject({ code: 'bad_format' });
    reply({ lines: 1, positions: ['2'], detail: DETAIL });
    await expect(splitSpeaker(7, 'C')).rejects.toMatchObject({ code: 'bad_format' });
    reply({ lines: -1, positions: [], detail: DETAIL });
    await expect(splitSpeaker(7, 'C')).rejects.toMatchObject({ code: 'bad_format' });
  });

  it('si alguien más movió renglones a la vez, llega el error del servidor', async () => {
    reply(
      { error: { code: 'speakers_changed', message: 'Alguien más cambió los hablantes.' } },
      409,
    );
    await expect(mergeSpeakers(7, 'C', 'A')).rejects.toMatchObject({
      code: 'speakers_changed',
      status: 409,
    });
  });
});

describe('unir un renglón con el siguiente y separarlo (F8)', () => {
  const JOINED = {
    speaker: 'B',
    start: 2,
    end: 6,
    text: 'Te veo en la bodega.',
    doubts: [],
    edited: false,
    changedAt: '2026-12-19T19:05:00Z',
    joined: 1,
  };
  const DETAIL = {
    audio: { ...AUDIO, analysisRequested: true, joinedSegments: 1, canEdit: true },
    segments: [JOINED],
    analysis: null,
  };

  it('unir manda POST a …/segments/{n}/join con lo que había en pantalla', async () => {
    const spy = reply({ position: 1, detail: DETAIL });
    const result = await joinSegment(7, 1, 'Te veo en', 'la bodega.');
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/segments/1/join'),
      method: 'POST',
      body: { baseText: 'Te veo en', nextBaseText: 'la bodega.' },
    });
    expect(result.position).toBe(1);
    expect(result.detail.joinedSegments).toBe(1);
    expect(result.detail.segments[0]).toMatchObject({ text: 'Te veo en la bodega.', joined: 1 });
  });

  it('separar manda POST a …/segments/{n}/unjoin', async () => {
    const spy = reply({ position: 1, detail: { ...DETAIL, segments: [] } });
    const result = await unjoinSegment(7, 1, 'Te veo en la bodega.');
    expect(sent(spy)).toEqual({
      url: apiUrl('audios/7/segments/1/unjoin'),
      method: 'POST',
      body: { baseText: 'Te veo en la bodega.' },
    });
    expect(result.detail.segments).toEqual([]);
  });

  it('una respuesta sin el renglón o sin el audio es de mal formato', async () => {
    reply({ detail: DETAIL });
    await expect(joinSegment(7, 1, 'a', 'b')).rejects.toMatchObject({ code: 'bad_format' });
    reply({ position: 1 });
    await expect(unjoinSegment(7, 1, 'a')).rejects.toMatchObject({ code: 'bad_format' });
  });

  it('el error del servidor llega con su código', async () => {
    reply({ error: { code: 'segments_changed', message: 'Cambió.' } }, 409);
    await expect(joinSegment(7, 1, 'a', 'b')).rejects.toMatchObject({
      code: 'segments_changed',
      status: 409,
    });
  });

  it('un servidor de antes no manda las uniones: quedan en cero', () => {
    expect(parseSegment({ speaker: 'A', start: 0, end: 1, text: 'Sí.' }).joined).toBe(0);
    expect(parseSegment({ ...JOINED, joined: -1 }).joined).toBe(0);
    expect(parseSegment({ ...JOINED, edited: true }).joined).toBe(1);
  });
});
