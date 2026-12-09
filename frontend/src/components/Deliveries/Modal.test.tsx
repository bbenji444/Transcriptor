// @vitest-environment jsdom
/** Ventana al centro: a dónde va el foco al abrir y cuándo la cierra Esc. */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { HudTimePicker } from '../ui/HudTimePicker';
import { Modal } from './Modal';

afterEach(cleanup);

describe('Modal', () => {
  it('sin un campo que pida el foco, el foco entra a la ventana', () => {
    render(
      <Modal title="Aviso" onClose={vi.fn()}>
        <p>Texto</p>
      </Modal>,
    );

    expect(document.activeElement).toBe(screen.getByRole('dialog'));
  });

  it('deja el foco en el campo con autoFocus (se abre para escribir)', () => {
    render(
      <Modal title="Nueva carpeta" onClose={vi.fn()}>
        <input aria-label="Nombre" autoFocus />
      </Modal>,
    );

    expect(document.activeElement).toBe(screen.getByRole('textbox', { name: 'Nombre' }));
  });

  it('volver a dibujarla con otro onClose no le quita el foco al campo', () => {
    const { rerender } = render(
      <Modal title="Nueva carpeta" onClose={() => undefined}>
        <input aria-label="Nombre" />
      </Modal>,
    );
    const field = screen.getByRole('textbox', { name: 'Nombre' });
    field.focus();

    // Quien la abre pasa una función nueva en cada dibujo (p. ej. al
    // refrescar la lista de fondo).
    rerender(
      <Modal title="Nueva carpeta" onClose={() => undefined}>
        <input aria-label="Nombre" />
      </Modal>,
    );

    expect(document.activeElement).toBe(field);
  });

  it('Esc la cierra', () => {
    const onClose = vi.fn();
    render(
      <Modal title="Aviso" onClose={onClose}>
        <p>Texto</p>
      </Modal>,
    );

    fireEvent.keyDown(screen.getByRole('dialog', { name: 'Aviso' }), { key: 'Escape' });

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('Esc en un selector abierto adentro cierra el selector, no la ventana', () => {
    const onClose = vi.fn();
    render(
      <Modal title="Nueva búsqueda automática" onClose={onClose}>
        <HudTimePicker label="Desde las" value="09:00" onChange={vi.fn()} />
      </Modal>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^Desde las/ }));
    const picker = screen.getByRole('dialog', { name: 'Elegir hora: Desde las' });

    fireEvent.keyDown(within(picker).getByRole('listbox', { name: 'Horas' }), { key: 'Escape' });

    expect(screen.queryByRole('dialog', { name: 'Elegir hora: Desde las' })).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
  });
});
