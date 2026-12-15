/**
 * Las reglas de la corrección a mano en la pantalla (F7, parte 2): las
 * mismas del servidor para el texto y los hablantes, por qué el lápiz se
 * apaga, lo que dice la etiqueta, qué hallazgos se apagan mientras el
 * análisis se rehace y qué se quita del análisis por eso (lo mismo que
 * quita el reporte). «Unir letras»: qué letras hablan hoy, cuáles quedaron
 * unidas a mano y con cuál conviene unir directo (como el servidor).
 */
import { describe, expect, it } from 'vitest';

import {
  type AiTopic,
  type Audio,
  type AudioAnalysis,
  type Finding,
  NOT_EDITED,
  type Segment,
  type SpeakerProfile,
} from '../services/audios';
import {
  allowedSpeakers,
  cleanSegmentText,
  editedTooltip,
  linesOf,
  lockReason,
  machineSpeaker,
  machineSpeakers,
  MAX_SEGMENT_CHARS,
  maxSegmentChars,
  mergedSpeakers,
  presentSpeakers,
  sameVoiceTarget,
  SEGMENT_GROWTH_CHARS,
  speakerLabel,
  staleSegments,
  withoutStaleLines,
} from './corrections';

function segment(speaker: string, more: Partial<Segment> = {}): Segment {
  return { speaker, start: 0, end: 1, text: '…', doubts: [], ...NOT_EDITED, ...more };
}

const AUDIO = { status: 'done', redoPending: false } as Audio;

describe('hablantes', () => {
  it('las letras van como en el servidor: de la A a la Z y luego A2', () => {
    expect(speakerLabel(0)).toBe('A');
    expect(speakerLabel(25)).toBe('Z');
    expect(speakerLabel(26)).toBe('A2');
    expect(speakerLabel(27)).toBe('B2');
  });

  it('los del audio en orden de aparición y la primera letra libre', () => {
    expect(allowedSpeakers([segment('B'), segment('A'), segment('B')])).toEqual(['B', 'A', 'C']);
    expect(allowedSpeakers([segment('A'), segment('C')])).toEqual(['A', 'C', 'B']);
    expect(allowedSpeakers([])).toEqual(['A']);
  });
});

describe('el texto', () => {
  it('quita los espacios de los extremos y vuelve espacio los saltos de línea', () => {
    expect(cleanSegmentText('  Ya\r\nllegó\tel\npollo  ')).toEqual({
      ok: true,
      text: 'Ya llegó el pollo',
    });
    expect(cleanSegmentText('uno dos')).toEqual({ ok: true, text: 'uno dos' });
  });

  it('no puede quedar vacío', () => {
    expect(cleanSegmentText(' \n ')).toEqual({
      ok: false,
      error: 'El renglón no puede quedar vacío.',
    });
  });

  it('hasta 2,000 letras, contadas como las cuenta el servidor', () => {
    expect(cleanSegmentText('a'.repeat(MAX_SEGMENT_CHARS)).ok).toBe(true);
    expect(cleanSegmentText('a'.repeat(MAX_SEGMENT_CHARS + 1))).toEqual({
      ok: false,
      error: 'El renglón puede tener hasta 2,000 letras.',
    });
    // Un emoji es una letra para Python, aunque en UTF-16 sean dos.
    expect(cleanSegmentText('😀'.repeat(MAX_SEGMENT_CHARS)).ok).toBe(true);
  });

  it('un renglón largo de la máquina se corrige con su largo y un margen', () => {
    const machine = 'palabra '.repeat(1000).trim();
    const limit = maxSegmentChars({ text: machine, originalText: null });
    expect(limit).toBe(machine.length + SEGMENT_GROWTH_CHARS);
    expect(cleanSegmentText(machine.replace('palabra', 'palabras'), limit).ok).toBe(true);
    expect(cleanSegmentText('x'.repeat(limit + 1), limit)).toEqual({
      ok: false,
      error: `El renglón puede tener hasta ${limit.toLocaleString('es-MX')} letras.`,
    });
    // Se mide contra el original de la máquina, no contra lo corregido.
    expect(maxSegmentChars({ text: 'corto', originalText: machine })).toBe(limit);
    expect(maxSegmentChars({ text: 'Ya.', originalText: null })).toBe(MAX_SEGMENT_CHARS);
  });

  it('sin otros caracteres de control', () => {
    expect(cleanSegmentText('hola\u0000')).toMatchObject({ ok: false });
    expect(cleanSegmentText('hola\u007f mundo')).toMatchObject({ ok: false });
    expect(cleanSegmentText('hola\u0090 mundo')).toMatchObject({ ok: false });
    expect(cleanSegmentText('¿Qué onda, Chuy?')).toMatchObject({ ok: true });
  });

  it('sin caracteres invisibles: formato, bidi, surrogados sueltos, uso privado', () => {
    for (const raw of [
      'Ya\u202ellegó',
      'Ya\u2066llegó\u2069',
      'Ya\u200bllegó',
      'Ya\u200fllegó',
      'Ya\u2060llegó',
      'Ya\ufeff llegó',
      'Ya\ud800llegó',
      'Ya\ue000',
      'Ya\u{e0080}',
    ]) {
      expect(cleanSegmentText(raw)).toEqual({
        ok: false,
        error: 'El renglón trae caracteres que no se pueden guardar; vuelve a escribirlo.',
      });
    }
    // Un emoji o una letra con acento sí.
    expect(cleanSegmentText('Ya llegó \u{1f600}')).toMatchObject({ ok: true });
  });
});

