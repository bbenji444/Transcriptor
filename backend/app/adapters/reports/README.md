# adapters/reports/

El reporte de una carpeta de caso o de una consulta del historial ([ADR-0005](../../../../docs/adr/0005-reportes-de-casos.md)), en PDF o en un solo archivo HTML interactivo. Lo que va en el reporte lo decide `GenerateReports` (`app/application/use_cases/reports.py`); aquí solo se dibuja. Nació del reporte del monitor (su ADR-0018); desde el 02/12/2026 el PDF tiene diseño propio: hoja carta con banda azul marino, una hoja por número con la ubicación de la antena, la red, el dispositivo, el QR, los mapas y el equipo, y sus «Consultas». Del ejemplo de Benji se tomó el formato; los rótulos son los de la pantalla (`frontend/src/ui/texts.ts`) y los del HTML.

| Archivo | Qué hace |
| --- | --- |
| `automatic_report.py` | `GeneratedAutomaticReport`: el PDF que se adjunta al correo de cada corrida automática («Enviar reporte a»), con este mismo `GenerateReports`: el de la carpeta si la búsqueda es seguimiento de una, si no el de la consulta. |
| `render.py` | `ReportRenderer`: llena las plantillas y devuelve el PDF (WeasyPrint, solo lee `file:` y `data:`) o el HTML interactivo. |
| `view.py` | El color (la paleta mate de los números, copia de `LANE_COLORS` del frontend, por orden de alta: `lane_color`), la letra y la etiqueta de cada consulta («A3»), y el subtítulo con el periodo y el radio de coincidencia. |
| `labels.py` | Textos y fechas en español: compañía, estado, distancia, velocidad, lapso, radio («500 m»), periodo («Del 01/12/2026 al 04/12/2026», «Todo el historial»), coordenadas y número con espacios. |
| `carrier_logos.py`, `logos/` | Los logos de Telcel y Altán como `data:image/svg+xml` para los dos reportes, y el de Oráculo para el encabezado del HTML (ver abajo). |
| `sheet.py` | La hoja de cada número en el PDF: renglones de «Ubicación de la antena», «Red» y «Dispositivo» (rótulos propios del PDF, con las palabras de la pantalla), el QR al enlace de Google Maps (con `segno`), sus dos mapas y la ficha del equipo. |
| `coincidences.py` | «Coincidencias» (`coincidence_rows`: la regla de `app/domain/coincidences.py`, con el radio que se eligió al pedir el reporte —500 m si no se elige otro, de 100 a 5000— y 30 min, con la etiqueta, compañía, hora y lugar de cada consulta, para el PDF y el HTML) y «Antenas compartidas» (`shared_sites`: las antenas donde salieron dos o más números y la menor diferencia de tiempo entre ellos). |
| `track_map.py` | Los mapas claros del PDF en SVG, dibujados en Python (sin PostGIS) sobre las calles con un velo blanco: el trayecto de todos (`track_svg`), la última ubicación con una antena y su radio de 1 km en rojo (`location_svg`, desde el 08/12/2026; antes una gota con el radio de la compañía), las otras ubicaciones de un número (`route_svg`) y el mapa de calor (`heat_svg`). Sin mapa base, un plano gris con cuadrícula. |
| `street_svg.py` | Las calles de esos mapas: lee las teselas vectoriales del mapa base y las dibuja como trazos SVG con los colores claros del globo (agua, parques, calles por jerarquía, nombres de colonias y calles con halo, sin encimarse entre sí ni con la escala, el norte, el crédito o la leyenda). Sin edificios. |
| `map_text.py` | Las letras de los mapas del PDF: Orbitron (400 en calles, colonias, escala, crédito y leyenda; 700 en las marcas A1/B1, los lugares del calor y la «N») y `text_width`, el ancho real de un texto leído de los WOFF2 de `fonts/` con fontTools (llega con WeasyPrint), para acomodar los nombres y medir las marcas. |
| `pmtiles_file.py` | Lector mínimo de PMTiles v3: encabezado, metadatos y los bytes de una tesela `z/x/y` del `basemap_mexico.pmtiles`. Sin librerías nuevas. |
| `vector_tile.py` | Lector mínimo de Mapbox Vector Tile 2.1: capas, propiedades y geometrías de una tesela, y los nombres que trae. |
| `basemap.py` | `Basemap`: el mapa base propio en disco (`REPORT_BASEMAP_DIR`): teselas (con memoria), letras e íconos, el estilo del globo (`basemap_style`), el crédito y el paso de grados a teselas. Si la carpeta no existe, `Basemap.open` devuelve `None` y los reportes salen sin calles. |
| `geo_counts.py` | «¿Dónde se registraron más geos?» (Benji, 04/12/2026; antes `dwell.py`, que pesaba el tiempo): cada consulta con coordenadas es una geo; los sitios con cuántas geos, la primera y la última; y la fórmula del calor (`heat_weight`: las geos del sitio entre las del más caliente del reporte; `heat_legend`: «1 geo» … el tope; la rampa mate `HEAT_RAMP`, intensidad y radio por zoom) que comparten el PDF, el HTML y «Casos» (ADR-0005, punto 9). |
| `cover.py` | La red de nodos de la portada del monitor. Desde el rediseño del 02/12/2026 el PDF ya no la usa (sigue aquí hasta que se apruebe borrarla). |
| `interactive.py` | Los datos del HTML en JSON escapado, MapLibre como script normal, su worker como script clásico (`classic_worker`) y las fuentes en `data:`. |
| `embedded_tiles.py` | Las calles del HTML sin internet: recorta del mapa base las teselas de la zona (contexto y detalle alrededor de cada sitio hasta el zoom 14, con tope de 300 teselas y 3.2 MB de gzip), con solo las letras que piden sus nombres y los íconos oscuros, y las mete en el JSON. |
| `templates/basemap-style.json` | Las capas y colores del globo (variantes oscura y clara, nombres en español) ya resueltos. Lo genera `scripts/dev/estilo_mapa_reporte.mjs` desde `@protomaps/basemaps` del frontend; se vuelve a generar cuando esa versión cambie. |
| `templates/report.css` | Del monitor, sin cambios: A4, portada, encabezado y pie. Desde el 02/12/2026 el PDF ya no lo usa. |
| `templates/case-report.css`, `case_report.html.j2` | Todo el PDF: hoja carta, banda azul marino con el número en cada hoja, pie con expediente y página, resumen del caso, hoja y «Consultas» por número, mapa de calor, coincidencias, búsquedas automáticas y «Cómo leer este reporte». Todo el texto en Orbitron (400 y 700), como la pantalla, con el logo de Oráculo junto a «ORÁCULO · LOCALIZADOR»; azul marino con el cian de Oráculo como acento discreto, esquinas rectas y tablas con zebra tenue (03/12/2026). |
| `templates/interactive.*` | La página interactiva con el estilo y los mandos del trayecto de «Casos»: chips por número, escena con el panel de datos vertical arriba a la izquierda (como `TrajectoryHud`: número, parada con su compañía, hora, lugar y recorrido, sin velocidad; se pliega y la cámara encuadra en lo que no tapa), cámara que sigue, línea de tiempo por número, modo «Mapa de calor», detalle, lugares, gráfica de velocidad, tabla con filtros (selector del sistema, fechas por día) y equipos. Todo el texto entra con `textContent`. |
| `vendor/` | MapLibre GL 6.14.0 (BSD-3) sin cambios, con su manifiesto. |
| `fonts/` | Del monitor, sin cambios: Noto Sans, Barlow y Orbitron (OFL) con su manifiesto. Más `roboto-400.woff2` y `roboto-500.woff2`, copiadas de `frontend/src/assets/fonts/` (las mismas de la interfaz). El PDF usa Orbitron 400 y 700 en todo el texto, también en las etiquetas de los mapas (desde el 03/12/2026), y Noto Sans de respaldo (·, «, », ©); Roboto solo la usa el HTML y Barlow ya no la usa nadie. |

