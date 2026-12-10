/**
 * Pruebas de `ui/cases.ts`: con quién se comparte una carpeta o de quién es.
 *
 * Escritas de nuevo para el transcriptor (las del localizador eran de las
 * carpetas de números con trayecto).
 */
import { describe, expect, it } from 'vitest';

import { sharingText } from './cases';

describe('sharingText', () => {
  it('dice de quién es una carpeta que me comparten', () => {
    expect(sharingText({ mine: false, ownerName: 'Ana López', sharedWith: [] })).toBe(
      'De Ana López',
    );
  });

  it('dice que una carpeta propia no se comparte', () => {
    expect(sharingText({ mine: true, ownerName: 'Benjamin', sharedWith: [] })).toBe(
      'No se comparte con nadie.',
    );
  });

  it('junta los nombres con «y»', () => {
    const sharedWith = [
      { id: 2, displayName: 'Ana' },
      { id: 3, displayName: 'Pepe' },
      { id: 4, displayName: 'Luis' },
    ];
    expect(sharingText({ mine: true, ownerName: 'Benjamin', sharedWith })).toBe(
      'Compartida con Ana, Pepe y Luis',
    );
  });
});
