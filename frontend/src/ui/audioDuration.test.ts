/**
 * Medir la duración de un audio en el navegador: lo que el `<audio>`
 * reporta, lo que no sabe medir y que siempre suelta el archivo.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import { type MeasurableMedia, measureDuration, type ObjectUrls } from './audioDuration';

/** Un `<audio>` de mentira que responde cuando se le pide. */
class FakeMedia implements MeasurableMedia {
  preload = '';
  src = '';
  duration = Number.NaN;
  onloadedmetadata: ((event: Event) => unknown) | null = null;
  onerror: ((event: Event | string) => unknown) | null = null;
  removed: string[] = [];
  removeAttribute(name: string) {
    this.removed.push(name);
  }
  load(seconds: number) {
    this.duration = seconds;
    this.onloadedmetadata?.(new Event('loadedmetadata'));
  }
  fail() {
    this.onerror?.('error');
  }
}

function urls(): ObjectUrls & { revoked: string[] } {
  const revoked: string[] = [];
  return {
    revoked,
    createObjectURL: () => 'blob:local/1',
    revokeObjectURL: (url) => {
      revoked.push(url);
    },
  };
}

afterEach(() => {
  vi.useRealTimers();
});

describe('measureDuration', () => {
  it('lee la duración sin bajar el archivo entero y suelta la dirección local', async () => {
    const media = new FakeMedia();
    const local = urls();
    const measured = measureDuration(new Blob(['x']), () => media, local);
    expect(media.preload).toBe('metadata');
    expect(media.src).toBe('blob:local/1');
    media.load(65.4);
    await expect(measured).resolves.toBe(65.4);
    expect(local.revoked).toEqual(['blob:local/1']);
    expect(media.removed).toEqual(['src']);
  });

  it('un formato que no entiende responde null', async () => {
    const media = new FakeMedia();
    const measured = measureDuration(new Blob(['x']), () => media, urls());
    media.fail();
    await expect(measured).resolves.toBeNull();
  });

  it('una duración infinita o cero no cuenta', async () => {
    const media = new FakeMedia();
    const measured = measureDuration(new Blob(['x']), () => media, urls());
    media.load(Number.POSITIVE_INFINITY);
    await expect(measured).resolves.toBeNull();
  });

  it('si el navegador nunca avisa, se rinde a tiempo', async () => {
    vi.useFakeTimers();
    const local = urls();
    const measured = measureDuration(new Blob(['x']), () => new FakeMedia(), local, 1000);
    vi.advanceTimersByTime(1000);
    await expect(measured).resolves.toBeNull();
    expect(local.revoked).toEqual(['blob:local/1']);
  });
});