Fuentes Roboto del HTML (el PDF ya no las usa). No son del monitor; por eso no van en el manifiesto de `fonts/`:

| Archivo | SHA-256 | Licencia |
| --- | --- | --- |
| `roboto-400.woff2` | `425c0713a8176f92273d378599c7eac57de7fafabd4bd0ed457b70eb8f80d371` | VERIFICAR: la misma copia de la interfaz (OSINT Oráculo, 26/10/2026); Roboto se publica con Apache 2.0 u OFL según la versión. |
| `roboto-500.woff2` | `5bcc3aa180e7f26f643cd5b2621cd7c2de193d0661d913a94afd3d4881a7a34b` | VERIFICAR: igual que la anterior. |

Logos de las compañías (Benji, 03/12/2026: los mismos de la interfaz también en los reportes). Copia exacta de `frontend/src/assets/operators/` en el commit `1532b53` (allí está su origen y cómo se vectorizaron); `test_report_carrier_logos.py` revisa las huellas:

| Archivo | SHA-256 | Tamaño |
| --- | --- | --- |
| `logos/telcel.svg` | `4f41db97ed1c40dfd3dbf6034854465dda729c502e3e8a3d0d5784c471f3f6d6` | 1614 bytes (palabra en blanco) |
| `logos/altan.svg` | `7f4a71f886d66ea44b3a0912867943abe601bc4b70a08a90220ce3d2196c9167` | 3131 bytes (rojo `#c01d25`) |
| `logos/oraculo-icon.svg` | `2a412dba3c1f9e9ba326d356b5bec393cd999bce6a85e7783f7a74e8d5cd7f72` | 1655 bytes: el logo de Oráculo core, copia de `frontend/src/assets/brand/` (allí dice su origen). Va en el sello del encabezado del HTML, en su círculo como `.oraculo-icon-box` del sistema, y desde el 03/12/2026 en la banda azul marino de cada hoja del PDF, a la izquierda del número (fondo de la caja `@top-left`, 14 pt, vectorial). |

