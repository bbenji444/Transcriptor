// @vitest-environment jsdom
/**
 * «¿Volver a transcribir?» (F7): a la dueña le dice cuánto cuesta; a un
 * superusuario en un audio ajeno, que no se cobra; confirmar manda la
 * petición y, mientras va, el botón se apaga.
 */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RetranscribeDialog } from './RetranscribeDialog';

const ENGINE = 'openai/gpt-transcribe+gpt-4o-transcribe-diarize';

afterEach(() => {
  cleanup();
});

function renderDialog(
  free: boolean,
  pending = false,
  engine = ENGINE,
  separatesSpeakers: boolean | null = true,
) {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  render(
    <RetranscribeDialog
      engine={engine}
      separatesSpeakers={separatesSpeakers}
      cost={2}
      free={free}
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
    renderDialog(false, false, 'whisper/large-v3-turbo', false);
    expect(
      screen.getByText(
        'Se transcribe otra vez con Whisper local, que no separa hablantes, y se vuelve a analizar.',
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/separando hablantes/)).toBeNull();
  });

  it('si no se sabe el motor tampoco promete hablantes', () => {
    renderDialog(false, false, '', null);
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
    const { onConfirm } = renderDialog(false, true);
    const button = screen.getByRole<HTMLButtonElement>('button', { name: '…' });
    expect(button.disabled).toBe(true);
    fireEvent.click(button);
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
