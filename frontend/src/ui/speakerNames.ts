/**
 * Los nombres que la persona les puso a los participantes de un audio
 * («A» → «Juan Pérez», 16/12/2026), para que todo lo que dice el título de
 * un hablante (el texto, los hallazgos, la leyenda, la corrección) diga el
 * mismo nombre sin pasarlo de mano en mano.
 *
 * Lo provee `AudioView` con lo que trae el detalle; fuera de un audio está
 * vacío. No hace: no guarda nombres (`useNameSpeaker`).
 */
import { createContext, useContext } from 'react';

const NO_NAMES: Readonly<Record<string, string>> = {};

export const SpeakerNamesContext = createContext<Readonly<Record<string, string>>>(NO_NAMES);

/** Los nombres de los participantes del audio abierto (vacío si no hay). */
export function useSpeakerNames(): Readonly<Record<string, string>> {
  return useContext(SpeakerNamesContext);
}
