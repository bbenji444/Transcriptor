# adapters/reports/

El reporte de un audio o de una carpeta, en PDF o en un solo archivo HTML ([ADR-0006](../../../../docs/adr/0006-reportes-de-audios-y-carpetas.md)). Lo que va en el reporte lo decide `GenerateReports` (`app/application/use_cases/reports.py`); aquí solo se dibuja. Viene del reporte de «Casos» del localizador (hoja carta con banda azul marino, WeasyPrint, HTML sin internet), con lo de la pantalla «Transcribir»: nivel de interés, temas, resumen, hallazgos y transcripción por hablante con las palabras resaltadas.

| Archivo | Qué hace |
| --- | --- |
| `render.py` | `ReportRenderer`: llena las plantillas y devuelve el PDF (WeasyPrint, solo lee `file:` y `data:`) o el HTML de un solo archivo (letras en `data:`, script en línea con su huella en la política de contenido). |
| `view.py` | Lo que necesitan las plantillas de cada audio: renglones con sus pedazos resaltados, hallazgos con minuto y hablante, temas ordenados, el color del nivel y el medidor (`gauge_svg`); la paleta de los temas en pantalla y en papel (`PALETTE`) y los temas de la carpeta (`case_topics`). |
| `labels.py` | Textos y fechas en español, con las palabras de la pantalla (`frontend/src/ui/texts.ts`): estado, nivel de interés («Alto · 82»), minuto («01:05»), hablante («Hablante A»), idioma, motor, tamaño y fecha en la Ciudad de México. |
| `templates/audio_report.html.j2`, `audio-report.css` | El PDF: portada de la carpeta (cifras, temas y tabla de audios), una hoja por audio con su nivel, temas, resumen, hallazgos y transcripción, y «Cómo leer este reporte». Parte de `case-report.css`; Orbitron en títulos y cifras, Roboto en el texto corrido. |
| `templates/web_report.html.j2`, `web-report.css`, `web-report.js` | El HTML con el estilo HUD de la pantalla: búsqueda en el texto, botones por tema y hallazgos que saltan al renglón. Todo lo de la persona entra escapado; el script solo marca y esconde lo que ya está en la página. |
| `logos/oraculo-icon.svg` | El sello de Oráculo del encabezado (del localizador, sin cambios). |
| `fonts/` | Del localizador, sin cambios: Orbitron y Roboto (las de la pantalla), Noto Sans de respaldo (·, «, ») y Barlow (ya no la usa nadie). |
| `templates/report.css`, `templates/case-report.css`, `cover.py` | Del localizador, sin cambios (ADR-0001). El reporte ya no los usa: `audio-report.css` partió de `case-report.css`. |

No hace: no decide quién ve qué (RLS y `GenerateReports`), no guarda el reporte ni escribe en la bitácora (`adapters/persistence/reports_repository.py`).
