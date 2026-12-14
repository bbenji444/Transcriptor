// @vitest-environment jsdom
/**
 * «Temas para la fiscalía» (F7): tocar un tema lleva al minuto de su cita,
 * la confianza tiene texto para lectores de pantalla y, sin temas, se dice.
 */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { AiTopic } from '../../services/audios';
import { AiTopicsBlock } from './AiTopicsBlock';

const TOPIC: AiTopic = {
  category: 'drug_trafficking',
  term: 'el pollo',
  meaning: 'Cocaína',
  confidence: 'medium',
  evidence: { segment: 2, seconds: 75, quote: 'llega el pollo el jueves' },
};

afterEach(() => {
  cleanup();
});

describe('AiTopicsBlock', () => {
  it('tocar un tema lleva el audio a su cita', () => {
    const onJump = vi.fn();
    render(
      <AiTopicsBlock
        topics={[TOPIC]}
        speakersBySegment={() => 'A · Quien llama'}
        onJump={onJump}
      />,
    );
    const button = screen.getByRole('button', { name: 'Ir a «el pollo» en 1:15' });
    expect(button.textContent).toContain('Cocaína · Narcotráfico · A · Quien llama');
    expect(button.querySelector('q.tr-cita')?.textContent).toBe('llega el pollo el jueves');
    expect(button.getAttribute('style')).toContain('--tema: var(--hud-violet)');
    fireEvent.click(button);
    expect(onJump).toHaveBeenCalledWith(2, 75);
  });

  it('la confianza se lee en texto, no solo en rayitas', () => {
    render(<AiTopicsBlock topics={[TOPIC]} speakersBySegment={() => ''} onJump={vi.fn()} />);
    const button = screen.getByRole('button', { name: 'Ir a «el pollo» en 1:15' });
    const describedBy = button.getAttribute('aria-describedby') ?? '';
    expect(document.getElementById(describedBy)?.textContent).toBe('Confianza media');
    expect(button.querySelector('.tr-conf')?.getAttribute('data-level')).toBe('medium');
  });

  it('sin temas, dice que la IA no encontró nada', () => {
    render(<AiTopicsBlock topics={[]} speakersBySegment={() => ''} onJump={vi.fn()} />);
    expect(screen.getByText('La IA no encontró nada de interés para la fiscalía.')).toBeTruthy();
    expect(screen.queryByRole('list')).toBeNull();
    expect(screen.getByText('IA').getAttribute('title')).toContain('Revísalo contra el audio');
  });
});
