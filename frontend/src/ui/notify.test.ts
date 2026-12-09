// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';

import { announceResult, maskPhone, tabTitle } from './notify';
import { waitProgress, waitStatus } from './waiting';

describe('avisos', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('el aviso nunca lleva el número completo', () => {
    expect(maskPhone('5512345678')).toBe('55 •••• 5678');
    expect(maskPhone('+52 55 1234 5678')).toBe('55 •••• 5678');
  });

  it('el título de la pestaña cuenta las consultas en curso', () => {
    expect(tabTitle(0)).toBe('Localizador');
    expect(tabTitle(3)).toBe('(3) Localizador');
  });

  it('con la pestaña en segundo plano deja un aviso sin datos sensibles', () => {
    const created: { title: string; body?: string }[] = [];
    // Una función normal (no flecha): el código la llama con `new`.
    const FakeNotification = vi.fn(function (title: string, options?: { body?: string }) {
      created.push({ title, body: options?.body });
    });
    vi.stubGlobal('Notification', Object.assign(FakeNotification, { permission: 'granted' }));
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
    window.matchMedia = vi.fn(() => ({ matches: false }) as MediaQueryList);

    announceResult('5512345678', true);

    expect(created).toEqual([
      { title: 'Ubicación encontrada', body: '55 •••• 5678 · ya está en el globo' },
    ]);
  });

  it('con la pestaña a la vista no deja aviso', () => {
    const constructed = vi.fn();
    vi.stubGlobal('Notification', Object.assign(constructed, { permission: 'granted' }));
    vi.spyOn(document, 'hidden', 'get').mockReturnValue(false);
    window.matchMedia = vi.fn(() => ({ matches: false }) as MediaQueryList);

    announceResult('5512345678', true);

    expect(constructed).not.toHaveBeenCalled();
  });
});

describe('la espera', () => {
  it('el anillo se llena en 4 minutos y no se pasa', () => {
    expect(waitProgress(0)).toBe(0);
    expect(waitProgress(120_000)).toBe(0.5);
    expect(waitProgress(600_000)).toBe(1);
  });

  it('la frase cambia para que se sepa que es normal esperar', () => {
    expect(waitStatus(5_000, 'fuente_a')).toBe('Preguntando a Telcel…');
    expect(waitStatus(5_000, 'fuente_b')).toBe('Preguntando a Altán…');
    // Varias en curso, unas a cada compañía.
    expect(waitStatus(5_000, null)).toBe('Preguntando a Telcel y Altán…');
    expect(waitStatus(90_000, 'fuente_a')).toMatch(/hasta 4 minutos/);
    expect(waitStatus(300_000, 'fuente_b')).toMatch(/más de lo normal/);
  });
});
