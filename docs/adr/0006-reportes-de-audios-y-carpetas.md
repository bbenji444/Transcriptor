# ADR-0006: Reportes de audios y carpetas

- **Estado:** aceptado en ausencia de Benji (09/12/2026); se puede cambiar cuando lo revise.
- **Fase:** F5.

## Contexto

La especificación (§13, F5) pide el reporte en PDF y en HTML «con el diseño de la pantalla»: el criterio de aceptación es que se vea igual que «Transcribir». El localizador ya tiene un reporte de «Casos» en PDF (hoja carta, banda azul marino, WeasyPrint) y uno HTML de un solo archivo; de ahí se copiaron en la F0 las letras, el sello y `case-report.css` (ADR-0001). Lo que el localizador dibuja son números con trayecto y mapas; aquí son audios con su texto, temas y hallazgos.

El reporte lleva el texto de una investigación: no debe quedarse en ningún lado sin que alguien lo pida, ni pedir nada a internet al abrirse.

## Decisión

1. **Dos rutas:** `GET /audios/{id}/report?format=pdf|html` (un audio que quien pide ve y que ya tiene texto; si no, 409 `audio_not_ready`) y `GET /cases/{id}/report?format=pdf|html` (una carpeta que quien pide ve, con sus audios en el orden en que se subieron). La regla de quién ve qué es la misma de la pantalla (RLS).
2. **Se arma cada vez que se pide.** No se guarda en disco ni en la base; baja con `Cache-Control: no-store` y un nombre neutro, sin datos del caso: `transcriptor-audio-12-20261209.pdf`, `transcriptor-carpeta-3-20261209.html`.
3. **Cada reporte queda en la bitácora** (`report.audio_generated`, `report.case_generated`) con el formato, el nombre del audio o de la carpeta y, en las carpetas, cuántos audios llevó. En «Bitácora» caen en el grupo «Reportes».
4. **PDF con WeasyPrint**, como el localizador: hoja carta, banda azul marino con el nombre en cada hoja, pie con quién lo generó, «Confidencial» y la página. WeasyPrint solo lee `file:` y `data:` (no sale a la red). Lleva lo mismo que la pantalla: nivel de interés con su medidor, temas, resumen (con aviso si lo hizo una IA), hallazgos y la transcripción por hablante con las palabras resaltadas en el color de su tema, más oscuro para papel.
5. **HTML de un solo archivo** con el estilo HUD de la pantalla: las letras van dentro (`data:`), el script va en línea y la política de contenido (`default-src 'none'`) solo deja correr ese script, por su huella SHA-256. Tiene búsqueda en el texto, botones para apagar el resaltado de un tema y hallazgos que saltan al renglón.
6. **Letras:** Orbitron para títulos, rótulos, tiempos y cifras; Roboto para el texto corrido (transcripción, resumen, significados), igual que en «Transcribir». En esto se separa del PDF del localizador, que va todo en Orbitron: una transcripción larga en Orbitron se lee mal.
7. **Tope de 100 audios** por reporte de carpeta (`MAX_CASE_REPORT_AUDIOS`): si la carpeta tiene más, la portada lo dice («El reporte trae los primeros 100 de N audios»). En la carpeta solo se dibujan los audios que ya tienen texto; los demás salen en la tabla con su estado.
8. **Lo que escribió una persona** (nombres, notas, texto) entra escapado por Jinja; el SVG del medidor se arma en Python con números, nunca con texto de la persona.

## Alternativas consideradas

- **Guardar el reporte al generarlo** (para bajarlo otra vez sin volver a armarlo): más rápido la segunda vez, pero deja copias del texto en disco que hay que cifrar y borrar a los 90 días. Armar un PDF de una llamada corta tarda menos de un segundo.
- **Imprimir la pantalla desde el navegador:** cero código en el backend, pero el resultado depende del navegador, no lleva pie ni bitácora y el HTML no se podría abrir sin la API.
- **HTML con el script en un archivo aparte:** más fácil de mantener, pero son dos archivos que el analista tiene que mover juntos.

## Consecuencias

- WeasyPrint corre en un hilo aparte (`asyncio.to_thread`) para no detener la API mientras dibuja.
- WeasyPrint no conoce `box-shadow`, `color-mix()` ni flex en las cajas del margen: `audio-report.css` usa tablas y colores ya resueltos.
- Si cambian los colores o textos de la pantalla, hay que cambiar también `adapters/reports/` (`CLAUDE.md` §7.1: «Lo demás que usa lo mismo»).
- `report.css`, `case-report.css` y `cover.py` siguen copiados sin cambios (ADR-0001) aunque el reporte ya no los usa: `audio-report.css` partió de `case-report.css`.
