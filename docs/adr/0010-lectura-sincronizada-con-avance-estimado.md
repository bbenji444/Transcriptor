# ADR-0010: Lectura sincronizada con avance estimado por palabra

- **Estado:** aceptado por Benji en el chat (19/12/2026: «Usa tus recomendaciones» y «Sí, apruebo» al plan).
- **Fase:** F8.

## Contexto

Benji pidió leer la transcripción mientras suena el audio como se lee la letra de una canción: el enunciado que se dice resaltado y al centro, los anteriores atenuados, las palabras avanzando una por una si los tiempos lo permiten, un clic para saltar, y que la lista deje de seguir al audio cuando la persona la mueve, con un botón para volver.

Antes de este cambio ya había una parte: el renglón que suena se marcaba, una línea avanzaba debajo de él, la lista lo seguía (a un tercio de la caja) y un clic en un renglón saltaba el audio. Si la persona movía la lista, el seguimiento se pausaba 4 segundos y regresaba solo, sin avisar.

Lo que limita: **la transcripción solo guarda cuándo empieza y cuándo termina cada renglón**, no cada palabra. Tener tiempos por palabra pediría volver a transcribir todos los audios con un servicio de pago, y perdería las correcciones y las uniones hechas a mano.

## Decisión

1. **Avance estimado, sin volver a transcribir.** El tiempo de un renglón se reparte entre sus palabras en la pantalla (`frontend/src/ui/wordTiming.ts`): cada palabra pesa sus letras más 1 (el corte entre palabras), más 2 si termina en coma, punto y coma o dos puntos, y más 4 si termina en punto, pregunta, exclamación o puntos suspensivos. La palabra que se está diciendo cuenta como dicha desde que empieza. No se guarda nada en la base ni cambia la API.
2. **Es una aproximación y se ve como tal.** Las palabras por decir van a media luz y las dichas a luz completa, con un cambio suave: acompaña la lectura, no señala un instante. Para ir al momento exacto está el reproductor, no la palabra encendida.
3. **Modo lectura solo mientras suena, sin interruptor.** Al reproducir, el renglón de la lectura queda al centro, con la letra un poco más grande y quién habla siempre a la vista (aunque siga hablando el mismo); los ya dichos se atenúan y los que vienen quedan a media luz. En pausa el texto se ve como siempre. Mientras se corrige un renglón, se busca o se filtra no hay modo lectura: ahí la persona trabaja el texto.
4. **En un silencio la lectura no se apaga.** El renglón de la lectura es el último que ya empezó (`segmentStarted`), aunque haya terminado; la marca de «suena» (`aria-current`, `segmentAt`) sigue apagándose a los 1.5 s, como antes.
5. **El seguimiento se suelta del todo y se retoma a propósito.** Mover la lista con la rueda, el dedo, la barra o el teclado lo suelta; ya no regresa solo. Lo retoman el botón «Volver a seguir» (sale mientras suena y está suelto), saltar a un renglón y volver a reproducir.
6. **Sin movimiento si el sistema lo pide.** Con «reducir movimiento», el centrado es inmediato y no hay transiciones.

## Alternativas consideradas

- **Volver a transcribir con tiempos por palabra.** Exacto, pero cuesta dinero por cada audio, pierde correcciones y uniones, y el modo híbrido de hoy toma los tiempos del servicio que separa hablantes, que no los da por palabra. Descartada (regla de Benji: no gastar OpenAI sin su OK).
- **Alinear el texto con el audio en el servidor (alineación forzada).** Exacto y sin costo por uso, pero pide un modelo acústico más en la máquina y una dependencia nueva. Queda como mejora posible si el avance estimado no alcanza.
- **Solo resaltar el renglón, sin palabras.** Es lo que ya había; no da la sensación de avance que se pidió.
- **Un interruptor «Modo lectura».** Un control más para algo que solo aplica mientras suena. Descartada; si estorba, se agrega después.
- **Resaltar con la API de resaltado de CSS** (como la búsqueda). No redibuja, pero no permite el cambio suave ni se puede probar en las pruebas de pantalla. Descartada.

## Consecuencias

- La palabra encendida puede ir medio segundo adelante o atrás, sobre todo en renglones largos o con pausas en medio. Un renglón unido a mano (ADR-0009) reparte el tiempo de los dos juntos, sin saber dónde estaba el corte.
- El texto del renglón de la lectura se dibuja con una caja por palabra; los hallazgos y las palabras dudosas conservan su marca y copiar el texto da lo mismo. Solo ese renglón se redibuja mientras suena.
- Quien usaba la pausa de 4 segundos ahora tiene que tocar «Volver a seguir» (o un renglón) para que la lista regrese.
- Los atenuados usan `:has()` de CSS; en un navegador sin él, el renglón de la lectura se resalta igual y los demás no se atenúan.
- Solo cambia la pantalla: sin migración, sin cambios en la API ni en los reportes PDF y HTML.
