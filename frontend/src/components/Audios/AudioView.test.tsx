// @vitest-environment jsdom
/**
 * «Volver a transcribir» en el audio abierto (F7, accesibilidad): `Modal`
 * (copia del localizador) no devuelve el foco al cerrarse y el botón que la
 * abrió desaparece en cuanto se pide; el foco no se puede quedar en `<body>`.
 * F7, parte 2: la ventana junta el aviso de los hablantes y el de las
 * correcciones a mano que se perderían; y lo del análisis de un renglón que
 * cambió después de analizarse no se muestra en ningún lado (como en el
 * reporte, ADR-0008 §6), con la misma nota que el reporte, salvo «misma voz»
 * de un hablante, que no es una cita (y se quita si la otra letra ya no
 * habla o es otra persona: la letra libre que se volvió a usar).
 * «Unir letras» (ADR-0008): al unir, el análisis dice «Actualizando el
 * análisis…», como al corregir un renglón.
 * Los hooks de la API se simulan (sin servidor); el audio es inventado.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  type Audio,
  type AudioAnalysis,
  type Finding,
  NOT_EDITED,
  type Segment,
} from '../../services/audios';
import { useDemoStore } from '../../store/demo';
import { AudioView } from './AudioView';

const AUDIO: Audio = {
  id: 5,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  caseId: null,
  name: 'llamada.opus',
  mimeType: 'audio/ogg',
  sizeBytes: 48_000,
  durationSeconds: 37,
  status: 'done',
  cost: 1,
  engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize',
  language: 'es',
  speakers: 2,
  error: '',
  attempts: 1,
  createdAt: '2026-12-14T18:00:00Z',
  finishedAt: '2026-12-14T18:00:10Z',
  purgeAt: '2027-03-14T18:00:00Z',
  playable: true,
  interestLevel: null,
  interestLabel: null,
  topics: [],
  findingCount: 0,
  analysisRequested: false,
  subject: '',
  category: null,
  aiLevel: null,
  redoPending: false,
};

/** El motor de hoy de fábrica (`audios/limits`). */
const OPENAI = {
  engine: 'openai/gpt-transcribe+gpt-4o-transcribe-diarize',
  separatesSpeakers: true,
};

// Lo que devuelve la API simulada; «Volver a transcribir» lo cambia.
const api = vi.hoisted(() => ({
  audio: null as Audio | null,
  limits: { engine: '', separatesSpeakers: null as boolean | null },
  editedSegments: 0,
  segments: [] as Segment[],
  analysis: null as AudioAnalysis | null,
  speakerNames: new Map<string, string>(),
  /** Los audios para los que se pidió «Volver a analizar». */
  analyzed: [] as number[],
  /** Si quien mira es superusuario. */
  superuser: false,
}));

vi.mock('../../hooks/useAudios', () => {
  const idle = () => ({ mutate: vi.fn(), reset: vi.fn(), isPending: false, error: null });
  return {
    useAudio: () => ({
      data: {
        audio: api.audio,
        segments: api.segments,
        analysis: api.analysis,
        editedSegments: api.editedSegments,
        canEdit: true,
        speakerNames: Object.fromEntries(api.speakerNames),
      },
      error: null,
    }),
    useAudioLimits: () => ({ data: api.limits }),
    useRetryAudio: idle,
    useDeleteAudio: idle,
    useAnalyzeAudio: () => ({
      ...idle(),
      mutate: (id: number) => {
        api.analyzed.push(id);
      },
    }),
    useUpdateAudio: idle,
    useEditSegment: idle,
    useRestoreSegment: idle,
    // Como la API: C pasa a A y el análisis queda pedido.
    useMergeSpeakers: () => ({
      mutate: (
        request: { from: string; into: string },
        options: { onSuccess: (result: { lines: number; positions: number[] }) => void },
      ) => {
        const positions = api.segments.flatMap((segment, index) =>
          segment.speaker === request.from ? [index] : [],
        );
        api.segments = api.segments.map((segment) =>
          segment.speaker === request.from
            ? { ...segment, speaker: request.into, edited: true, originalSpeaker: request.from }
            : segment,
        );
        if (api.audio) api.audio = { ...api.audio, analysisRequested: true };
        options.onSuccess({ lines: positions.length, positions });
      },
      reset: vi.fn(),
      isPending: false,
      error: null,
    }),
    useSplitSpeaker: idle,
    useJoinSegment: idle,
    useUnjoinSegment: idle,
    // Como la API: guarda el nombre (vacío lo quita) y responde todos.
    useNameSpeaker: () => ({
      mutate: (
        request: { letter: string; name: string },
        options: { onSuccess: (names: Record<string, string>) => void },
      ) => {
        if (request.name) api.speakerNames.set(request.letter, request.name);
        else api.speakerNames.delete(request.letter);
        options.onSuccess(Object.fromEntries(api.speakerNames));
      },
      reset: vi.fn(),
      isPending: false,
      isError: false,
      error: null,
    }),
    useIsSuperuser: () => api.superuser,
    useRetranscribeAudio: () => ({
      // Como la API: el audio queda pidiendo transcribirse otra vez.
      mutate: (_id: number, options: { onSettled: () => void }) => {
        if (api.audio) api.audio = { ...api.audio, redoPending: true };
        options.onSettled();
      },
      isPending: false,
      error: null,
    }),
  };
});

