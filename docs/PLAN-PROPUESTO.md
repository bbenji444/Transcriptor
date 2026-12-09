# Plan propuesto — módulo `transcriptor` de Oráculo

- **Estado:** aprobado por Benji con la maqueta (09/12/2026: «apruebo la maqueta, trae casos y créditos, arranca la F0»). Lo vigente está en `docs/ESPECIFICACION.md`; este plan queda como registro.
- **Respondido por Benji (09/12/2026):** sí a la prueba de motores (F2), retención de audios de 90 días, slug `transcriptor`, diseño nuevo sin globo ni estrellas (maqueta en `docs/maqueta/maqueta.html`).
- **Gemelo de:** `../localizador` (mismo stack, misma pantalla, mismo acceso). Sin globo ni mapa.

---

## 1. Qué hace

1. El analista sube un audio (llamada o nota de voz, hasta ~30 min).
2. El módulo lo transcribe, separando quién habla («Hablante A / B»).
3. Lo analiza: marca los temas de interés y explica por qué.
4. La pantalla muestra el audio con su texto sincronizado, las palabras detectadas resaltadas y un resumen. Se puede bajar el reporte en PDF o HTML.

**Temas de inicio:** narcotráfico · extorsión y secuestro · homicidio y armas · lavado y fraude.
**Diccionario editable:** Benji (y quien él autorice) agrega temas, palabras, frases y **claves** con su significado («el pollo» = cocaína). Las claves se buscan en el texto y, si el motor lo permite, se le pasan para que las escriba bien.

**Usuarios:** varios analistas, con llaves por persona, igual que el localizador.

---

## 2. Decisión que falta: motor y tamaño de la VM nueva

La VM nueva se dimensiona según el motor. Lo que medí hoy:

- **VM 111:** 4 núcleos, 7 GB, sin tarjeta de video. Sirve de referencia para la VM nueva.
- **Tu PC:** GTX 1650 (4 GB), i9, 32 GB. Sirve para desarrollar y para la prueba de motores.

| | **A. Nube (recomendada)** | **B. Todo local** |
|---|---|---|
| Transcripción | AssemblyAI (≈ 0.15 USD por hora de audio) | Whisper large-v3-turbo en la VM |
| Resumen | Claude, menos de 1 centavo de dólar por llamada | Modelo chico local (Ollama, ~8B) |
| Palabras clave | Local, siempre | Local, siempre |
| VM nueva | **2 núcleos, 4 GB, 40 GB** | **8 núcleos, 16 GB, 60 GB** |
| Llamada de 10 min | ~30 s | ~5–10 min (estimado; se mide) |
| Calidad en español MX | Alta, con hablantes separados | Buena; peor con acentos y ruido; resúmenes más pobres |
| Costo | Por uso (60 h de audio ≈ 9 USD) | Gratis por uso; consume el Proxmox |
| ¿Sale de tu red? | Sí: el audio y el texto | No |

- **Si el Proxmox tiene una tarjeta de video libre**, la opción B mejora mucho. Hay que preguntarlo.
- **Las dos opciones quedan detrás de un "enchufe" (puerto):** cambiar de motor es cambiar una línea del `.env`, no reescribir.

**Recomendación:** no elegir a ciegas. La F2 es una **prueba de motores**:

- 5–10 audios no sensibles;
- AssemblyAI, ElevenLabs Scribe (≈ 0.20 USD/h) y Whisper en tu PC;
- tabla lado a lado: errores, tiempo y costo.

Tú eliges con los resultados y queda en un ADR. Cuesta centavos.

---

## 3. Estructura (gemela del localizador)