describe('por qué el lápiz está apagado', () => {
  it('nada si el audio está listo y se puede', () => {
    expect(lockReason(AUDIO, true)).toBeNull();
  });

  it('mientras se vuelve a transcribir, o si el audio no está listo', () => {
    expect(lockReason({ ...AUDIO, redoPending: true }, false)).toBe(
      'Se está volviendo a transcribir: se corrige cuando termine.',
    );
    expect(lockReason({ ...AUDIO, status: 'analyzing' }, true)).toBe(
      'Se corrige cuando el audio esté listo.',
    );
    expect(lockReason(AUDIO, false)).toBe('Se corrige cuando el audio esté listo.');
  });
});

describe('la etiqueta «Corregido a mano»', () => {
  it('dice quién y cuándo, en hora de la Ciudad de México', () => {
    expect(
      editedTooltip(segment('A', { editedBy: 'Ana López', editedAt: '2026-12-14T19:05:00Z' })),
    ).toBe('Por Ana López el 14/12/2026 13:05');
  });

  it('sin nombre ni fecha, lo que haya', () => {
    expect(editedTooltip(segment('A'))).toBe('Por alguien del equipo');
  });
});

describe('hallazgos viejos de renglones que cambiaron', () => {
  const ANALYZED = '2026-12-14T19:00:00Z';
  const segments = [
    segment('A'),
    segment('B', { edited: true, changedAt: '2026-12-14T19:05:00Z' }),
    segment('A', { edited: true, changedAt: '2026-12-14T18:00:00Z' }),
    // Otra persona lo restauró después del análisis: ya no está corregido.
    segment('B', { changedAt: '2026-12-14T19:10:00Z' }),
  ];

  it('mientras se rehace: los tocados aquí y los que cambiaron después del análisis', () => {
    expect([...staleSegments(segments, ANALYZED, new Set([0]), true)].sort()).toEqual([0, 1, 3]);
  });

  it('si el análisis rehecho falló, los que cambiaron después siguen sin resaltarse', () => {
    expect([...staleSegments(segments, ANALYZED, new Set([0]), false)].sort()).toEqual([1, 3]);
  });

  it('un análisis hecho después de los cambios cuadra con todos', () => {
    expect(staleSegments(segments, '2026-12-14T19:30:00Z', new Set(), false).size).toBe(0);
  });

  it('sin análisis, todos los que cambiaron', () => {
    expect([...staleSegments(segments, null, new Set([2]), true)].sort()).toEqual([1, 2, 3]);
  });
});

