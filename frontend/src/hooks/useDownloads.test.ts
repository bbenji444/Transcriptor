// @vitest-environment jsdom
/**
 * `saveFile` (la descarga con el nombre de la API, o uno neutro si no lo
 * manda) y `reportError` (la frase de cada error). Reescrito con la forma de
 * `hooks/useDownloads.test.ts` del localizador: allá se probaba la pestaña
 * del HTML interactivo; aquí el HTML se descarga como el PDF.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../services/http';
import { REPORT_TEXTS } from '../ui/texts';
import { reportError, saveFile } from './useDownloads';

const BLOB = new Blob(['%PDF-falso'], { type: 'application/pdf' });

let saved: string[];

beforeEach(() => {
  saved = [];
  // jsdom no trae createObjectURL: la descarga solo necesita una dirección.
  Object.assign(URL, { createObjectURL: () => 'blob:reporte', revokeObjectURL: () => undefined });
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('saveFile', () => {
  it('descarga con el nombre que sugiere la API y no deja el enlace en la página', () => {
    saveFile({ blob: BLOB, filename: 'transcriptor-audio-1-20261209.pdf' }, 'otro.pdf');

    expect(saved).toEqual(['transcriptor-audio-1-20261209.pdf']);
    expect(document.querySelector('a[download]')).toBeNull();
  });

  it('sin nombre de la API, usa el de respaldo', () => {
    saveFile({ blob: BLOB, filename: null }, 'transcriptor-reporte.html');

    expect(saved).toEqual(['transcriptor-reporte.html']);
  });

  it('libera el archivo en memoria un rato después, no al instante', () => {
    vi.useFakeTimers();
    const revoke = vi.spyOn(URL, 'revokeObjectURL');

    saveFile({ blob: BLOB, filename: 'a.pdf' }, 'b.pdf');

    expect(revoke).not.toHaveBeenCalled();
    vi.runAllTimers();
    expect(revoke).toHaveBeenCalledWith('blob:reporte');
  });
});

describe('reportError', () => {
  it('un audio sin texto (409 audio_not_ready)', () => {
    const error = new ApiError('No está listo.', 'audio_not_ready', { status: 'queued' }, 409);

    expect(reportError(error)).toBe(REPORT_TEXTS.notReady);
  });

  it('algo que ya no existe o no se puede ver (404)', () => {
    expect(reportError(new ApiError('No existe esa carpeta.', 'case_not_found', {}, 404))).toBe(
      REPORT_TEXTS.notFound,
    );
  });

  it('cualquier otro error dice el mensaje de siempre', () => {
    expect(reportError(new ApiError('No se pudo contactar a la API.', 'network_error'))).toBe(
      'No se pudo contactar a la API.',
    );
    expect(reportError(new ApiError('Formato no válido.', 'validation_error', {}, 422))).toBe(
      'Formato no válido.',
    );
    // Un 409 de otra cosa no es «sin texto».
    expect(reportError(new ApiError('Choca con otra cosa.', 'conflict', {}, 409))).toBe(
      'Choca con otra cosa.',
    );
  });
});