```
transcriptor/                 repo git propio (main, develop, feat/f<N>-…)
├── CLAUDE.md                 reglas (copiadas del localizador, adaptadas)
├── CHANGELOG.md              Keep a Changelog, en español
├── README.md
├── Makefile                  bootstrap, up, down, status, logs, test, lint, format,
│                             migrate, db-shell, db-dump, frontend-build,
│                             verificar-copia, comparar-motores
├── docs/
│   ├── ESPECIFICACION.md
│   ├── piezas-del-localizador.md   inventario de copias con huella SHA-256
│   ├── gateway-oraculo.md          entrega para el programador del core (F6)
│   └── adr/
├── backend/                  FastAPI hexagonal, Python 3.12
│   ├── app/domain/           audio, transcripción, tema, palabra clave, hallazgo
│   ├── app/application/ports/      transcriber, summarizer, audio_storage, …
│   ├── app/application/use_cases/  subir, transcribir, analizar, diccionario
│   ├── app/adapters/transcription/ assemblyai, elevenlabs, whisper_local, fixture
│   ├── app/adapters/analysis/      keywords (local), claude, ollama
│   ├── app/adapters/storage/       audios cifrados en disco (secret_box del localizador)
│   ├── app/adapters/persistence/   SQLAlchemy + RLS
│   ├── app/adapters/reports/       copia de localizador/backend/app/adapters/reports
│   ├── app/api/v1/
│   ├── alembic/
│   └── tests/                fixtures con audios sintéticos, nunca reales
├── frontend/                 React + TanStack Query + Zustand + vitest
│   └── src/
│       ├── components/ui/    HudButton, HudPanel, HudChip, HudDock… (copiados)
│       ├── components/Access, Auth   (copiados)
│       ├── components/Upload, Transcript, Dictionary, Reports   (nuevos)
│       ├── styles/           hud.css, index.css, casos.css, colores3d.css (copiados)
│       └── ui/texts.ts       frases nuevas, todas juntas
├── nginx/
└── scripts/
```

**Puertos propios** (para no chocar con el monitor ni el localizador):

| Servicio | Puerto |
|---|---|
| PostgreSQL | 5434 |
| Redis | 6381 |
| API | 8002 |
| nginx | 8082 |
| Vite | 5175 |

---

## 4. Datos (PostgreSQL con RLS)

| Tabla | Qué guarda |
|---|---|
| `users`, `api_keys`, `audit_log` | Copiadas del localizador |
| `audios` | Dueño, nombre, duración, huella, estado (en cola → transcribiendo → analizando → listo / falló), motor usado |
| `transcripts` | Segmentos: hablante, inicio, fin, texto |
| `topics`, `keywords` | Diccionario editable: tema, color, palabra o frase, significado, quién la agregó |
| `findings` | Qué palabra apareció, en qué segundo y de qué tema |
| `analyses` | Nivel de interés por tema, resumen y motor usado |

- **Audios cifrados** en disco.
- **Cada quien ve solo lo suyo** (RLS); el superusuario ve todo.
- Cada subida, lectura y reporte queda en la bitácora.

---

## 5. Fases

Cada fase cierra con tag `v0.<N>.0`, resumen y tu aprobación.

| Fase | Entrega | Criterio de aceptación |
|---|---|---|
| **F0 Cimientos** | Repo, CLAUDE.md, especificación, ADR-0001, copia de piezas del localizador con inventario, Makefile, procesos propios, `/health`. Pantalla vacía: dock con «Transcribir», «Diccionario» y «Accesos» | Corre junto al localizador y al monitor sin apagarlos. Lado a lado se ve igual. `make test` y `make lint` pasan |
| **F1 Acceso y gateway** | Usuarios, llaves y «Accesos» copiados; nginx del gateway | Sin llave → «Acceso denegado». Con llave → entra |
| **F2 Prueba de motores** | Puerto del transcriptor, 3 adaptadores, `make comparar-motores` y tabla de resultados | Eliges el motor → ADR-0002 y tamaño de la VM |
| **F3 Subir y transcribir** | Subida (arrastrar o elegir), cola, avisos en vivo del avance, reproductor con texto sincronizado por hablante, historial | Un audio de prueba de 10 min sale transcrito; si falla se ve por qué |
| **F4 Análisis** | Diccionario editable, detección (sin acentos, plurales, variantes), resumen con IA, nivel de interés por tema | Las claves que agregas se resaltan en audios nuevos y en los ya transcritos («volver a analizar») |
| **F5 Reportes** | PDF y HTML con el diseño de la pantalla (adaptadores del localizador + guía HTML) | El reporte se ve igual que la pantalla |
| **F6 VM e integración** | VM nueva, servicio systemd, ZeroTier, slug en el hub, `docs/gateway-oraculo.md` | Se entra desde Oráculo con la llave de cada persona |

