/**
 * El bloque del original de un renglón corregido a mano (F7, parte 2):
 * quién, cuándo y lo que escribió la máquina. Lo abren dos botones del mismo
 * renglón, la etiqueta «Corregido a mano» y «Ver original»
 * (`SegmentCorrection`), así que su estado vive en el renglón
 * (`AudioPlayback`).
 *
 * No hace: no dibuja nada.
 */
import { useCallback, useId, useState } from 'react';

/** Si el bloque está abierto, su id (para `aria-controls`) y cómo abrirlo o cerrarlo. */
export interface OriginalPanel {
  open: boolean;
  id: string;
  toggle: () => void;
}

/** El estado del bloque del original de un renglón (uno por renglón). */
export function useOriginalPanel(): OriginalPanel {
  const [open, setOpen] = useState(false);
  const id = useId();
  const toggle = useCallback(() => {
    setOpen((value) => !value);
  }, []);
  return { open, id, toggle };
}
