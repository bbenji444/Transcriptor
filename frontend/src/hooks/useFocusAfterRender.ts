/**
 * Llevar el foco a otro lugar después del siguiente dibujo (F7, accesibilidad).
 *
 * `Modal` (copia del localizador, no se toca) no devuelve el foco al
 * cerrarse, y a veces el botón que abrió la ventana ya no existe cuando se
 * cierra (la clave ya se agregó, el audio ya se está volviendo a
 * transcribir): quien usa el teclado quedaba en `<body>`, al inicio de la
 * página. Quien cierra la ventana pide aquí a dónde va el foco: una lista de
 * ids en orden de preferencia, y se enfoca el primero que ya esté dibujado.
 *
 * Lo usan `CodeSuggestionsBlock` y `AudioView`. No hace: no recuerda el foco
 * anterior ni lo encierra en la ventana (eso es de `Modal`).
 */
import { useCallback, useEffect, useState } from 'react';

/**
 * @returns Una función que recibe los ids candidatos; el foco se mueve
 *   cuando React termina de dibujar (así ya existe lo que apareció al cerrar).
 */
export function useFocusAfterRender(): (ids: readonly string[]) => void {
  // Cada pedido es un arreglo nuevo: el efecto corre una vez por pedido.
  const [request, setRequest] = useState<readonly string[] | null>(null);
  useEffect(() => {
    if (request === null) return;
    for (const id of request) {
      const target = document.getElementById(id);
      if (target) {
        target.focus();
        return;
      }
    }
  }, [request]);
  return useCallback((ids: readonly string[]) => {
    setRequest([...ids]);
  }, []);
}