---

## 6. ADRs iniciales

- **0001** Copiar las piezas del localizador (no paquete compartido), con huella y commit de origen. Mismo criterio que el localizador con el monitor.
- **0002** Motor de transcripción y resumen (sale de la F2).
- **0003** Diccionario de temas y claves: compartido (lo editan los superusuarios) y personal (claves propias de cada analista).
- **0004** Guardado de audios: cifrados; se borran a los 90 días (el texto y el análisis se quedan).
- **0005** Créditos por minuto de audio (se trajeron los créditos del localizador).

---

## 7. Diseño

**Benji (09/12/2026):** diseño **nuevo** para el transcriptor, sin globo ni estrellas, armado con los componentes, efectos y paleta de los demás módulos para que todos estén en sintonía.

**Maqueta para aprobar:** `docs/maqueta/maqueta.html`. Se abre en el navegador; secciones directas con `#audios` y `#diccionario`. Los datos son inventados.

- **Pantallas:**
  - «Transcribir»: zona para soltar el audio, cola «En proceso» y resultado. El resultado lleva un reproductor con la onda y marcas de colores en los hallazgos, el texto por hablante con las palabras resaltadas, y el análisis: nivel de interés, temas, hallazgos y resumen.
  - «Audios»: tabla con filtro.
  - «Diccionario»: temas a la izquierda; claves y formulario para agregarlas a la derecha.
  - «Accesos»: copia del localizador.
- **Se copia tal cual** de `localizador/frontend/src/` (`main`, con `git archive`, sin tocar el localizador):
  - de `hud.css`, `index.css` y `destello.css`: panel con corchetes, botones, chips, campos, tablas, filas, segmentado, dock, cápsula de sesión, radar, barrido de entrada y destello cada 7 s;
  - de `colores3d.css`: las cuentas de color mate;
  - letras Orbitron y Roboto, íconos Material y el sello de Oráculo;
  - `components/ui/`, `Access/`, `Auth/` y `ui/texts.ts`.
- **Nuevo, con esas mismas variables:**
  - la onda del reproductor;
  - el resaltado de palabras por tema;
  - el medidor de interés;
  - la zona para soltar con ecualizador.
- **Color por tema** (paleta de estados de Oráculo, en versión mate):
  - narcotráfico, violeta;
  - extorsión y secuestro, ámbar;
  - homicidio y armas, rojo;
  - lavado y fraude, verde.
- **Reglas de Benji:**
  - chips con esquinas de 2 px, sin píldoras;
  - títulos sin brillo de neón, como «Casos».
- **Reportes:** se copian `backend/app/adapters/reports/` (plantillas y fuentes) y se sigue la guía del reporte HTML ya escrita, con los mismos colores por tema.

---

## 8. Preguntas para aprobar el plan

1. ~~**Motor**~~ — **sí a la prueba de motores de la F2** (Benji, 09/12/2026).
2. **¿El Proxmox tiene tarjeta de video** que se pueda pasar a una VM?
3. ~~**Retención**~~ — **90 días** el audio; el texto y el análisis se quedan (Benji, 09/12/2026).
4. ~~**Fondo**~~ — **sin estrellas ni globo**; fondo negro de Oráculo con la aurora cian tenue (Benji, 09/12/2026).
5. ~~**Del localizador**~~ — **sí: casos y créditos** (Benji, 09/12/2026).
6. ~~**Slug**~~ — **`transcriptor`** (Benji, 09/12/2026).
7. **Diccionario:** ¿lo editan solo admin y superusuario, o cada analista puede tener claves propias? — *Sin respuesta; se tomó «los dos» en ADR-0003 mientras Benji lo revisa.*

**Riesgo conocido:** el tamaño máximo de archivo que deja pasar el gateway de Oráculo. Un `.wav` de 30 min pesa ~300 MB y un `.opus`, ~5 MB. Hay que preguntarlo al programador del core antes de la F6.
