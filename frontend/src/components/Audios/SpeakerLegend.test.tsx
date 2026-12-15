// @vitest-environment jsdom
/**
 * La leyenda de los hablantes (F7): cuánto habla cada uno y su papel, el
 * apodo dudoso con su aviso y la leyenda del subrayado solo si hay dudas.
 */
import { cleanup, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { NOT_EDITED, type Segment, type SpeakerProfile } from '../../services/audios';
import { SpeakerLegend } from './SpeakerLegend';

const SEGMENTS: Segment[] = [
  { speaker: 'A', start: 0, end: 6, text: 'Bueno, ¿qué pasó?', doubts: [], ...NOT_EDITED },
  { speaker: 'B', start: 6, end: 8, text: 'Ya está.', doubts: [], ...NOT_EDITED },
  { speaker: 'A', start: 8, end: 10, text: 'El jueves.', doubts: [], ...NOT_EDITED },
];

const CALLER: SpeakerProfile = {
  label: 'A',
  role: 'caller',
  description: '',
  alias: 'Chuy',
  aliasConfidence: 'low',
  evidence: null,
  sameAs: null,
};

afterEach(() => {
  cleanup();
});

function items() {
  return within(screen.getByRole('list', { name: 'Hablantes' })).getAllByRole('listitem');
}

describe('SpeakerLegend', () => {
  it('cada hablante con su papel y cuánto habla', () => {
    render(<SpeakerLegend segments={SEGMENTS} profiles={new Map([['A', CALLER]])} />);
    expect(items()).toHaveLength(2);
    expect(items()[0]?.textContent).toContain('A · Quien llama');
    expect(items()[0]?.textContent).toContain('80 %');
    expect(items()[0]?.title).toBe('A · Quien llama habla el 80 % del tiempo');
    // Sin lo que dijo la IA, su nombre de siempre.
    expect(items()[1]?.textContent).toContain('Hablante B');
    expect(items()[1]?.textContent).toContain('20 %');
    expect(items()[1]?.querySelector('.tr-voz-barra i')?.getAttribute('style')).toContain(
      '--s: 0.2',
    );
  });

  it('quien habla menos del 1 % no sale con «0 %»', () => {
    const segments: Segment[] = [
      { speaker: 'A', start: 0, end: 300, text: 'Bueno, te cuento.', doubts: [], ...NOT_EDITED },
      { speaker: 'B', start: 300, end: 300.5, text: 'Ajá.', doubts: [], ...NOT_EDITED },
    ];
    render(<SpeakerLegend segments={segments} profiles={new Map()} />);
    expect(items()[1]?.textContent).toContain('<1 %');
    expect(items()[1]?.textContent).not.toContain('0 %');
    expect(items()[1]?.title).toBe('Hablante B habla menos del 1 % del tiempo');
    expect(items()[0]?.textContent).toContain('100 %');
  });

  it('el apodo dudoso va punteado y dice por qué', () => {
    render(<SpeakerLegend segments={SEGMENTS} profiles={new Map([['A', CALLER]])} />);
    const alias = screen.getByText('«Chuy»');
    expect(alias.className).toContain('tr-voz-alias--duda');
    expect(alias.title).toBe('Apodo dudoso: puede ser un error de la transcripción.');
    // El title no lo lee un lector de pantalla: lo dice también en texto oculto.
    expect(alias.nextElementSibling?.className).toBe('sr-only');
    expect(alias.nextElementSibling?.textContent).toBe(' (apodo dudoso)');
  });

  it('un apodo seguro no se marca', () => {
    render(
      <SpeakerLegend
        segments={SEGMENTS}
        profiles={new Map([['A', { ...CALLER, aliasConfidence: 'high' }]])}
      />,
    );
    const alias = screen.getByText('«Chuy»');
    expect(alias.className).not.toContain('tr-voz-alias--duda');
    expect(alias.title).toBe('');
    expect(screen.queryByText('(apodo dudoso)', { exact: false })).toBeNull();
  });

  it('una voz que la IA cree que es la misma que otra lo dice', () => {
    const echo: SpeakerProfile = {
      ...CALLER,
      label: 'B',
      role: 'unknown',
      alias: null,
      sameAs: 'A',
    };
    render(
      <SpeakerLegend
        segments={SEGMENTS}
        profiles={
          new Map([
            ['A', CALLER],
            ['B', echo],
          ])
        }
      />,
    );
    expect(items()[1]?.textContent).toContain('Hablante B');
    const [, second] = items();
    if (!second) throw new Error('falta la voz B');
    const note = within(second).getByText('posiblemente la misma voz que A');
    expect(note.className).toBe('tr-voz-misma');
    // A no lo dice: es la voz de referencia.
    expect(items()[0]?.textContent).not.toContain('misma voz');
  });

  it('la leyenda de las dudas solo aparece si algún renglón las trae', () => {
    render(<SpeakerLegend segments={SEGMENTS} profiles={new Map()} />);
    expect(screen.queryByText('Subrayado punteado: palabra dudosa')).toBeNull();
    cleanup();

    const withDoubt: Segment[] = [
      ...SEGMENTS,
      {
        speaker: 'B',
        start: 11,
        end: 12,
        text: 'Va.',
        doubts: [{ start: 0, end: 2, probability: 0.3 }],
        ...NOT_EDITED,
      },
    ];
    render(<SpeakerLegend segments={withDoubt} profiles={new Map()} />);
    expect(screen.getByText('Subrayado punteado: palabra dudosa')).toBeTruthy();
  });
});
