# Registro de cambios

Todos los cambios importantes del transcriptor se anotan aquí.
El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen la regla `v0.<fase>.0` de `docs/ESPECIFICACION.md`, sección 13.
Qué hace cada fase está en la especificación; aquí va lo que cambió para quien usa el módulo.

## [0.3.0] - 2026-12-09

### Agregado

- **Subir y transcribir (F3):** en «Transcribir» se arrastra o se elige una llamada o nota de voz (wav, mp3, m4a, aac, ogg, opus, flac, webm, amr y 3gp, hasta los MB y minutos del `.env`). Antes de subirla se ve cuánto cuesta en créditos; se sube con barra de avance y entra a la cola «En proceso», que avisa en vivo «En cola», «Transcribiendo» y «Listo», o «Falló» con el motivo.
- **El audio:** reproductor con la transcripción por hablante que sigue a la frase que suena; tocar la hora de una frase lleva el audio a ese punto. Se puede renombrar, mover a una carpeta, reintentar si falló y borrar. Abrir un audio no lo descarga: el archivo se pide hasta que se da «play», y solo entonces queda en la bitácora.
- **Audios:** la lista de todo lo subido, del más nuevo al más viejo, con filtros por etapa, carpeta y nombre, y paginación por cursor.
- **Casos:** carpetas de audios propias, compartidas con quien se elija del equipo. Solo la dueña las cambia o las borra.
- **El trabajador de la cola:** `make up` lo arranca junto a la API. Toma un audio a la vez, le manda al motor un nombre neutro (nunca el original), guarda el texto y cobra al terminar; si el motor no responde reintenta con espera creciente, y si no puede con el audio no se cobra.
- **Guarda:** los audios se guardan cifrados (AES-256-GCM) y se borran a los 90 días; el texto se queda (ADR-0004).
- **Bitácora:** frases de audios (subir, escuchar, renombrar, mover, reintentar, borrar y borrado por antigüedad) y de carpetas.

### Seguridad

- El nombre del archivo viaja en un encabezado, nunca en la dirección ni en los logs. El log de nginx ya no guarda lo que va después del «?» (la búsqueda de «Audios» puede traer parte de un nombre).
- La política de contenido deja leer el audio elegido dentro del navegador (`media-src blob:`) para medir su duración antes de subirlo; no sale de la máquina.

## [0.2.0] - 2026-12-09

### Agregado

- **Motores de transcripción (F2, ADR-0002):** el módulo ya puede pasar un audio a texto con Whisper en la propia máquina (`TRANSCRIBER=whisper_local`), con AssemblyAI o ElevenLabs en la nube, o con textos guardados para pruebas (`fixture`). El motor se cambia con una línea del `.env`. Los motores en la nube solo se llaman con su llave y con la aprobación de Benji.
- **Audios sintéticos:** `make audios-sinteticos` arma 14 llamadas inventadas con las voces de Windows, limpias y con calidad de teléfono. Nunca se usa un audio real.
- **Comparación de motores:** `make comparar-motores` mide cada motor con esos audios: error de palabras, claves escritas bien, hablantes, tiempo y costo. Deja la tabla en `docs/comparacion-motores.md`.

### Decidido

- **Whisper local para arrancar:** escribió bien las 80 claves de los guiones, con 1.7 % de error en audio limpio y 1.9 % con calidad de teléfono. Una llamada de 1 minuto tarda unos 53 segundos con 4 hilos, y no separa a quién habla. La nube se mide cuando haya llaves (unos 0.04 USD). La VM de Whisper: 4 núcleos, 8 GB y 40 GB.
- **El resumen pasa a la F4**, junto con el diccionario.

### Corregido

- Whisper leía los audios con una función de faster-whisper que ya no funciona con la versión actual de PyAV. Ahora el módulo decodifica el audio por su cuenta, y un archivo dañado da un mensaje claro en lugar de un error.

## [0.1.0] - 2026-12-09

### Cambiado

- **Acceso del transcriptor (F1):** las pantallas de entrada y el aviso «Acceso denegado» dicen «Oráculo · Transcriptor», y Microsoft Authenticator pide el código de «Oráculo Transcriptor». La cookie de sesión se llama `transcriptor_sesion`: con el localizador abierto en la misma computadora ya no se pisan las sesiones. Los mensajes de la API hablan del transcriptor.
- **Bitácora:** el filtro tiene los grupos del transcriptor (entradas, llaves y créditos; audios; reportes; casos; diccionario). Antes mandaba los del localizador y el servidor respondía 422. Los créditos se leen en español: «Benji recargó 50 créditos a Pepe (de 10 a 60)», «cambió el precio de «Minuto de audio» (de 1 a 2)».

### Verificado

- Con llave: sin llave y con llave mala responde 401; con la buena entra con sus secciones; una persona normal no entra a «Accesos» ni cambia precios (403).
- nginx del gateway: con `GATEWAY_ONLY=si` quien no es el gateway recibe 403, y los encabezados `X-Oraculo-*` solo llegan a la API si vienen de sus IP.

## [0.0.0] - 2026-12-09

### Agregado

- **Cimientos (F0):** repositorio propio, gemelo del localizador, con sus reglas (`CLAUDE.md`), especificación y ADR 0001 a 0005.
- **Piezas del localizador (ADR-0001):** 308 archivos de `localizador@1da3622` con su huella; el inventario dice cuáles siguen idénticos, cuáles se adaptaron y cuáles se quitaron, y `make verificar-copia` lo comprueba.
- **Procesos propios:** PostgreSQL 5434, Redis 6381, API 8002 y nginx 8082; corren junto al monitor y al localizador sin apagarlos. `/api/v1/health` revisa la API, la base y Redis.
- **Pantalla:** encabezado de Oráculo con «Transcribir», «Audios», «Casos», «Diccionario» y «Accesos», con el diseño de la maqueta aprobada (sin globo ni estrellas, títulos sin brillo de neón). Las cuatro primeras dicen en qué fase llegan.
- **Acceso:** entrar con la llave de Oráculo o con usuario y contraseña, «Accesos» con personas, llaves, ajustes de ingreso y bitácora (copia del localizador). Migración 0001 propia.
- **Créditos por minuto de audio (ADR-0005):** saldo en la cápsula de la sesión, «Mis créditos» para pedir más y «Accesos → Créditos» con el precio del minuto, solicitudes, recargas y ajustes. Cada cambio queda en la bitácora.
- **Avisos en vivo:** la conexión de avisos del localizador, lista para los audios, las carpetas y el diccionario.
