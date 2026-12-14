// @vitest-environment jsdom
/**
 * El aviso del análisis mientras se rehace: «Analizando…» de siempre, o
 * «Actualizando el análisis…» si se rehace por una corrección a mano (F7,
 * parte 2).
 */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AnalysisPanel } from './AnalysisPanel';

afterEach(() => {
  cleanup();
});

function renderPanel(updating: boolean | undefined) {
  render(
    <AnalysisPanel
      analysis={null}
      segments={[]}
      status="done"
      reanalyzing
      updating={updating}
      canReanalyze
      requesting={false}
      onReanalyze={vi.fn()}
      onJump={vi.fn()}
      onJumpTo={vi.fn()}
      canAddSuggestions={false}
    />,
  );
}

describe('AnalysisPanel', () => {
  it('después de corregir un renglón dice «Actualizando el análisis…»', () => {
    renderPanel(true);
    expect(screen.getByRole('status').textContent).toBe('Actualizando el análisis…');
  });

  it('al volver a analizar sin correcciones dice lo de siempre', () => {
    renderPanel(undefined);
    expect(screen.getByRole('status').textContent).toBe(
      'Se está analizando con el diccionario de hoy. No hace falta recargar.',
    );
  });
});
