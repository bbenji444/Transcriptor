// @vitest-environment jsdom
/**
 * «¿Volver a transcribir?» (F7): a la dueña le dice cuánto cuesta; a un
 * superusuario en un audio ajeno, que no se cobra; confirmar manda la
 * petición y, mientras va, el botón se apaga. F7, parte 2: si hay renglones
 * corregidos a mano, avisa que se perderán.
 */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RetranscribeDialog } from './RetranscribeDialog';

const ENGINE = 'openai/gpt-transcribe+gpt-4o-transcribe-diarize';

afterEach(() => {
  cleanup();
});

interface DialogOptions {
  pending?: boolean;
  engine?: string;
  separatesSpeakers?: boolean | null;
  editedSegments?: number;
}

function renderDialog(
  free: boolean,
  {
    pending = false,
    engine = ENGINE,
    separatesSpeakers = true,
    editedSegments,
  }: DialogOptions = {},
) {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  render(
    <RetranscribeDialog
      engine={engine}
      separatesSpeakers={separatesSpeakers}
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
    // Solo el proveedor: el modelo completo va en «Datos».
    expect(
      screen.getByText(
        'Se transcribe otra vez con OpenAI, separando hablantes, y se vuelve a analizar.',
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/gpt-/)).toBeNull();
    expect(screen.getByText(/^Cuesta 2 créditos, como un audio nuevo/)).toBeTruthy();
    expect(screen.queryByText(/no se le cobra a nadie/)).toBeNull();
  });

  it('con un motor que no separa hablantes no lo promete', () => {
    renderDialog(false, { engine: 'whisper/large-v3-turbo', separatesSpeakers: false });
    expect(
      screen.getByText(
        'Se transcribe otra vez con Whisper local, que no separa hablantes, y se vuelve a analizar.',
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/separando hablantes/)).toBeNull();
  });

  it('si no se sabe el motor tampoco promete hablantes', () => {
    renderDialog(false, { engine: '', separatesSpeakers: null });
    expect(
      screen.getByText('Se transcribe otra vez con el motor de hoy y se vuelve a analizar.'),
    ).toBeTruthy();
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

  it('un motor sin hablantes y correcciones a mano: se ven los dos avisos', () => {
    renderDialog(false, {
      engine: 'whisper/large-v3-turbo',
      separatesSpeakers: false,
      editedSegments: 2,
    });
    const dialog = screen.getByRole('dialog', { name: '¿Volver a transcribir?' });
    // El de la parte 1 (no promete hablantes) y su costo…
    expect(
      within(dialog).getByText(
        'Se transcribe otra vez con Whisper local, que no separa hablantes, y se vuelve a analizar.',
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