describe('el análisis sin los renglones que cambiaron', () => {
  function finding(segment: number, term: string): Finding {
    return {
      segment,
      start: 0,
      end: term.length,
      seconds: segment * 5,
      term,
      meaning: '',
      topicId: 1,
      topicName: 'Narcotráfico',
      color: 'violet',
    };
  }
  function aiTopic(segment: number, term: string): AiTopic {
    return {
      category: 'drug_trafficking',
      term,
      meaning: '',
      confidence: 'high',
      evidence: { segment, seconds: segment * 5, quote: term },
    };
  }
  const ANALYSIS: AudioAnalysis = {
    level: 80,
    label: 'high',
    summary: 'Hablan de una entrega.',
    summaryEngine: 'openai/gpt-6-luna',
    topics: [
      { topicId: 1, name: 'Narcotráfico', color: 'violet', hits: 2, distinct: 2, score: 80 },
    ],
    findings: [finding(0, 'la merca'), finding(1, 'el pollo')],
    analyzedAt: '2026-12-14T19:00:00Z',
    insight: {
      subject: { title: 'Entrega', description: '' },
      category: 'drug_trafficking',
      aiLevel: 'high',
      aiLevelReason: '',
      speakers: [
        {
          label: 'A',
          role: 'caller',
          description: '',
          alias: null,
          aliasConfidence: 'high',
          evidence: { segment: 1, seconds: 5, quote: 'jefe' },
          sameAs: null,
        },
        {
          label: 'B',
          role: 'callee',
          description: '',
          alias: null,
          aliasConfidence: 'high',
          evidence: { segment: 0, seconds: 0, quote: 'mande' },
          sameAs: 'A',
        },
      ],
      topics: [aiTopic(0, 'la merca'), aiTopic(1, 'el pollo')],
      codeSuggestions: [aiTopic(1, 'las muchachas'), aiTopic(2, 'el paquete')],
      places: [
        { text: 'la central', segment: 1, seconds: 5 },
        { text: 'el puente', segment: 2, seconds: 10 },
      ],
      times: [{ text: 'el jueves', segment: 1, seconds: 5 }],
      discarded: 0,
    },
  };

  /** Los que hablan hoy en la transcripción (los dos de la IA). */
  const SPEAKING = [segment('A'), segment('B')];

  it('sin renglones viejos, el mismo análisis', () => {
    expect(withoutStaleLines(ANALYSIS, new Set(), SPEAKING)).toBe(ANALYSIS);
    expect(withoutStaleLines(null, new Set([1]), SPEAKING)).toBeNull();
  });

  it('quita los hallazgos y lo de la IA de esos renglones, como el reporte', () => {
    const shown = withoutStaleLines(ANALYSIS, new Set([1]), SPEAKING);
    expect(shown?.findings.map((item) => item.term)).toEqual(['la merca']);
    const insight = shown?.insight;
    expect(insight?.topics.map((item) => item.term)).toEqual(['la merca']);
    expect(insight?.codeSuggestions.map((item) => item.term)).toEqual(['el paquete']);
    expect(insight?.places.map((item) => item.text)).toEqual(['el puente']);
    expect(insight?.times).toEqual([]);
    // El hablante se queda, sin la cita de ese renglón.
    expect(insight?.speakers.map((item) => item.evidence?.quote ?? null)).toEqual([null, 'mande']);
  });

  it('«misma voz» no es una cita: se queda aunque el renglón de su cita cambie', () => {
    const shown = withoutStaleLines(ANALYSIS, new Set([0]), SPEAKING);
    expect(
      shown?.insight?.speakers.map((item) => [item.evidence?.quote ?? null, item.sameAs]),
    ).toEqual([
      ['jefe', null],
      [null, 'A'],
    ]);
  });

  it('sin la «misma voz» hacia una letra que ya no habla, ni el papel de esa letra', () => {
    // Pasaron a B el único renglón de A: lo de la IA es de antes de eso.
    const moved = [segment('B'), segment('B', { originalSpeaker: 'A' })];
    const shown = withoutStaleLines(ANALYSIS, new Set([1]), moved);
    expect(shown?.insight?.speakers.map((item) => [item.label, item.sameAs])).toEqual([
      ['B', null],
    ]);
  });

  describe('la letra que quedó libre y se volvió a usar', () => {
    function profile(label: string, more: Partial<SpeakerProfile> = {}): SpeakerProfile {
      return {
        label,
        role: 'unknown',
        description: '',
        alias: null,
        aliasConfidence: 'high',
        evidence: null,
        sameAs: null,
        ...more,
      };
    }
    // La IA dijo que A es la misma voz que C, y que C «Participa», le dicen
    // «Chuy» y es la misma voz que B. C solo dijo el renglón 2.
    const insight = ANALYSIS.insight && {
      ...ANALYSIS.insight,
      speakers: [
        profile('A', { role: 'caller', sameAs: 'C' }),
        profile('B', { role: 'callee' }),
        profile('C', {
          role: 'participant',
          alias: 'Chuy',
          evidence: { segment: 2, seconds: 10, quote: 'Sí.' },
          sameAs: 'B',
        }),
      ],
    };
    const WITH_GUEST: AudioAnalysis = { ...ANALYSIS, insight };

    function speakers(shown: AudioAnalysis | null) {
      return shown?.insight?.speakers.map((item) => [
        item.label,
        item.role,
        item.alias,
        item.sameAs,
      ]);
    }

    it('es otra persona: sin el papel, el apodo ni la «misma voz» de la de antes', () => {
      // Pasaron a B el único renglón de C y, sin esperar el análisis, le
      // dieron a un renglón de A «Otra persona», que otra vez es C.
      const today = [
        segment('A'),
        segment('B'),
        segment('B', { originalSpeaker: 'C' }),
        segment('C', { originalSpeaker: 'A' }),
      ];
      expect(speakers(withoutStaleLines(WITH_GUEST, new Set([2, 3]), today))).toEqual([
        ['A', 'caller', null, null],
        ['B', 'callee', null, null],
      ]);
    });

    it('corregir solo el texto de su renglón no la vuelve otra persona', () => {
      const today = [segment('A'), segment('B'), segment('C', { originalSpeaker: 'C' })];
      expect(speakers(withoutStaleLines(WITH_GUEST, new Set([2]), today))).toEqual([
        ['A', 'caller', null, 'C'],
        ['B', 'callee', null, null],
        ['C', 'participant', 'Chuy', 'B'],
      ]);
    });

    it('con un renglón que no cambió, sigue siendo la misma persona', () => {
      // Un renglón de A pasó a C, pero C conserva el suyo de antes.
      const today = [segment('C', { originalSpeaker: 'A' }), segment('B'), segment('C')];
      expect(speakers(withoutStaleLines(WITH_GUEST, new Set([0]), today))).toEqual([
        ['B', 'callee', null, null],
        ['C', 'participant', 'Chuy', 'B'],
      ]);
    });
  });

  it('el nivel, los temas del diccionario y el resumen son del audio entero: se quedan', () => {
    const shown = withoutStaleLines(ANALYSIS, new Set([0, 1]), SPEAKING);
    expect(shown?.level).toBe(80);
    expect(shown?.topics).toEqual(ANALYSIS.topics);
    expect(shown?.summary).toBe('Hablan de una entrega.');
    expect(shown?.insight?.subject.title).toBe('Entrega');
  });

  it('sin análisis de la IA, solo los hallazgos', () => {
    const shown = withoutStaleLines({ ...ANALYSIS, insight: null }, new Set([0]), SPEAKING);
    expect(shown?.findings.map((item) => item.term)).toEqual(['el pollo']);
    expect(shown?.insight).toBeNull();
  });
});

