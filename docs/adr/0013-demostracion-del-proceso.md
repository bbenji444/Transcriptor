# ADR-0013: Demostración del proceso sin volver a procesar

- **Estado:** Aceptado
- **Fecha:** 20/12/2026
- **Fase:** F8

## Contexto

Benji quiere enseñarle a su jefe el recorrido completo de un audio (se sube, se transcribe, se separan las voces, se analiza y se abre el resultado) sin gastar: a la cuenta del servicio de transcripción le queda muy poco saldo, y cada audio real que se sube cuesta. Los audios ya procesados tienen todo lo que hace falta para mostrar el final; lo que falta es volver a ver el camino.

## Decisión

1. **«Repetir el proceso»**, en «Más acciones» de un audio listo. Lleva a «Transcribir» y ahí una fila vuelve a recorrer los pasos con ese audio: la subida con su barra, la espera, el radar por las tres etapas y «listo»; al terminar se abre el resultado de verdad, con sus entradas.
2. **Es solo pantalla.** No pide nada al servidor, no vuelve a transcribir ni a analizar, no cobra créditos y no cambia el audio. El guion (`ui/demo.ts`) son tiempos fijos, unos 21 segundos; `store/demo.ts` guarda cuál audio y desde cuándo, en la memoria de la pestaña.
3. **Usa las mismas piezas que una fila de verdad** (los pasos, el radar, el renglón de estado), para que lo que se enseña sea lo que el analista verá.
4. **Lleva la etiqueta «Demostración»** y un botón para detenerla. Mientras dura, la fila de verdad de ese audio se quita de la lista para no verlo dos veces.
5. **Solo superusuarios.** Es una herramienta para presentar; a un analista no le sirve y lo confundiría.

### Desde «Transcribir» (21/12/2026)

Benji quiere mostrar el recorrido completo, desde que suelta el audio. En «Transcribir», los superusuarios tienen el interruptor **«Modo demostración»** (apagado al entrar). Encendido, lo que se suelta **no se sube**: se busca por su nombre entre los audios ya listos y, si está, ese audio recorre los pasos en pantalla y al final se abre. Si no hay un audio listo con ese nombre, se avisa y tampoco se sube. Solo hace lecturas; no cobra créditos ni llama a ningún servicio.

## Alternativas consideradas

- **Subir un audio real en la presentación.** Es lo más fiel, pero cuesta y depende de la red y del servicio en ese momento. Sigue siendo posible; la demostración es para no depender de eso.
- **Poner los motores de prueba** (`TRANSCRIBER=fixture`) y subir un audio sintético. No gasta, pero el resultado es un texto inventado y hay que tocar `.env` y reiniciar antes y después.
- **Sin etiqueta «Demostración».** Se vería idéntico a un proceso real, pero quien lo vea podría creer que el audio se procesó otra vez. Se dejó la etiqueta; quitarla es una línea si Benji lo decide.
- **Volver a poner el audio en la cola del servidor con un modo «simulado».** Tocaría el trabajador, la base y la bitácora por algo que solo es para mostrar. Descartada.

## Consecuencias

- Los tiempos del guion no son los reales: un audio de verdad tarda según lo que dure.
- Al recargar la página la demostración se acaba (vive en memoria).
- No queda nada en la bitácora ni en los créditos, porque no pasó nada en el servidor.
