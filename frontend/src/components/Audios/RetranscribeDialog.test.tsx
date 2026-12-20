// @vitest-environment jsdom
/**
 * «¿Volver a transcribir?» (F7): a la dueña le dice cuánto cuesta; a un
 * superusuario en un audio ajeno, que no se cobra; confirmar manda la
 * petición y, mientras va, el botón se apaga. F7, parte 2: si hay renglones
 * corregidos a mano, avisa que se perderán. Nunca dice con qué se
 * transcribe (regla de Benji, 11-12/12/2026).
 */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RetranscribeDialog } from './RetranscribeDialog';

afterEach(() => {
  cleanup();
});

interface DialogOptions {
  pending?: boolean;
  separatesSpeakers?: boolean | null;
  editedSegments?: number;
  joinedSegments?: number;
}

function renderDialog(
  free: boolean,
  { pending = false, separatesSpeakers = true, editedSegments, joinedSegments }: DialogOptions = {},
) {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  render(
    <RetranscribeDialog
      separatesSpeakers={separatesSpeakers}
      cost={2}
      free={free}
      editedSegments={editedSegments}
      joinedSegments={joinedSegments}
      pending={pending}
      onConfirm={onConfirm}
      onClose={onClose}
    />,
  );
  return { onConfirm, onClose };
}

describe('RetranscribeDialog', () => {
  it('a la dueña le dice que separa hablantes y cuánto cuesta, sin decir con qué', () => {
    renderDialog(false);
    const dialog = screen.getByRole('dialog', { name: '¿Volver a transcribir?' });
    expect(
      screen.getByText('Se transcribe otra vez, separando hablantes, y se vuelve a analizar.'),
    ).toBeTruthy();
    expect(dialog.textContent).not.toMatch(/OpenAI|gpt-|whisper|\bmotor\b|\bIA\b/i);
    expect(screen.getByText(/^Cuesta 2 créditos, como un audio nuevo/)).toBeTruthy();
    expect(screen.queryByText(/no se le cobra a nadie/)).toBeNull();
  });

  it('si hoy no se separan hablantes no lo promete', () => {
    renderDialog(false, { separatesSpeakers: false });
    expect(
      screen.getByText('Se transcribe otra vez, sin separar hablantes, y se vuelve a analizar.'),
    ).toBeTruthy();
    expect(screen.queryByText(/separando hablantes/)).toBeNull();
  });

  it('si no se sabe tampoco promete hablantes', () => {
    renderDialog(false, { separatesSpeakers: null });
    expect(screen.getByText('Se transcribe otra vez y se vuelve a analizar.')).toBeTruthy();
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
    const { onConfirm } = renderDialog(false, { pending: true });
    const button = screen.getByRole<HTMLButtonElement>('button', { name: '…' });
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it('si hay correcciones a mano, avisa cuántas se perderán', () => {
    renderDialog(false, { editedSegments: 3 });
    expect(screen.getByRole('note').textContent).toBe(
      'Se perderán las 3 correcciones a mano de este audio.',
    );
    cleanup();
    renderDialog(false, { editedSegments: 1 });
    expect(screen.getByRole('note').textContent).toBe(
      'Se perderá la corrección a mano de este audio (1 renglón).',
    );
    cleanup();
    renderDialog(false, { editedSegments: 0 });
    expect(screen.queryByRole('note')).toBeNull();
  });

  it('si hay renglones unidos a mano, también avisa que se perderán', () => {
    renderDialog(false, { joinedSegments: 2 });
    expect(screen.getByRole('note').textContent).toBe(
      'Se perderán los 2 renglones unidos a mano de este audio.',
    );
    cleanup();
    renderDialog(false, { joinedSegments: 1, editedSegments: 1 });
    expect(screen.getAllByRole('note').map((note) => note.textContent)).toEqual([
      'Se perderá la corrección a mano de este audio (1 renglón).',
      'Se perderá la unión a mano de este audio (1 renglón).',
    ]);
  });

  it('sin hablantes y con correcciones a mano: se ven los dos avisos', () => {
    renderDialog(false, { separatesSpeakers: false, editedSegments: 2 });
    const dialog = screen.getByRole('dialog', { name: '¿Volver a transcribir?' });
    // El de la parte 1 (no promete hablantes) y su costo…
    expect(
      within(dialog).getByText(
        'Se transcribe otra vez, sin separar hablantes, y se vuelve a analizar.',
      ),
    ).toBeTruthy();
    expect(within(dialog).getByText(/^Cuesta 2 créditos, como un audio nuevo/)).toBeTruthy();
    // …y el de la corrección a mano, en la misma ventana, antes de los botones.
    const note = within(dialog).getByRole('note');
    expect(note.textContent).toBe('Se perderán las 2 correcciones a mano de este audio.');
    const confirm = within(dialog).getByRole('button', { name: 'Volver a transcribir' });
    expect(note.compareDocumentPosition(confirm) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
