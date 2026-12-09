// @vitest-environment jsdom
/** Eliminar pide confirmación y se puede deshacer (27/10/2026). */
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ConfirmDelete } from './ConfirmDelete';
import { UNDO_TOAST_MS, UndoToast } from './UndoToast';

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('eliminar con confirmación', () => {
  it('el primer clic no borra: pregunta, y «Cancelar» no hace nada', () => {
    const onConfirm = vi.fn();
    render(<ConfirmDelete what="la búsqueda" onConfirm={onConfirm} />);

    fireEvent.click(screen.getByRole('button', { name: 'Eliminar la búsqueda' }));
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));

    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Eliminar la búsqueda' })).toBeTruthy();
  });

  it('«Sí, eliminar» confirma', () => {
    const onConfirm = vi.fn();
    render(<ConfirmDelete what="el caso" label="Eliminar caso" onConfirm={onConfirm} />);

    fireEvent.click(screen.getByRole('button', { name: 'Eliminar caso el caso' }));
    fireEvent.click(screen.getByRole('button', { name: 'Sí, eliminar' }));

    expect(onConfirm).toHaveBeenCalledOnce();
  });

  it('al preguntar, el foco va a «Sí, eliminar»; Esc cancela y regresa al botón', () => {
    const onConfirm = vi.fn();
    const outside = vi.fn((event: KeyboardEvent) => event.defaultPrevented);
    window.addEventListener('keydown', outside);
    render(<ConfirmDelete what="la búsqueda" onConfirm={onConfirm} />);

    fireEvent.click(screen.getByRole('button', { name: 'Eliminar la búsqueda' }));
    const yes = screen.getByRole('button', { name: 'Sí, eliminar' });
    expect(document.activeElement).toBe(yes);
    fireEvent.keyDown(yes, { key: 'Escape' });
    window.removeEventListener('keydown', outside);

    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.queryByRole('group')).toBeNull();
    expect(document.activeElement).toBe(
      screen.getByRole('button', { name: 'Eliminar la búsqueda' }),
    );
    // Ya atendido: una ventana de afuera no se cierra con el mismo Esc.
    expect(outside).toHaveReturnedWith(true);
  });

  it('con ícono, «Cancelar» también regresa el foco al ícono', () => {
    render(<ConfirmDelete what="el número" icon={<span>x</span>} onConfirm={vi.fn()} />);

    fireEvent.click(screen.getByRole('button', { name: 'Eliminar el número' }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));

    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Eliminar el número' }));
  });
});

describe('aviso para deshacer', () => {
  it('«Deshacer» avisa y el aviso se va solo', () => {
    vi.useFakeTimers();
    const onUndo = vi.fn();
    const onClose = vi.fn();
    render(<UndoToast message="Se eliminó el caso." onUndo={onUndo} onClose={onClose} />);

    fireEvent.click(screen.getByRole('button', { name: 'Deshacer' }));
    expect(onUndo).toHaveBeenCalledOnce();
    act(() => {
      vi.advanceTimersByTime(UNDO_TOAST_MS);
    });

    expect(onClose).toHaveBeenCalledOnce();
  });
});
