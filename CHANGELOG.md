# Registro de cambios

Todos los cambios importantes del transcriptor se anotan aquí.
El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones siguen la regla `v0.<fase>.0` de `docs/ESPECIFICACION.md`, sección 13.
Qué hace cada fase está en la especificación; aquí va lo que cambió para quien usa el módulo.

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
