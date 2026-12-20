/**
 * El modo demostración de «Transcribir»: soltar un archivo arranca la
 * demostración del audio listo con ese nombre, y nunca sube nada.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Audio } from '../services/audios';
import { useDemoStore } from '../store/demo';
import { useUploadsStore } from '../store/uploads';
import { demoFromFiles } from './demoDrop';

const AUDIO = { id: 20, name: 'llamada.wav', status: 'done' } as Audio;
const file = (name: string) => new File(['x'], name, { type: 'audio/wav' });

afterEach(() => {
  useDemoStore.getState().stop();
  useDemoStore.getState().setArmed(false);
});

describe('demoFromFiles', () => {
  it('con un audio listo de ese nombre, arranca la demostración y cierra el resultado', async () => {
    useUploadsStore.getState().select(7);
    const find = vi.fn().mockResolvedValue(AUDIO);
    expect(await demoFromFiles([file('llamada.wav')], find)).toBe(true);
    expect(find).toHaveBeenCalledWith('llamada.wav');
    expect(useDemoStore.getState().audio?.id).toBe(20);
    expect(useUploadsStore.getState().selectedId).toBeNull();
    expect(useUploadsStore.getState().staged).toEqual([]);
  });

  it('si no hay un audio listo con ese nombre, avisa y no sube ni arranca nada', async () => {
    expect(await demoFromFiles([file('otro.wav')], () => Promise.resolve(null))).toBe(false);
    expect(useDemoStore.getState().audio).toBeNull();
    expect(useDemoStore.getState().notice).toContain('«otro.wav»');
    expect(useUploadsStore.getState().staged).toEqual([]);
    expect(useUploadsStore.getState().uploads).toEqual([]);
  });

  it('si la búsqueda falla, también avisa en vez de subir', async () => {
    const find = () => Promise.reject(new Error('sin red'));
    expect(await demoFromFiles([file('llamada.wav')], find)).toBe(false);
    expect(useDemoStore.getState().notice).not.toBeNull();
  });

  it('sin archivos no hace nada', async () => {
    expect(await demoFromFiles([])).toBe(false);
  });
});
