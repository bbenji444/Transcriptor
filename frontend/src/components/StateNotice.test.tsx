/**
 * Los estados de pantalla (F8, rediseño): qué pasa, qué hacer y la acción.
 *
 * @vitest-environment jsdom
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { StateNotice } from './StateNotice';

afterEach(() => {
  cleanup();
});

describe('StateNotice', () => {
  it('un vacío se anuncia como estado y lleva su acción', () => {
    render(
      <StateNotice
        icon="library_music"
        title="Todavía no hay audios"
        body="Sube una llamada."
        action={<a href="#/">Transcribir un audio</a>}
      />,
    );
    const notice = screen.getByRole('status');
    expect(notice.getAttribute('data-tono')).toBe('quiet');
    expect(notice.textContent).toContain('Todavía no hay audios');
    expect(notice.textContent).toContain('Sube una llamada.');
    expect(screen.getByRole('link', { name: 'Transcribir un audio' })).toBeTruthy();
  });

  it('un error se anuncia como alerta', () => {
    render(<StateNotice icon="warning" title="No se pudo cargar" tone="error" />);
    const notice = screen.getByRole('alert');
    expect(notice.getAttribute('data-tono')).toBe('error');
    expect(notice.querySelector('.tr-estado-cuerpo')).toBeNull();
  });
});
