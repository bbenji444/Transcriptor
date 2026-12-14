// @vitest-environment jsdom
/**
 * «Posibles claves» (F7): sin permiso no hay botón para agregar; agregar
 * abre la ventana con el tema de su categoría ya elegido y, al agregarla,
 * el renglón lo dice y ofrece «Volver a analizar». El diccionario se simula.
 */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { AiTopic } from '../../services/audios';
import type { Dictionary, Topic } from '../../services/dictionary';
import { CodeSuggestionsBlock } from './CodeSuggestionsBlock';

function topic(id: number, name: string, shared: boolean): Topic {
  return {
    id,
    name,
    color: 'violet',
    shared,
    mine: !shared,
    ownerName: '',
    canEdit: true,
    keywords: [],
  };
}

const DICTIONARY: Dictionary = {
  topics: [topic(1, 'Extorsión y secuestro', true), topic(2, 'Narcotráfico', true)],
  colors: ['violet'],
  canEditShared: true,
};

const added = vi.hoisted(() => ({
  mutate: vi.fn(),
}));

vi.mock('../../hooks/useDictionary', () => ({
  useDictionary: () => ({ data: DICTIONARY, isPending: false, error: null }),
  useAddKeyword: () => ({
    mutate: added.mutate,
    reset: vi.fn(),
    isPending: false,
    error: null,
  }),
}));

const SUGGESTION: AiTopic = {
  category: 'drug_trafficking',
  term: 'las muchachas',
  meaning: 'Pastillas',
  confidence: 'low',
  evidence: { segment: 1, seconds: 12, quote: 'traigo a las muchachas' },
};

beforeEach(() => {
  added.mutate.mockReset();
});

afterEach(() => {
  cleanup();
});

function renderBlock(canAdd: boolean, onReanalyze = vi.fn(), onJump = vi.fn()) {
  render(
    <CodeSuggestionsBlock
      suggestions={[SUGGESTION]}
      canAdd={canAdd}
      onJump={onJump}
      onReanalyze={onReanalyze}
    />,
  );
  return { onReanalyze, onJump };
}

describe('CodeSuggestionsBlock', () => {
  it('sin permiso no se ofrece agregarla, pero sí ir al momento', () => {
    const { onJump } = renderBlock(false);
    expect(screen.queryByRole('button', { name: /Agregar/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Ir a «las muchachas» en 0:12' }));
    expect(onJump).toHaveBeenCalledWith(1, 12);
    expect(screen.getByText('traigo a las muchachas')).toBeTruthy();
  });

  it('agregar abre la ventana con el tema de su categoría ya elegido', () => {
    renderBlock(true);
    fireEvent.click(screen.getByRole('button', { name: 'Agregar «las muchachas» al diccionario' }));
    const dialog = screen.getByRole('dialog', { name: 'Agregar clave al diccionario' });
    expect(within(dialog).getByText('Narcotráfico')).toBeTruthy();
    expect(within(dialog).getByLabelText<HTMLInputElement>('Palabra o frase').value).toBe(
      'las muchachas',
    );
    expect(within(dialog).getByLabelText<HTMLInputElement>('Qué significa').value).toBe(
      'Pastillas',
    );
    // Superusuario en un tema del equipo: puede elegir «Para todo el equipo».
    expect(within(dialog).getByRole('switch', { name: 'Para todo el equipo' })).toBeTruthy();

    fireEvent.click(within(dialog).getByRole('button', { name: 'Agregar' }));
    expect(added.mutate).toHaveBeenCalledWith(
      {
        topicId: 2,
        draft: { term: 'las muchachas', meaning: 'Pastillas', kind: 'code' },
        shared: false,
      },
      expect.anything(),
    );
  });

  it('al agregarla lo dice y ofrece volver a analizar', () => {
    added.mutate.mockImplementation((_variables: unknown, options: { onSuccess: () => void }) => {
      options.onSuccess();
    });
    const { onReanalyze } = renderBlock(true);
    fireEvent.click(screen.getByRole('button', { name: 'Agregar «las muchachas» al diccionario' }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar' }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('status').textContent).toContain('Agregada a «Narcotráfico»');
    expect(screen.queryByRole('button', { name: /al diccionario/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Volver a analizar' }));
    expect(onReanalyze).toHaveBeenCalledOnce();
  });
});
