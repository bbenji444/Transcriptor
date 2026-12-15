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

function renderBlock(canAdd: boolean, onReanalyze = vi.fn(), onJump = vi.fn(), busy = false) {
  const block = (isBusy: boolean) => (
    <CodeSuggestionsBlock
      suggestions={[SUGGESTION]}
      canAdd={canAdd}
      busy={isBusy}
      onJump={onJump}
      onReanalyze={onReanalyze}
    />
  );
  const { rerender } = render(block(busy));
  return {
    onReanalyze,
    onJump,
    setBusy: (isBusy: boolean) => {
      rerender(block(isBusy));
    },
  };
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

  it('el aviso va en una región viva que ya estaba montada', () => {
    added.mutate.mockImplementation((_variables: unknown, options: { onSuccess: () => void }) => {
      options.onSuccess();
    });
    renderBlock(true);
    // Montada desde antes y vacía: así el lector de pantalla anuncia el cambio.
    const status = screen.getByRole('status');
    expect(status.textContent).toBe('');
    fireEvent.click(screen.getByRole('button', { name: 'Agregar «las muchachas» al diccionario' }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar' }));

    expect(screen.getByRole('status')).toBe(status);
    expect(status.textContent).toContain('Agregada a «Narcotráfico»');
  });

  it('al cerrar la ventana el foco no se pierde', () => {
    added.mutate.mockImplementation((_variables: unknown, options: { onSuccess: () => void }) => {
      options.onSuccess();
    });
    renderBlock(true);
    const add = screen.getByRole('button', { name: 'Agregar «las muchachas» al diccionario' });

    // Cancelar: regresa al botón que la abrió.
    fireEvent.click(add);
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(document.activeElement).toBe(add);

    // Agregar: ese botón desaparece; el foco va a «Volver a analizar».
    fireEvent.click(add);
    fireEvent.click(screen.getByRole('button', { name: 'Agregar' }));
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Volver a analizar' }));
  });

  it('mientras se vuelve a analizar el botón se apaga y no pide otra vez', () => {
    added.mutate.mockImplementation((_variables: unknown, options: { onSuccess: () => void }) => {
      options.onSuccess();
    });
    const { onReanalyze, setBusy } = renderBlock(true);
    fireEvent.click(screen.getByRole('button', { name: 'Agregar «las muchachas» al diccionario' }));
    fireEvent.click(screen.getByRole('button', { name: 'Agregar' }));

    setBusy(true);
    const button = screen.getByRole<HTMLButtonElement>('button', { name: 'Analizando…' });
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    fireEvent.click(button);
    expect(onReanalyze).not.toHaveBeenCalled();
  });
});
