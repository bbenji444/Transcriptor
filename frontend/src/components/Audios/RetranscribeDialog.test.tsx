// @vitest-environment jsdom
/**
 * «¿Volver a transcribir?» (F7): a la dueña le dice cuánto cuesta; a un
 * superusuario en un audio ajeno, que no se cobra; confirmar manda la
 * petición y, mientras va, el botón se apaga. F7, parte 2: si hay renglones
 * corregidos a mano, avisa que se perderán.
 */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RetranscribeDialog } from './RetranscribeDialog';

const ENGINE = 'openai/gpt-transcribe+gpt-4o-transcribe-diarize';

afterEach(() => {
  cleanup();
});

function renderDialog(free: boolean, pending = false, editedSegments?: number) {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  render(
    <RetranscribeDialog
      engine={ENGINE}
      cost={2}
      free={free}
      editedSegments={editedSegments}
      pending={pending}
      onConfirm={onConfirm}
      onClose={onClose}
    />,
  );
  return { onConfirm, onClose };
}

describe('RetranscribeDialog', () => {
  it('a la dueña le dice con qué motor y cuánto cuesta', () => {
    renderDialog(false);
    expect(screen.getByRole('dialog', { name: '¿Volver a transcribir?' })).toBeTruthy();
    expect(
      screen.getByText(
        /Se transcribe otra vez con OpenAI \(gpt-transcribe \+ gpt-4o-transcribe-diarize\)/,
      ),
    ).toBeTruthy();
    expect(screen.getByText(/^Cuesta 2 créditos, como un audio nuevo/)).toBeTruthy();
    expect(screen.queryByText(/no se le cobra a nadie/)).toBeNull();
  });

  it('a un superusuario en un audio ajeno le dice que no se cobra', () => {
    renderDialog(true);
    expect(screen.getByText('Lo pides como superusuario: no se le cobra a nadie.')).toBeTruthy();
    expect(screen.queryByText(/^Cuesta/)).toBeNull();
  });

  it('confirmar manda la petición; cancelar cierra', () => {
    const { onConfirm, onClose } = renderDialog(false);
    fireEvent.click(screen.getByRole('button', { name: 'Volver a transcribir' }));
    expect(onConfirm).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('mientras va la petición, el botón se apaga', () => {
    const { onConfirm } = renderDialog(false, true);
    const button = screen.getByRole<HTMLButtonElement>('button', { name: '…' });
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('si hay correcciones a mano, avisa cuántas se perderán', () => {
    renderDialog(false, false, 3);
    expect(screen.getByRole('note').textContent).toBe(
      'Se perderán las 3 correcciones a mano de este audio.',
    );
    cleanup();
    renderDialog(false, false, 1);
    expect(screen.getByRole('note').textContent).toBe(
      'Se perderá la corrección a mano de este audio (1 renglón).',
    );
    cleanup();
    renderDialog(false, false, 0);
    expect(screen.queryByRole('note')).toBeNull();
  });
});
