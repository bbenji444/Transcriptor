/**
 * La demostración desde «Transcribir» (ADR-0013): con el modo demostración
 * encendido, soltar un archivo no lo sube. Se busca por su nombre entre los
 * audios ya listos y, si está, ese audio vuelve a recorrer los pasos en
 * pantalla.
 *
 * Lo usa `TranscribePage`. No hace: no sube nada, no procesa y no cobra
 * créditos; si el archivo no corresponde a un audio listo, avisa y tampoco
 * lo sube.
 */
import { type Audio, listAudios } from '../services/audios';
import { useDemoStore } from '../store/demo';
import { useUploadsStore } from '../store/uploads';
import { TRANSCRIBE_TEXTS } from '../ui/texts';

/** Cómo se busca un audio por nombre (las pruebas dan uno de mentira). */
export type FindAudio = (name: string) => Promise<Audio | null>;

/** El audio listo con ese nombre exacto, el más nuevo, o `null`. */
async function findDoneByName(name: string): Promise<Audio | null> {
  const page = await listAudios({ status: null, caseId: null, mine: false, q: name }, null);
  return page.items.find((audio) => audio.name === name && audio.status === 'done') ?? null;
}

/**
 * Arranca la demostración con el primer archivo soltado.
 *
 * @param files Lo que se soltó o eligió (solo se usa el primero).
 * @param find Cómo buscar el audio por nombre.
 * @returns Si arrancó.
 */
export async function demoFromFiles(
  files: readonly File[],
  find: FindAudio = findDoneByName,
): Promise<boolean> {
  const file = files[0];
  if (!file) return false;
  const demo = useDemoStore.getState();
  demo.setNotice(null);
  let audio: Audio | null;
  try {
    audio = await find(file.name);
  } catch {
    audio = null;
  }
  if (!audio) {
    demo.setNotice(TRANSCRIBE_TEXTS.demoNoMatch(file.name));
    return false;
  }
  // Se ve con el resultado cerrado hasta que termine.
  useUploadsStore.getState().select(null);
  demo.start(audio);
  return true;
}
