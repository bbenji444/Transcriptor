// @vitest-environment jsdom
/**
 * «Tema de la conversación» (F7): el título corto contra el largo, el aviso
 * cuando no hay título, las menciones que llevan al minuto, los
 * hablantes con papel o apodo; sin decir cómo ni con qué se hizo, ni cuántos
 * datos se descartaron (regla de Benji, 11-12/12/2026).
 */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { AiInsight } from '../../services/audios';
import { SubjectCard } from './SubjectCard';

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
      evidence: null,
      sameAs: null,
    },
    {
      label: 'B',
      role: 'unknown',
      description: '',
      alias: null,
      aliasConfidence: 'high',
      evidence: null,
      sameAs: null,
    },
  ],
  topics: [],
  codeSuggestions: [],
  places: [{ text: 'la central', segment: 2, seconds: 20 }],
  times: [{ text: 'el jueves', segment: 1, seconds: 2.5 }],
  discarded: 2,
};

afterEach(() => {
  cleanup();
});

function renderCard(insight: AiInsight = INSIGHT, onJump = vi.fn()) {
  render(<SubjectCard insight={insight} onJump={onJump} />);
  return onJump;
}

describe('SubjectCard', () => {
  it('el título corto va con la letra de los títulos', () => {
    renderCard();
    // Un nivel abajo del nombre del audio (h3 en AudioView): es una sección suya.
    const title = screen.getByRole('heading', { level: 4, name: 'Entrega del jueves' });
    expect(title.className).not.toContain('tr-tema-largo');
    expect(screen.getByRole('region', { name: 'Entrega del jueves' })).toBeTruthy();
    expect(screen.getByText('Acuerdan una entrega en la central.')).toBeTruthy();
  });

  it('el título largo pasa a la letra de texto', () => {
    const long = 'Acuerdan entregar un paquete el jueves en la central de abastos del norte';
    renderCard({ ...INSIGHT, subject: { title: long, description: '' } });
    expect(screen.getByRole('heading', { name: long }).className).toContain('tr-tema-largo');
  });

  it('sin título, dice que no se pudo decir de qué trata', () => {
    renderCard({ ...INSIGHT, subject: { title: '', description: '' } });
    expect(
      screen.getByRole('heading', {
        name: 'No se pudo decir de qué trata esta conversación.',
      }),
    ).toBeTruthy();
  });

  it('tocar un lugar o una hora lleva al audio a ese momento', () => {
    const onJump = renderCard();
    fireEvent.click(screen.getByRole('button', { name: 'Ir a «la central» en 0:20' }));
    expect(onJump).toHaveBeenCalledWith(2, 20);
    fireEvent.click(screen.getByRole('button', { name: 'Ir a «el jueves» en 0:02' }));
    expect(onJump).toHaveBeenLastCalledWith(1, 2.5);
  });

  it('la categoría, la valoración con su motivo y el pie, sin decir con qué', () => {
    renderCard();
    expect(screen.getByText('Narcotráfico')).toBeTruthy();
    const level = screen.getByText('Valoración: Alta').closest('[title]');
    expect(level?.getAttribute('title')).toBe(
      'Hablan de una entrega en clave. · Es aparte del nivel del diccionario.',
    );
    expect(screen.getByText('Revísalo contra el audio.').className).toBe('tr-tema-pie');
    // Sin la marca «IA» ni el nombre del servicio.
    const card = screen.getByRole('region', { name: 'Entrega del jueves' });
    expect(card.textContent).not.toMatch(/\bIA\b|OpenAI|gpt-|\bmotor\b/i);
    expect(card.querySelector('.tr-ia')).toBeNull();
  });

  it('los hablantes con papel o apodo; el apodo dudoso se marca', () => {
    renderCard();
    const voices = screen.getByRole('list', { name: 'Hablantes' });
    // B no tiene papel ni apodo: no se lista.
    expect(voices.children).toHaveLength(1);
    expect(screen.getByText('A · Quien llama')).toBeTruthy();
    const alias = screen.getByText('«Chuy»');
    expect(alias.className).toContain('tr-voz-alias--duda');
    expect(alias.getAttribute('title')).toBe(
      'Apodo dudoso: puede ser un error de la transcripción.',
    );
    // El title no lo lee un lector de pantalla: lo dice también en texto oculto.
    expect(alias.nextElementSibling?.className).toBe('sr-only');
    expect(alias.nextElementSibling?.textContent).toBe(' (apodo dudoso)');
  });

  it('una voz sin papel ni apodo se lista si posiblemente es la misma que otra', () => {
    const [caller, other] = INSIGHT.speakers;
    if (!caller || !other) throw new Error('faltan hablantes en INSIGHT');
    renderCard({ ...INSIGHT, speakers: [caller, { ...other, sameAs: 'A' }] });
    const voices = screen.getByRole('list', { name: 'Hablantes' });
    expect(voices.children).toHaveLength(2);
    expect(voices.children[1]?.textContent).toContain('Hablante B');
    expect(screen.getByText('posiblemente la misma voz que A').className).toBe('tr-voz-misma');
  });

  it('no dice cuántos datos se descartaron (es del método)', () => {
    renderCard();
    expect(screen.queryByText(/descart/)).toBeNull();
  });
});
