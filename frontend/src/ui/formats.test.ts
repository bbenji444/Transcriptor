/**
 * Los formatos que se nombran en la zona para soltar (F8, rediseño).
 */
import { describe, expect, it } from 'vitest';

import { namedFormats } from './formats';
import { TRANSCRIBE_TEXTS } from './texts';

const ALL = ['3gp', 'aac', 'amr', 'flac', 'm4a', 'mp3', 'oga', 'ogg', 'opus', 'wav', 'webm'];

describe('namedFormats', () => {
  it('nombra los comunes en su orden y cuenta los demás', () => {
    expect(namedFormats(ALL)).toEqual({ shown: ['mp3', 'wav', 'opus', 'm4a', 'amr'], others: 6 });
  });

  it('solo nombra los que el servidor acepta', () => {
    expect(namedFormats(['wav', 'flac'])).toEqual({ shown: ['wav'], others: 1 });
  });

  it('sin ninguno de los comunes, nombra los del servidor', () => {
    expect(namedFormats(['flac', 'oga'])).toEqual({ shown: ['flac', 'oga'], others: 0 });
    expect(namedFormats([])).toEqual({ shown: [], others: 0 });
  });
});

describe('la línea de formatos', () => {
  it('dice cuántos más hay, en singular y en plural', () => {
    const { shown, others } = namedFormats(ALL);
    expect(TRANSCRIBE_TEXTS.formatsLine(shown, others)).toBe(
      'MP3, WAV, OPUS, M4A, AMR y otros 6 formatos',
    );
    expect(TRANSCRIBE_TEXTS.formatsLine(['wav'], 1)).toBe('WAV y otro formato');
  });

  it('sin más formatos, los une con «y»', () => {
    expect(TRANSCRIBE_TEXTS.formatsLine(['mp3', 'wav'], 0)).toBe('MP3 y WAV');
  });

  it('la lista completa, para el lector de pantalla', () => {
    expect(TRANSCRIBE_TEXTS.formatsAll(['mp3', 'wav'])).toBe('Formatos que se aceptan: MP3, WAV');
  });
});