describe('unir letras', () => {
  /** Lo que dejó la máquina: A, B, C, D, C. */
  const MACHINE = [segment('A'), segment('B'), segment('C'), segment('D'), segment('C')];
  /** C unida con A: sus renglones guardan la letra de la máquina. */
  const JOINED = MACHINE.map((row) =>
    row.speaker === 'C' ? { ...row, speaker: 'A', edited: true, originalSpeaker: 'C' } : row,
  );

  it('la letra de la máquina es la original si se corrigió', () => {
    expect(machineSpeaker(segment('B'))).toBe('B');
    expect(machineSpeaker(segment('A', { edited: true, originalSpeaker: 'C' }))).toBe('C');
  });

  it('las letras de la máquina no incluyen la que agregó el lápiz', () => {
    const added = [...JOINED, segment('E', { edited: true, originalSpeaker: 'B' })];
    expect([...machineSpeakers(added)]).toEqual(['A', 'B', 'C', 'D']);
  });

  it('las letras que hablan hoy van en orden de aparición, con cuántos renglones', () => {
    expect(presentSpeakers(MACHINE)).toEqual(['A', 'B', 'C', 'D']);
    expect(presentSpeakers(JOINED)).toEqual(['A', 'B', 'D']);
    expect(linesOf(MACHINE, 'C')).toBe(2);
    expect(linesOf(JOINED, 'C')).toBe(0);
  });

  it('una letra que ya no habla quedó unida con a la que pasaron sus renglones', () => {
    expect(mergedSpeakers(MACHINE)).toEqual([]);
    expect(mergedSpeakers(JOINED)).toEqual([{ letter: 'C', into: ['A'], lines: 2 }]);
    // Repartida: un renglón después se movió con el lápiz a B.
    const spread = JOINED.map((row, index) => (index === 4 ? { ...row, speaker: 'B' } : row));
    expect(mergedSpeakers(spread)).toEqual([{ letter: 'C', into: ['A', 'B'], lines: 2 }]);
    // Si a la letra todavía le queda un renglón, no se dice unida.
    const partial = MACHINE.map((row, index) =>
      index === 4 ? { ...row, speaker: 'A', edited: true, originalSpeaker: 'C' } : row,
    );
    expect(mergedSpeakers(partial)).toEqual([]);
  });

  it('el botón directo sale si la «misma voz» todavía habla', () => {
    const present = ['A', 'B', 'C'];
    expect(sameVoiceTarget('C', 'A', present)).toBe('A');
    expect(sameVoiceTarget('C', null, present)).toBeNull();
    expect(sameVoiceTarget('C', 'C', present)).toBeNull();
    expect(sameVoiceTarget('C', 'D', present)).toBeNull();
  });
});
