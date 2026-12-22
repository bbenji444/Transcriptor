// @vitest-environment jsdom
/**
 * Una carpeta abierta (F7, D16): las migas van arriba y, en su propio
 * renglón, el rótulo «Carpeta» con el nombre como título de la página, igual
 * que en «Audios». La carpeta y su tabla se simulan.
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Case } from '../../services/cases';
import { WithQuery } from '../../test/withQuery';
import { CaseFolder } from './CaseFolder';

const FOLDER: Case = {
  id: 3,
  userId: 1,
  ownerName: 'Benjamin',
  mine: true,
  name: 'Carpeta de prueba',
  notes: '',
  status: 'open',
  audioCount: 2,
  valuation: { high: 1, medium: 0, low: 1, none: 0, pending: 0 },
  durationSeconds: 120,
  topTopic: null,
  sharedWith: [],
  createdAt: '2026-12-01T18:00:00Z',
  updatedAt: '2026-12-02T18:00:00Z',
};

vi.mock('../../hooks/useCases', () => ({
  useCase: () => ({ data: FOLDER, error: null, isPending: false }),
  useDeleteCase: () => ({ mutate: vi.fn(), isPending: false, error: null }),
}));

// La tabla pide sus audios al servidor: aquí no importa.
vi.mock('../Audios/AudioTable', () => ({
  AudioTable: () => null,
}));

afterEach(() => {
  cleanup();
});

describe('CaseFolder', () => {
  it('pone las migas arriba y el rótulo con el nombre en su propio renglón', () => {
    const { container } = render(<CaseFolder id={3} />, { wrapper: WithQuery });

    const top = container.querySelector('.tr-carpeta-arriba');
    expect(top).not.toBeNull();
    // Las migas son lo primero: «Carpetas» a la izquierda del nombre.
    expect(top?.firstElementChild?.getAttribute('aria-label')).toBe('Ruta');
    expect(screen.getByRole('link', { name: 'Carpetas' })).toBeTruthy();

    const title = screen.getByRole('heading', { level: 2, name: 'Carpeta de prueba' });
    expect(title.classList.contains('hud-title')).toBe(true);
    const kicker = title.previousElementSibling;
    expect(kicker?.className).toBe('hud-kicker');
    expect(kicker?.textContent).toBe('Carpeta');
  });
});