vi.mock('../../hooks/useCases', () => ({
  useCases: () => ({ data: [] }),
}));

function renderView() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <AudioView id={AUDIO.id} onDeleted={vi.fn()} />
    </QueryClientProvider>,
  );
}

/** Abre «Más acciones» y elige «Volver a transcribir»; devuelve el botón del menú. */
function openDialog() {
  const button = screen.getByRole('button', { name: 'Más acciones' });
  button.focus();
  fireEvent.click(button);
  fireEvent.click(screen.getByRole('menuitem', { name: 'Volver a transcribir' }));
  return button;
}

beforeEach(() => {
  api.audio = AUDIO;
  api.limits = OPENAI;
  api.editedSegments = 0;
  api.segments = [];
  api.analysis = null;
  api.speakerNames = new Map();
  api.analyzed = [];
  api.superuser = false;
});

afterEach(() => {
  cleanup();
});

describe('AudioView: volver a transcribir', () => {
  it('al pedirlo, el foco va al aviso de que se está transcribiendo', () => {
    renderView();
    openDialog();
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Volver a transcribir' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    // El audio se está transcribiendo: el foco va al aviso.
    const banner = screen.getByText(/^Volviendo a transcribir. Mientras/).closest('p');
    expect(banner).not.toBeNull();
    expect(document.activeElement).toBe(banner);
  });

  it('al cancelar, el foco regresa al botón que la abrió', () => {
    renderView();
    const button = openDialog();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  it('sin hablantes hoy y con renglones corregidos, la ventana trae los dos avisos', () => {
    api.limits = { engine: 'whisper/large-v3-turbo', separatesSpeakers: false };
    api.editedSegments = 3;
    renderView();
    openDialog();
    const dialog = screen.getByRole('dialog', { name: '¿Volver a transcribir?' });
    expect(
      within(dialog).getByText(
        'Se transcribe otra vez, sin separar hablantes, y se vuelve a analizar.',
      ),
    ).toBeTruthy();
    expect(within(dialog).getByRole('note').textContent).toBe(
      'Se perderán las 3 correcciones a mano de este audio.',
    );
  });
});

describe('AudioView: un renglón corregido después del análisis', () => {
  const ANALYZED_AT = '2026-12-14T18:01:00Z';
  /** El hallazgo «pollo» en las letras 12 a 17 de «Ya llegó el pollo, jefe». */
  const POLLO: Finding = {
    segment: 1,
    start: 12,
    end: 17,
    seconds: 3,
    term: 'pollo',
    meaning: 'Cocaína',
    topicId: 1,
    topicName: 'Narcotráfico',
    color: 'violet',
  };
  const MERCA: Finding = { ...POLLO, segment: 0, start: 4, end: 9, seconds: 0, term: 'merca' };

  beforeEach(() => {
    api.segments = [
      { speaker: 'A', start: 0, end: 2, text: 'Hay merca.', doubts: [], ...NOT_EDITED },
      {
        speaker: 'B',
        start: 3,
        end: 6,
        // Corregido (el rehecho del análisis falló): sus posiciones ya no cuadran.
        text: 'Ya llegó, jefe',
        doubts: [],
        edited: true,
        editedBy: 'Ana López',
        editedAt: '2026-12-14T18:05:00Z',
        originalText: 'Ya llegó el pollo, jefe',
        originalSpeaker: 'B',
        changedAt: '2026-12-14T18:05:00Z',
        joined: 0,
      },
    ];
    api.analysis = {
      level: 70,
      label: 'high',
      summary: 'Hablan de una entrega.',
      summaryEngine: 'openai/gpt-6-luna',
      topics: [
        { topicId: 1, name: 'Narcotráfico', color: 'violet', hits: 2, distinct: 2, score: 70 },
      ],
      findings: [MERCA, POLLO],
      analyzedAt: ANALYZED_AT,
      insight: {
        subject: { title: 'Entrega', description: 'Avisan que llegó algo.' },
        category: 'drug_trafficking',
        aiLevel: 'high',
        aiLevelReason: 'Hablan en clave.',
        speakers: [],
        topics: [
          {
            category: 'drug_trafficking',
            term: 'el pollo',
            meaning: 'Cocaína',
            confidence: 'high',
            evidence: { segment: 1, seconds: 3, quote: 'Ya llegó el pollo' },
          },
        ],
        codeSuggestions: [
          {
            category: 'drug_trafficking',
            term: 'el pollo',
            meaning: 'Cocaína',
            confidence: 'medium',
            evidence: { segment: 1, seconds: 3, quote: 'llegó el pollo, jefe' },
          },
        ],
        places: [{ text: 'la bodega', segment: 1, seconds: 3 }],
        times: [],
        discarded: 0,
      },
    };
  });

  it('la lista de hallazgos no muestra lo de ese renglón ni corta su texto nuevo', () => {
    renderView();
    expect(screen.getByText('1 tema · 1 hallazgo')).toBeTruthy();
    const list = screen.getByRole('list', { name: 'Hallazgos (toca uno para ir a ese momento)' });
    const items = within(list).getAllByRole('listitem');
    expect(items).toHaveLength(1);
    expect(items[0]?.textContent).toContain('merca');
    // «Ya llegó, jefe» cortado en 12-17 daría «fe»: no se muestra como dicho.
    expect(within(list).queryByText('fe')).toBeNull();
  });

  it('ni las citas del análisis, ni sus posibles claves, ni sus lugares', () => {
    renderView();
    expect(screen.queryByText('Ya llegó el pollo')).toBeNull();
    expect(screen.queryByText('llegó el pollo, jefe')).toBeNull();
    expect(screen.queryByRole('button', { name: /la bodega/ })).toBeNull();
    // El tema sigue (es de toda la llamada): ahora es el título del audio (F8).
    expect(screen.getByRole('heading', { level: 3, name: 'Entrega' })).toBeTruthy();
  });

  it('el hablante de ese renglón pierde su cita pero no su «misma voz»', () => {
    const insight = api.analysis?.insight;
    if (api.analysis && insight) {
      const echo = {
        label: 'B',
        role: 'unknown' as const,
        description: '',
        alias: null,
        aliasConfidence: 'high' as const,
        evidence: { segment: 1, seconds: 3, quote: 'Ya llegó el pollo, jefe' },
        sameAs: 'A',
      };
      api.analysis = { ...api.analysis, insight: { ...insight, speakers: [echo] } };
    }
    renderView();
    // En los participantes, con el renglón corregido.
    expect(screen.getAllByText('posiblemente la misma voz que A')).toHaveLength(1);
    expect(screen.getAllByText('Corregido a mano').length).toBeGreaterThan(0);
  });

  it('no dice «misma voz que A» si el único renglón de A pasó a otra letra', () => {
    const insight = api.analysis?.insight;
    if (api.analysis && insight) {
      const profile = {
        role: 'unknown' as const,
        description: '',
        alias: null,
        aliasConfidence: 'high' as const,
        evidence: null,
      };
      api.analysis = {
        ...api.analysis,
        insight: {
          ...insight,
          speakers: [
            { ...profile, label: 'A', role: 'caller' as const, sameAs: null },
            { ...profile, label: 'B', sameAs: 'A' },
          ],
        },
      };
    }
    // «Hay merca.» era de B: A ya no habla hasta que el análisis se rehaga.
    api.segments = api.segments.map((segment) => ({
      ...segment,
      speaker: 'B',
      changedAt: '2026-12-14T18:05:00Z',
      joined: 0,
    }));
    renderView();
    expect(screen.queryByText('posiblemente la misma voz que A')).toBeNull();
    // Ni el papel de A en la banda del tema.
    expect(screen.queryByText('A · Quien llama')).toBeNull();
  });

  it('la letra libre que se volvió a usar no hereda el papel, el apodo ni la «misma voz»', () => {
    const insight = api.analysis?.insight;
    if (api.analysis && insight) {
      const profile = {
        role: 'unknown' as const,
        description: '',
        alias: null,
        aliasConfidence: 'high' as const,
        evidence: null,
        sameAs: null,
      };
      api.analysis = {
        ...api.analysis,
        insight: {
          ...insight,
          speakers: [
            { ...profile, label: 'A', role: 'caller' as const, sameAs: 'C' },
            { ...profile, label: 'B', role: 'callee' as const },
            { ...profile, label: 'C', role: 'participant' as const, alias: 'Chuy', sameAs: 'B' },
          ],
        },
      };
    }
    // Pasaron a B el único renglón de C y, sin esperar el análisis, le
    // dieron a un renglón de A «Otra persona», que otra vez es C.
    const corrected = {
      doubts: [],
      edited: true,
      editedBy: 'Ana López',
      editedAt: '2026-12-14T18:06:00Z',
      changedAt: '2026-12-14T18:06:00Z',
      joined: 0,
    };
    api.segments = [
      ...api.segments,
      {
        ...corrected,
        speaker: 'B',
        start: 7,
        end: 8,
        text: 'Sí.',
        originalText: 'Sí.',
        originalSpeaker: 'C',
      },
      {
        ...corrected,
        speaker: 'C',
        start: 9,
        end: 11,
        text: 'Pásale el teléfono.',
        originalText: 'Pásale el teléfono.',
        originalSpeaker: 'A',
      },
    ];
    renderView();
    // C sale sin papel en la leyenda; A y B conservan el suyo.
    expect(screen.getAllByText('Hablante C').length).toBeGreaterThan(0);
    expect(screen.getAllByText('B · Quien contesta').length).toBeGreaterThan(0);
    expect(screen.queryByText('C · Participa')).toBeNull();
    expect(screen.queryByText('«Chuy»')).toBeNull();
    expect(screen.queryByText('posiblemente la misma voz que B')).toBeNull();
    expect(screen.queryByText('posiblemente la misma voz que C')).toBeNull();
  });

  it('dice por qué, con la nota del reporte', () => {
    renderView();
    expect(
      screen.getByText(
        '1 renglón cambió después del último análisis; sus hallazgos y sus citas no se marcan hasta que el análisis se rehaga.',
      ),
    ).toBeTruthy();
  });

  it('con el análisis hecho después de corregir, todo se muestra y no hay nota', () => {
    if (api.analysis) api.analysis = { ...api.analysis, analyzedAt: '2026-12-14T18:10:00Z' };
    renderView();
    const list = screen.getByRole('list', { name: 'Hallazgos (toca uno para ir a ese momento)' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByText('Ya llegó el pollo')).toBeTruthy();
    expect(screen.queryByText(/cambió después del último análisis/)).toBeNull();
  });
});

describe('unir letras', () => {
  it('al unir, el análisis dice «Actualizando el análisis…»', () => {
    api.segments = [
      { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
      { speaker: 'B', start: 2, end: 4, text: 'Sí.', doubts: [], ...NOT_EDITED },
      { speaker: 'C', start: 4, end: 6, text: 'Va.', doubts: [], ...NOT_EDITED },
    ];
    renderView();
    fireEvent.click(screen.getByRole('button', { name: 'Unir con…: letra C' }));
    fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Unir letras' })).getByRole('button', {
        name: 'Unir',
      }),
    );
    expect(screen.getByText('Actualizando el análisis…')).toBeTruthy();
    expect(screen.getByText('Letras unidas a mano: C → A')).toBeTruthy();
  });
});

describe('el nombre de los participantes', () => {
  beforeEach(() => {
    api.segments = [
      { speaker: 'A', start: 0, end: 2, text: 'Bueno.', doubts: [], ...NOT_EDITED },
      { speaker: 'B', start: 2, end: 4, text: 'Sí.', doubts: [], ...NOT_EDITED },
    ];
  });

  it('con el lápiz se le pone nombre y el lector de pantalla lo oye', () => {
    renderView();
    const pencil = screen.getByRole('button', { name: 'Editar el nombre de A' });
    fireEvent.click(pencil);
    const field = screen.getByRole('textbox', { name: 'Nombre de A' });
    fireEvent.change(field, { target: { value: '  Juan Pérez ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));

    expect(Object.fromEntries(api.speakerNames)).toEqual({ A: 'Juan Pérez' });
    expect(screen.getByText('A ahora se llama Juan Pérez.')).toBeTruthy();
    expect(document.activeElement).toBe(
      screen.getByRole('button', { name: 'Editar el nombre de A' }),
    );
  });

  it('Esc cancela sin guardar y vacío le quita el nombre', () => {
    api.speakerNames = new Map([['B', 'El Chuy']]);
    renderView();
    // La leyenda dice el nombre (la letra se queda) y el renglón de B también.
    expect(screen.getAllByText('B · El Chuy').length).toBeGreaterThan(0);
    const speakers = Array.from(document.querySelectorAll('.tr-speaker'), (e) => e.textContent);
    expect(speakers.some((text) => text.includes('B · El Chuy'))).toBe(true);

    fireEvent.click(screen.getByRole('button', { name: 'Editar el nombre de B' }));
    const field = screen.getByRole('textbox', { name: 'Nombre de B' });
    expect((field as HTMLInputElement).value).toBe('El Chuy');
    fireEvent.keyDown(field, { key: 'Escape' });
    expect(screen.queryByRole('textbox', { name: 'Nombre de B' })).toBeNull();
    expect(Object.fromEntries(api.speakerNames)).toEqual({ B: 'El Chuy' });

    fireEvent.click(screen.getByRole('button', { name: 'Editar el nombre de B' }));
    const again = screen.getByRole('textbox', { name: 'Nombre de B' });
    fireEvent.change(again, { target: { value: '   ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    expect(api.speakerNames.size).toBe(0);
    expect(screen.getByText('B ya no tiene nombre.')).toBeTruthy();
  });
});

describe('la mesa de escucha (F8, rediseño)', () => {
  const INSIGHT: NonNullable<AudioAnalysis['insight']> = {
    subject: { title: 'Entrega en una bodega', description: 'Coordinan una entrega.' },
    category: 'drug_trafficking',
    aiLevel: 'high',
    aiLevelReason: 'Hablan en clave.',
    speakers: [],
    topics: [],
    codeSuggestions: [],
    places: [],
    times: [],
    discarded: 0,
  };
  const ANALYSIS: AudioAnalysis = {
    level: 70,
    label: 'high',
    summary: 'Hablan de una entrega.',
    summaryEngine: 'extractive',
    topics: [
      { topicId: 1, name: 'Narcotráfico', color: 'violet', hits: 1, distinct: 1, score: 70 },
    ],
    findings: [
      {
        segment: 0,
        start: 4,
        end: 9,
        seconds: 0,
        term: 'merca',
        meaning: 'Droga',
        topicId: 1,
        topicName: 'Narcotráfico',
        color: 'violet',
      },
    ],
    analyzedAt: '2026-12-14T18:01:00Z',
    insight: null,
  };

  beforeEach(() => {
    api.segments = [
      { speaker: 'A', start: 0, end: 2, text: 'Hay merca.', doubts: [], ...NOT_EDITED },
      { speaker: 'B', start: 3, end: 6, text: 'Ya voy.', doubts: [], ...NOT_EDITED },
    ];
    api.analysis = ANALYSIS;
  });

  it('el título es el asunto y el archivo pasa a los datos; sin asunto, el archivo', () => {
    api.analysis = { ...ANALYSIS, insight: INSIGHT };
    renderView();
    expect(screen.getByRole('heading', { level: 3, name: 'Entrega en una bodega' })).toBeTruthy();
    expect(screen.getByText('llamada.opus', { selector: '.tr-cab-archivo' })).toBeTruthy();
    // El asunto no se repite en la ficha: ahí va solo de qué trata.
    expect(screen.getAllByText('Entrega en una bodega')).toHaveLength(1);
    expect(screen.getByText('Coordinan una entrega.')).toBeTruthy();
    cleanup();

    api.analysis = ANALYSIS;
    renderView();
    expect(screen.getByRole('heading', { level: 3, name: 'llamada.opus' })).toBeTruthy();
    expect(document.querySelector('.tr-cab-archivo')).toBeNull();
  });

  it('a la vista queda «Generar reporte»; «Volver a analizar» va en «Más acciones»', () => {
    renderView();
    expect(screen.getByRole('button', { name: /Generar reporte/ })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Volver a analizar/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Más acciones' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Volver a analizar' }));
    expect(api.analyzed).toEqual([AUDIO.id]);
  });

  it('«Repetir el proceso» (la demostración) solo le sale al superusuario', () => {
    renderView();
    fireEvent.click(screen.getByRole('button', { name: 'Más acciones' }));
    expect(screen.queryByRole('menuitem', { name: 'Repetir el proceso' })).toBeNull();
  });

  it('«Repetir el proceso» arranca la demostración en «Transcribir», sin pedir nada', () => {
    api.superuser = true;
    renderView();
    fireEvent.click(screen.getByRole('button', { name: 'Más acciones' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Repetir el proceso' }));
    expect(useDemoStore.getState().audio?.id).toBe(AUDIO.id);
    expect(window.location.hash).toBe('#/transcribir');
    // No se volvió a analizar ni a transcribir nada.
    expect(api.analyzed).toEqual([]);
    useDemoStore.getState().stop();
    window.location.hash = '';
  });

  it('mientras se analiza, «Volver a analizar» está apagado y no vuelve a pedirlo', () => {
    api.audio = { ...AUDIO, analysisRequested: true };
    renderView();
    fireEvent.click(screen.getByRole('button', { name: 'Más acciones' }));
    const item = screen.getByRole('menuitem', { name: 'Analizando…' });
    expect(item.getAttribute('aria-disabled')).toBe('true');
    fireEvent.click(item);
    expect(api.analyzed).toEqual([]);
  });

  it('la ficha va de corrido, sin pestañas, en el orden en que se pregunta', () => {
    api.analysis = { ...ANALYSIS, insight: INSIGHT };
    renderView();
    expect(screen.queryByRole('tab')).toBeNull();
    const sheet = screen.getByRole('complementary', { name: 'Notas del audio' });
    const kickers = Array.from(
      sheet.querySelectorAll('.tr-notas-panel > * > .hud-kicker, .tr-tema-main > .hud-kicker'),
      (kicker) => kicker.textContent.trim(),
    );
    expect(kickers.slice(0, 3)).toEqual(['Valoración', 'Tema de la conversación', 'Participantes']);
    expect(kickers.indexOf('Hallazgos')).toBeGreaterThan(kickers.indexOf('Participantes'));
    // Los datos del archivo, en la misma ficha que la valoración y a la vista
    // (Benji, 21/12/2026).
    const data = sheet.querySelector('.tr-veredicto > .tr-ficha-datos');
    expect(data?.tagName).toBe('DETAILS');
    expect((data as HTMLDetailsElement).open).toBe(true);
    expect(within(data as HTMLElement).getByText('Benjamin')).toBeTruthy();
  });

  it('quién habla va arriba de lo que dice, en el mismo renglón que sus etiquetas', () => {
    api.segments = [
      { speaker: 'A', start: 0, end: 2, text: 'Hay merca.', doubts: [], ...NOT_EDITED, joined: 1 },
    ];
    renderView();
    const row = document.querySelector('.tr-seg');
    const head = row?.querySelector('.tr-seg-cabeza');
    expect(head?.querySelector('.tr-speaker')?.textContent).toContain('Hablante A');
    expect(head?.textContent).toContain('Unido a mano');
    // La cabeza va antes que el texto.
    const said = row?.querySelector('p');
    expect(said?.textContent).toBe('Hay merca.');
    expect(head?.compareDocumentPosition(said as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });
});