Van en la misma pastilla de `frontend/src/styles/operadores.css`: Telcel en blanco sobre azul `#0a4a9c`, Altán en rojo sobre `#f5f8fc`, anillo gris, 1.1 em de alto (no agranda el renglón).

- **PDF:** resumen («Compañías»), tabla «Números del caso», junto a la palomita de cada hoja y cada fila de sus «Consultas». WeasyPrint dibuja el SVG como vector. El nombre va encima en texto transparente: se busca, se selecciona y se copia (el `alt` de una imagen y el texto con `display: none` no quedan en el PDF; lo comprobamos con `pdftotext`). La oración de «Cómo leer este reporte» se queda escrita.
- **HTML:** columna «Compañía» de la tabla, «Compañía» del detalle y el chip de la parada en la escena. Los logos van en el JSON (`carrierLogos`) y el script solo acepta un SVG en `data:`; la CSP ya tenía `img-src data: blob:` y no se tocó. El nombre va en un texto oculto a la vista (`.solo-lector`) para el lector de pantalla, Ctrl+F y copiar; la imagen lleva `alt=""` para no decirlo dos veces. La ventanita del mapa y el filtro «Compañía» siguen en texto.

Las calles salen del mapa base propio (el mismo del globo, `REPORT_BASEMAP_DIR`); al armar un reporte no se baja nada de internet. El mapa del HTML es **mixto** (ADR-0005, punto 7):

- **sin internet** se ve el recorte que lleva dentro, con el estilo, las letras y los íconos del globo de noche;
- **con internet**, debajo va la capa en vivo de OpenFreeMap (`REPORT_LIVE_TILES_URL`), que rellena lo que queda fuera del recorte. La CSP de la página solo deja conectarse a ese origen. Si la red falla, se queda lo embebido sin aviso. Con la variable vacía, el HTML no se conecta a nadie.

Sin mapa base ni capa en vivo, el HTML trae el fondo oscuro con los puntos, la ruta y el calor, y el PDF el plano gris.

Para ver cómo queda con datos de prueba (todas usan un mapa base falso que arma `tests/unit/fake_basemap.py`, nunca el archivo real):

- `test_report_render.py` genera un PDF y un HTML y revisa la Ñ, los acentos, el escape del JSON, la CSP sin internet y con la capa en vivo, y que el HTML no pase de 8 MB en el peor caso;
- `test_report_pdf_layout.py` revisa la estructura del PDF (hojas por número, consultas, número sin coordenadas, coincidencias, caso vacío), que use los rótulos del sistema y no los del ejemplo y las calles en sus mapas;
- `test_report_coincidences.py` revisa las «Coincidencias» (500 m de fábrica u otro radio, y 30 min) en el PDF y en el JSON y el panel del HTML, y «Sin coincidencias» cuando no hay;
- `test_report_geo_counts.py` revisa el calor por geos: los sitios y sus cuentas, el peso contra el sitio más caliente, la leyenda («1 geo» … el tope), la rampa mate y los textos del PDF y del HTML;
- `test_report_carrier_logos.py` revisa los logos: huellas, dónde salen en el PDF, que el nombre siga siendo texto del PDF, el JSON del HTML y su CSP;
- `test_report_embedded_tiles.py` revisa qué teselas, letras e íconos entran en el HTML y los topes;
- `test_report_pmtiles.py`, `test_report_vector_tile.py`, `test_report_basemap.py` y `test_report_street_svg.py` revisan los lectores, el mapa base y el dibujo de las calles del PDF.
- `test_report_map_text.py` revisa el ancho de las letras de los mapas (Orbitron, con Noto Sans para las que no trae); `test_report_pdf_layout.py` comprueba que los cuatro mapas van en Orbitron, que las marcas caben en su recuadro y que el PDF ya no incrusta Roboto.
