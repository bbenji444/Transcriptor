/**
 * Elegir y subir audios: la revisión antes de subir (formato, tamaño,
 * duración), que se suben de uno en uno con su avance, y que cancelar o
 * fallar deja la fila como debe.
 */
import { describe, expect, it, vi } from 'vitest';

import type { Audio, AudioLimits } from '../services/audios';
import { ApiError } from '../services/http';
import { createUploadsStore } from '../store/uploads';
import { createUploadQueue, type SendAudio, stageAudios } from './uploadQueue';

const LIMITS: AudioLimits = {
  maxMb: 1,
  maxMinutes: 30,
  retentionDays: 90,
  extensions: ['opus', 'mp3'],
  engine: '',
  separatesSpeakers: null,
};

function file(name: string, size = 10): File {
  return new File([new Uint8Array(size)], name);
}

function audio(id: number): Audio {
  return {
    id,
    userId: 1,
    ownerName: 'Benjamin',
    mine: true,
    caseId: null,
    name: 'x.opus',
    mimeType: 'audio/ogg',
    sizeBytes: 10,
    durationSeconds: 5,
    status: 'queued',
    cost: 1,
    engine: '',
    language: '',
    speakers: 0,
    error: '',
    attempts: 0,
    createdAt: '2026-12-09T18:00:00Z',
    finishedAt: null,
    purgeAt: '2027-03-09T18:00:00Z',
    playable: true,
    interestLevel: null,
    interestLabel: null,
    topics: [],
    findingCount: 0,
    analysisRequested: false,
    subject: '',
    category: null,
    aiLevel: null,
    redoPending: false,
  };
}

/** Una promesa que se resuelve desde afuera. */
function deferred<T>() {
  let resolve: (value: T) => void = () => undefined;
  let reject: (error: unknown) => void = () => undefined;
  const promise = new Promise<T>((ok, fail) => {
    resolve = ok;
    reject = fail;
  });
  return { promise, resolve, reject };
}

describe('stageAudios', () => {
  it('revisa formato y tamaño antes de medir, y la duración después', async () => {
    const store = createUploadsStore();
    const measure = vi.fn((picked: File) =>
      Promise.resolve(
        picked.name === 'larga.opus' ? 31 * 60 : picked.name === 'rara.mp3' ? null : 65,
      ),
    );
    await stageAudios(
      [
        file('bien.opus'),
        file('foto.png'),
        file('enorme.mp3', 2 * 1024 * 1024),
        file('larga.opus'),
        file('rara.mp3'),
      ],
      LIMITS,
      store,
      measure,
    );
    const staged = store.getState().staged;
    expect(staged.map((item) => [item.file.name, item.durationSeconds, item.error])).toEqual([
      ['bien.opus', 65, null],
      ['foto.png', null, 'No se acepta «.png». Se aceptan: OPUS, MP3.'],
      ['enorme.mp3', null, 'Pesa más de 1 MB. Recórtalo o conviértelo a MP3 u OPUS.'],
      ['larga.opus', 31 * 60, 'Dura más de 30 minutos. Córtalo en partes.'],
      ['rara.mp3', null, null],
    ]);
    // Solo se miden los que pasaron la primera revisión.
    expect(measure).toHaveBeenCalledTimes(3);
  });
});

describe('createUploadQueue', () => {
  it('sube de uno en uno, anota el avance y recuerda lo subido', async () => {
    const store = createUploadsStore();
    const first = deferred<Audio>();
    const second = deferred<Audio>();
    const progress: ((fraction: number) => void)[] = [];
    const send = vi.fn<SendAudio>((picked, _caseId, onProgress) => {
      progress.push(onProgress);
      return picked.name === 'a.opus' ? first.promise : second.promise;
    });
    const uploaded = vi.fn();
    const queue = createUploadQueue(send, store);

    const done = queue.enqueue([file('a.opus'), file('b.opus')], 3, uploaded);
    expect(send).toHaveBeenCalledTimes(1);
    expect(send.mock.calls[0]?.[1]).toBe(3);
    expect(store.getState().uploads.map((item) => item.state)).toEqual(['uploading', 'waiting']);

    progress[0]?.(0.5);
    progress[0]?.(0.504);
    expect(store.getState().uploads[0]?.progress).toBe(0.5);

    first.resolve(audio(11));
    await vi.waitFor(() => {
      expect(send).toHaveBeenCalledTimes(2);
    });
    expect(store.getState().uploadedIds).toEqual([11]);
    second.resolve(audio(12));
    await done;

    expect(store.getState().uploads).toEqual([]);
    expect(store.getState().uploadedIds).toEqual([11, 12]);
    expect(uploaded).toHaveBeenCalledTimes(2);
  });

  it('si el servidor dice que no, se queda con su motivo', async () => {
    const store = createUploadsStore();
    const send = vi.fn<SendAudio>(() =>
      Promise.reject(new ApiError('No te alcanzan los créditos.', 'insufficient_credits')),
    );
    await createUploadQueue(send, store).enqueue([file('a.opus')], null, vi.fn());
    expect(store.getState().uploads).toMatchObject([
      { state: 'failed', error: 'No te alcanzan los créditos.' },
    ]);
  });

  it('cancelar la que sube la quita; quitar una que falló también', async () => {
    const store = createUploadsStore();
    const send = vi.fn<SendAudio>(
      (_file, _caseId, _onProgress, signal) =>
        new Promise<Audio>((_ok, fail) => {
          signal.addEventListener('abort', () => {
            fail(new DOMException('Se canceló la subida.', 'AbortError'));
          });
        }),
    );
    const queue = createUploadQueue(send, store);
    const done = queue.enqueue([file('a.opus')], null, vi.fn());
    const key = store.getState().uploads[0]?.key ?? -1;
    queue.cancel(key);
    await done;
    expect(store.getState().uploads).toEqual([]);

    store
      .getState()
      .addUploads([
        { key: 99, file: file('b.opus'), caseId: null, state: 'failed', progress: 0, error: 'x' },
      ]);
    queue.cancel(99);
    expect(store.getState().uploads).toEqual([]);
  });
});
