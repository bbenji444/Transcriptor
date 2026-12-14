/**
 * La silueta de lo que está cargando (F7, auditoría 3.6 y D12): en lugar de
 * «Cargando…» suelto, la forma de lo que va a aparecer, con un brillo que
 * pasa (quieto con «reducir movimiento»). Así la página no brinca cuando
 * llegan los datos.
 *
 * - `view`: un audio abierto (título, chips, la onda y seis renglones);
 * - `table`: cinco filas de la lista de «Audios»;
 * - `queue`: dos renglones de «En proceso».
 *
 * Para el lector de pantalla solo dice que está cargando (`aria-busy`).
 *
 * La usan `AudioView`, `AudioTable` y `QueuePanel`. No hace: no pide nada.
 */
import { AUDIO_TEXTS, COMMON_TEXTS } from '../../ui/texts';

/** Renglones de texto de la silueta de un audio. */
const VIEW_LINES = 6;
/** Filas de la silueta de la lista. */
const TABLE_ROWS = 5;
/** Columnas que se ven en la lista en cualquier pantalla (nombre, interés y estado). */
const TABLE_COLUMNS = 3;
/** Chips bajo el título del audio (estado, duración y fecha). */
const VIEW_CHIPS = 3;
/** Renglones de la silueta de la cola. */
const QUEUE_ROWS = 2;

/** Una lista de `count` posiciones, para dibujar piezas iguales. */
function times(count: number): number[] {
  return Array.from({ length: count }, (_, index) => index);
}

export function AudioSkeleton({ kind }: { kind: 'view' | 'table' | 'queue' }) {
  if (kind === 'table') {
    return (
      <div className="tr-table-wrap" aria-busy="true">
        <span className="sr-only">{COMMON_TEXTS.loading}</span>
        <table className="hud-table tr-tabla" aria-hidden="true">
          <tbody>
            {times(TABLE_ROWS).map((row) => (
              <tr key={row} className="tr-skel-fila">
                {times(TABLE_COLUMNS).map((column) => (
                  <td key={column}>
                    <span className="tr-skel tr-skel--linea" />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  if (kind === 'queue') {
    return (
      <div className="tr-skel-cola" aria-busy="true">
        <span className="sr-only">{COMMON_TEXTS.loading}</span>
        {times(QUEUE_ROWS).map((row) => (
          <div key={row} className="tr-skel-renglon" aria-hidden="true">
            <span className="tr-skel tr-skel--titulo" />
            <span className="tr-skel tr-skel--linea" />
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="tr-skel-audio" aria-busy="true">
      <span className="sr-only">{AUDIO_TEXTS.loadingAudio}</span>
      <div aria-hidden="true">
        <span className="tr-skel tr-skel--titulo" />
        <div className="tr-skel-chips">
          {times(VIEW_CHIPS).map((chip) => (
            <span key={chip} className="tr-skel tr-skel--chip" />
          ))}
        </div>
        <span className="tr-skel tr-skel--onda" />
        {times(VIEW_LINES).map((line) => (
          <span key={line} className="tr-skel tr-skel--linea" />
        ))}
      </div>
    </div>
  );
}
