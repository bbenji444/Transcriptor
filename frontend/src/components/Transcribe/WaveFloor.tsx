/**
 * El piso de cuadrícula con ola (Benji, 21/12/2026): una cuadrícula acostada
 * en perspectiva cuyas líneas horizontales son curvas senoidales completas
 * que avanzan, cada una un poco desfasada de la anterior, con puntos de luz
 * montados en algunas filas, que viajan con la onda y titilan. Cada fila
 * avanza a su paso y además se hincha y se aplana (el oleaje), para que no
 * se vea un simple recorrido de lado a lado. Antes eran tiras que subían y bajaban por separado y se
 * veían escalones; ahora cada línea es una sola curva.
 *
 * Lo usan la zona de subida (`DropZone`), la fila que se procesa
 * (`QueuePanel`) y el texto de un audio (`AudioView`). Es adorno: va oculto
 * al lector de pantalla y no recibe clics. El movimiento es de la hoja de
 * estilos (`.tr-piso`), que lo apaga con «reducir movimiento».
 */
import type { CSSProperties } from 'react';

/** El lienzo del dibujo; se estira a la caja que lo contiene. */
const WIDTH = 1200;
const HEIGHT = 600;
/** Cuántas líneas lleva la cuadrícula. */
const ROWS = 16;
const COLUMNS = 28;
/** La onda: su largo (el mismo que avanza la animación en la hoja), su alto
 *  y cada cuánto se toma un punto de la curva (más chico, más suave). */
const WAVELENGTH = 300;
const AMPLITUDE = 11;
const SAMPLE_STEP = 10;
/** Cada cuántas filas una lleva puntos de luz, y su radio. */
const SPARK_EVERY = 3;
const SPARK_RADIUS = 2.6;
/** Los puntos van donde la curva cruza su línea de base (media onda): ahí
 *  no se despegan del trazo cuando la ola crece o se aplana. */
const CREST_OFFSET = WAVELENGTH / 2;
/** Los puntos de una fila, de una onda antes del lienzo a una después. */
const CRESTS = Array.from(
  { length: Math.ceil(WIDTH / WAVELENGTH) + 2 },
  (_, crest) => CREST_OFFSET + (crest - 1) * WAVELENGTH,
);

/** Una línea senoidal, una onda más larga que el lienzo por cada lado para
 *  que al avanzar no se le vea el final. */
const WAVE_PATH = (() => {
  const points: string[] = [];
  for (let x = -WAVELENGTH; x <= WIDTH + WAVELENGTH; x += SAMPLE_STEP) {
    const y = AMPLITUDE * Math.sin((2 * Math.PI * x) / WAVELENGTH);
    points.push(`${points.length === 0 ? 'M' : 'L'}${String(x)} ${y.toFixed(1)}`);
  }
  return points.join(' ');
})();

const ROW_GAP = HEIGHT / ROWS;
const COLUMN_GAP = WIDTH / COLUMNS;

export function WaveFloor() {
  return (
    <svg
      aria-hidden="true"
      className="tr-piso"
      viewBox={`0 0 ${String(WIDTH)} ${String(HEIGHT)}`}
      preserveAspectRatio="none"
      fill="none"
    >
      {Array.from({ length: COLUMNS + 1 }, (_, column) => (
        <line key={column} x1={column * COLUMN_GAP} x2={column * COLUMN_GAP} y1={0} y2={HEIGHT} />
      ))}
      {Array.from({ length: ROWS }, (_, row) => (
        <g key={row} transform={`translate(0 ${String((row + 1) * ROW_GAP)})`}>
          {/* La curva y sus puntos avanzan juntos: así el punto no se despega
              de la línea. */}
          <g className="tr-piso-onda" style={{ '--n': row } as CSSProperties}>
            {/* El oleaje: la curva crece y se aplana; el trazo va adentro
                para que avance y se hinche a la vez. */}
            <path className="tr-piso-oleaje" d={WAVE_PATH} />
            {row % SPARK_EVERY === 0 &&
              CRESTS.map((x) => (
                <circle key={x} className="tr-piso-chispa" cx={x} cy={0} r={SPARK_RADIUS} />
              ))}
          </g>
        </g>
      ))}
    </svg>
  );
}
