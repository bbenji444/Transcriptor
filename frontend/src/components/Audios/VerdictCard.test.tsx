// @vitest-environment jsdom
/**
 * La tarjeta de la valoración: la palabra, el anillo de tres tramos (tantos
 * encendidos como el nivel, con la cifra en el centro) y el motivo.
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import type { AiInsight, InterestLabel } from '../../services/audios';
import { VerdictCard } from './VerdictCard';

function insight(aiLevel: InterestLabel, aiLevelReason = 'Hablan de una entrega.'): AiInsight {
  return {
    subject: { title: 'Entrega', description: 'Acuerdan una entrega.' },
    category: 'drug_trafficking',
    aiLevel,
    aiLevelReason,
    speakers: [],
    topics: [],
    codeSuggestions: [],
    places: [],
    times: [],
    discarded: 0,
  };
}

afterEach(cleanup);

describe('VerdictCard', () => {
  it.each([
    ['none', 0],
    ['low', 1],
    ['medium', 2],
    ['high', 3],
  ] as const)('en «%s» enciende %i tramos del anillo', (level, lit) => {
    const { container } = render(<VerdictCard insight={insight(level)} />);
    expect(container.querySelectorAll('.tr-veredicto-anillo circle.on')).toHaveLength(lit);
    // Tres tramos y el aro punteado que gira.
    expect(container.querySelectorAll('.tr-veredicto-anillo circle')).toHaveLength(4);
  });

  it('el anillo es adorno: lo que se lee es la palabra y el motivo', () => {
    const { container } = render(<VerdictCard insight={insight('high')} />);
    expect(container.querySelector('.tr-veredicto-anillo')?.getAttribute('aria-hidden')).toBe(
      'true',
    );
    expect(screen.getByText('Alta')).toBeTruthy();
    expect(screen.getByText('Hablan de una entrega.')).toBeTruthy();
  });

  it('sin motivo, dice qué es la valoración', () => {
    render(<VerdictCard insight={insight('low', '')} />);
    expect(screen.getByText('Qué tan grave es lo que se habla en la llamada.')).toBeTruthy();
  });
});
