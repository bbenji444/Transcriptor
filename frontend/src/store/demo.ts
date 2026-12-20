/**
 * La demostración que está corriendo (ADR-0013): qué audio vuelve a recorrer
 * los pasos en «En proceso» y desde cuándo. Una a la vez.
 *
 * Lo llenan «Repetir el proceso» del menú de un audio (`AudioView`) y el modo
 * demostración de «Transcribir» (`hooks/demoDrop.ts`), y lo lee
 * la cola (`QueuePanel`). Vive solo en la memoria de la pestaña: al recargar
 * se acaba. No hace: no lleva el reloj del guion (`ui/demo.ts`) ni pide nada
 * al servidor.
 */
import { create } from 'zustand';

import type { Audio } from '../services/audios';

export interface DemoState {
  /** El audio que se está mostrando, o `null` si no hay demostración. */
  audio: Audio | null;
  /** Cuándo empezó (milisegundos de reloj). */
  startedAt: number;
  /** Empieza (o vuelve a empezar) la demostración con un audio. */
  start: (audio: Audio, now?: number) => void;
  /** La termina o la cancela. */
  stop: () => void;
  /** Modo demostración de «Transcribir»: lo que se suelta no se sube. */
  armed: boolean;
  setArmed: (armed: boolean) => void;
  /** Aviso del modo demostración (el archivo no es de un audio listo). */
  notice: string | null;
  setNotice: (notice: string | null) => void;
}

export const useDemoStore = create<DemoState>()((set) => ({
  audio: null,
  startedAt: 0,
  start: (audio, now = Date.now()) => {
    set({ audio, startedAt: now });
  },
  stop: () => {
    set({ audio: null, startedAt: 0 });
  },
  armed: false,
  setArmed: (armed) => {
    set({ armed, notice: null });
  },
  notice: null,
  setNotice: (notice) => {
    set({ notice });
  },
}));
