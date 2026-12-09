// @vitest-environment jsdom
/**
 * `showPage`: el HTML interactivo se abre como página en la pestaña del clic,
 * y si el navegador no dejó abrirla, se descarga como archivo.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { showPage } from './useDownloads';

const FILE = {
  blob: new Blob(['<!doctype html><title>Reporte</title>'], { type: 'text/html' }),
  filename: 'reporte-caso-3.html',
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe('showPage', () => {
  it('abre el reporte en la pestaña que se abrió al hacer clic', () => {
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:reporte');
    const tab = { closed: false, location: { href: '' } } as unknown as Window;

    showPage(FILE, tab);

    expect(tab.location.href).toBe('blob:reporte');
  });

  it('sin pestaña (ventana emergente bloqueada), lo descarga', () => {
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:reporte');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);

    showPage(FILE, null);

    expect(click).toHaveBeenCalledOnce();
  });
});
