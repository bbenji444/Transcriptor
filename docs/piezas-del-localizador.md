# Piezas copiadas del localizador

Inventario vivo de lo que el transcriptor trae de `../localizador` (ADR-0001). Se actualiza en el mismo commit que copia o adapta una pieza.

## Copia inicial (F0, 09/12/2026)

- **Origen:** `localizador@1da3622` (rama `main`, la que corre en la VM 111), extraído con `git archive`. Ni la rama ni los archivos del localizador cambiaron.
- **Archivos:** 307, idénticos byte por byte, cada uno en la misma ruta que tenía en el localizador.
- **Huellas:** las primeras 12 cifras del SHA-256. «Origen» es el blob en `1da3622` y «Local» es el archivo como entró al commit de la copia. Las adaptaciones posteriores se anotan en la columna «Adaptación».
- **Estado:** «idéntico» (sin tocar; `make verificar-copia` revisa su huella), «adaptado» (cambió y la columna «Adaptación» dice qué), «quitado» (ya no está; la columna dice por qué) o «reescrito» (se escribió de nuevo para el transcriptor con la misma forma; la huella ya no aplica).
- **Después de la copia:** `frontend/src/styles/mando.css` se trajo en la F0 al armar la pantalla nueva (la maqueta usa sus piezas del tablero), idéntico, del mismo commit.
- **Qué se trajo:** la infraestructura (Makefile, scripts de los procesos propios, nginx), el acceso con llave y el gateway de Oráculo, «Accesos» y su bitácora, los avisos en vivo, los créditos, las carpetas de casos, el kit visual (`components/ui/`, estilos, letras, sello) y la base de los reportes (plantillas CSS y letras).

### Qué no se copió y por qué

| Del localizador | Por qué no |
|---|---|
| `frontend/src/map/`, `components/Locate/`, `GeoExplorer/`, `Explore/`, `Space/` | El globo, el mapa y las estrellas: el transcriptor no los usa (Benji, 09/12/2026) |
| `components/Automatic/`, búsquedas automáticas del backend | Son consultas a horas fijas de un número; aquí no aplican |
| `components/Cases/` (trayecto, coincidencias, calor) | La carpeta del transcriptor agrupa audios, no números con trayecto: se escribe propia con las mismas piezas |
| `adapters/sources/`, `devices/`, `mail/` | Fuentes de las compañías, ficha del equipo por IMEI y correo de las automáticas |
| `backend/alembic/versions/` | Crean el esquema del localizador. El transcriptor tiene su propia migración 0001 |
| `adapters/reports/` (mapas, teselas, MapLibre) | Son del mapa del trayecto. Solo se traen las letras, el sello, `report.css`, `case-report.css` y `cover.py`; `render.py` y `labels.py` entraron con la copia, se quitaron en la F0 y se reescribieron en la F5 |
| `.env`, `backups/`, `geodata/` | Secretos y datos |

### Archivos

| Archivo | Origen | Local | Estado | Adaptación |
|---|---|---|---|---|
| `.editorconfig` | `58788ae2561a` | `58788ae2561a` | idéntico | |
| `.env.example` | `426aa601b4d5` | `426aa601b4d5` | adaptado | Puertos propios (5434, 6381, 8002, 8082), base y usuario `transcriptor`; sin fuentes, consultas, automáticas, IMEI ni calles; F6: la VM se configura con `docs/despliegue-vm.md` |
| `.gitattributes` | `a447828ca80a` | `a447828ca80a` | idéntico | |
| `.gitignore` | `c42bd99ba1a4` | `c42bd99ba1a4` | adaptado | Sin geodatos; ningún audio va a git; respuestas crudas de los motores |
| `.pre-commit-config.yaml` | `bc3a6ad0fc2b` | `bc3a6ad0fc2b` | idéntico | |
| `Makefile` | `3ff684f01691` | `3ff684f01691` | adaptado | Sin geodatos, demos ni presentaciones; nombres y puertos del transcriptor; F6: `instalar-servicio` y `actualizar` |
| `backend/alembic.ini` | `f202f0afde74` | `f202f0afde74` | idéntico | |
| `backend/alembic/env.py` | `caec4568c342` | `caec4568c342` | idéntico | |
| `backend/alembic/script.py.mako` | `d1e3a8f77af5` | `d1e3a8f77af5` | idéntico | |
| `backend/app/__init__.py` | `83c65a4cece2` | `83c65a4cece2` | idéntico | |
| `backend/app/adapters/__init__.py` | `39ba3c8efd93` | `39ba3c8efd93` | idéntico | |
| `backend/app/adapters/cache/__init__.py` | `6eb5fda20f31` | `6eb5fda20f31` | adaptado | F7: el docstring dice «ADR-0007 del localizador» (el ADR-0007 del transcriptor es otro) |
| `backend/app/adapters/cache/redis_changes.py` | `aa9db59199d1` | `aa9db59199d1` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas; flujo `transcriptor:cambios` |
| `backend/app/adapters/cache/redis_sessions.py` | `0cd56642bb6c` | `0cd56642bb6c` | adaptado | Prefijo `transcriptor:` en las llaves de sesión |
| `backend/app/adapters/health/__init__.py` | `d8f6324246da` | `d8f6324246da` | idéntico | |
| `backend/app/adapters/health/app_probe.py` | `58c43f7be32e` | `58c43f7be32e` | idéntico | |
| `backend/app/adapters/health/postgres_probe.py` | `7e0f367c10df` | `7e0f367c10df` | idéntico | |
| `backend/app/adapters/health/redis_probe.py` | `3c1a6c56d77b` | `3c1a6c56d77b` | idéntico | |
| `backend/app/adapters/persistence/__init__.py` | `4eb92521f9db` | `4eb92521f9db` | idéntico | |
| `backend/app/adapters/persistence/access_repository.py` | `24a665b779c8` | `24a665b779c8` | idéntico | |
| `backend/app/adapters/persistence/access_scope.py` | `4081aaa1279c` | `4081aaa1279c` | adaptado | Docstring: las tablas con seguridad por filas del transcriptor; F7: `create_worker_engine` para el trabajador y los dos engines con `hide_parameters` (sus errores no traen el texto) |
| `backend/app/adapters/persistence/audit_trail_repository.py` | `1f3002d3b739` | `1f3002d3b739` | idéntico | |
| `backend/app/adapters/persistence/cases_repository.py` | `464ae91e362f` | `464ae91e362f` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/app/adapters/persistence/credits_repository.py` | `a6a13c3dd58c` | `a6a13c3dd58c` | adaptado | Un solo precio (minuto de audio): sin agregar ni quitar compañías |
| `backend/app/adapters/reports/README.md` | `99a48e258e33` | `99a48e258e33` | adaptado | F5: describe los archivos del reporte de audios y carpetas; sin mapas, teselas ni MapLibre; F7: los textos sin decir cómo ni con qué se hizo algo (regla de Benji, 11-12/12/2026) |
| `backend/app/adapters/reports/cover.py` | `a28bba14b5f4` | `a28bba14b5f4` | idéntico | |
| `backend/app/adapters/reports/fonts/LICENSE-Barlow.txt` | `4877e0c1b66f` | `4877e0c1b66f` | idéntico | |
| `backend/app/adapters/reports/fonts/NotoSans-Bold.ttf` | `1df075a380fc` | `1df075a380fc` | idéntico | |
| `backend/app/adapters/reports/fonts/NotoSans-Regular.ttf` | `478c558ea716` | `478c558ea716` | idéntico | |
| `backend/app/adapters/reports/fonts/OFL.txt` | `cee9892f9f0c` | `cee9892f9f0c` | idéntico | |
| `backend/app/adapters/reports/fonts/README.md` | `4c4639108c1a` | `4c4639108c1a` | idéntico | |
| `backend/app/adapters/reports/fonts/barlow-latin-400-italic.woff2` | `7a306c56f630` | `7a306c56f630` | idéntico | |
| `backend/app/adapters/reports/fonts/barlow-latin-400-normal.woff2` | `b0a8ad37ac45` | `b0a8ad37ac45` | idéntico | |
| `backend/app/adapters/reports/fonts/barlow-latin-600-normal.woff2` | `4b52ddd4836b` | `4b52ddd4836b` | idéntico | |
| `backend/app/adapters/reports/fonts/barlow-latin-700-normal.woff2` | `2d797dd8b35d` | `2d797dd8b35d` | idéntico | |
| `backend/app/adapters/reports/fonts/barlow-semi-condensed-latin-600-normal.woff2` | `f158417e9207` | `f158417e9207` | idéntico | |
| `backend/app/adapters/reports/fonts/barlow-semi-condensed-latin-700-normal.woff2` | `fb958c8c20a0` | `fb958c8c20a0` | idéntico | |
| `backend/app/adapters/reports/fonts/orbitron-400.woff2` | `9320ca80be2f` | `9320ca80be2f` | idéntico | |
| `backend/app/adapters/reports/fonts/orbitron-700.woff2` | `ee6acc5ad534` | `ee6acc5ad534` | idéntico | |
| `backend/app/adapters/reports/fonts/roboto-400.woff2` | `425c0713a817` | `425c0713a817` | idéntico | |
| `backend/app/adapters/reports/fonts/roboto-500.woff2` | `5bcc3aa180e7` | `5bcc3aa180e7` | idéntico | |
| `backend/app/adapters/reports/labels.py` | `e72c93bd308d` | `e72c93bd308d` | reescrito | F5: los textos del reporte de audios (estado, interés, minuto, hablante, idioma), con la misma forma; no queda nada de las consultas; F7, regla de Benji del 11-12/12/2026: sin el nombre del motor, con la nota neutra del resumen |
| `backend/app/adapters/reports/logos/oraculo-icon.svg` | `2a412dba3c1f` | `2a412dba3c1f` | idéntico | |
| `backend/app/adapters/reports/render.py` | `59c53836f261` | `59c53836f261` | reescrito | F5: `ReportRenderer` del reporte de un audio o de una carpeta, con la misma forma (WeasyPrint que solo lee `file:` y `data:`, HTML en un solo archivo con letras en `data:`); sin mapas; F7: la hoja y el script del HTML van sin sus comentarios (regla de Benji, 11-12/12/2026) |
| `backend/app/adapters/reports/templates/case-report.css` | `45df9a017566` | `45df9a017566` | idéntico | |
| `backend/app/adapters/reports/templates/report.css` | `bff833b9e7c0` | `bff833b9e7c0` | idéntico | |
| `backend/app/adapters/security/__init__.py` | `a6b7e6ec8741` | `a6b7e6ec8741` | idéntico | |
| `backend/app/adapters/security/qr.py` | `7d3539bbc4a2` | `7d3539bbc4a2` | idéntico | |
| `backend/app/adapters/security/secret_box.py` | `e5f7d28a7ebc` | `e5f7d28a7ebc` | idéntico | |
| `backend/app/api/__init__.py` | `9bd0e19a0a05` | `9bd0e19a0a05` | idéntico | |
| `backend/app/api/auth.py` | `87b766667371` | `87b766667371` | adaptado | Cookie `transcriptor_sesion` (no se pisa con la del localizador en la misma máquina) y mensajes que dicen «transcriptor» |
| `backend/app/api/errors.py` | `cbb1a504c8d0` | `cbb1a504c8d0` | idéntico | |
| `backend/app/api/v1/__init__.py` | `b8a037a83fc2` | `b8a037a83fc2` | adaptado | Solo salud, configuración, acceso, créditos y avisos; etiquetas de OpenAPI propias |
| `backend/app/api/v1/access.py` | `bdb1c3946d78` | `bdb1c3946d78` | adaptado | Resumen de OpenAPI: «Cómo se entra al transcriptor» |
| `backend/app/api/v1/app_config.py` | `0cbbeb66aca0` | `0cbbeb66aca0` | adaptado | Ruta del gateway: /m/transcriptor/ |
| `backend/app/api/v1/auth.py` | `b73cfd77971e` | `b73cfd77971e` | adaptado | Secciones transcribir, audios, casos, diccionario y accesos; cookie `transcriptor_sesion` |
| `backend/app/api/v1/cases.py` | `76a8c5bba9c6` | `76a8c5bba9c6` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/app/api/v1/credits.py` | `999a6162f3fb` | `999a6162f3fb` | adaptado | Precios: solo listar y cambiar el del minuto de audio |
| `backend/app/api/v1/events.py` | `494316395589` | `494316395589` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `backend/app/api/v1/health.py` | `de677159ba21` | `de677159ba21` | idéntico | |
| `backend/app/api/v1/schemas/__init__.py` | `f8f76729cc8f` | `f8f76729cc8f` | idéntico | |
| `backend/app/api/v1/schemas/health.py` | `32d5ac65dc70` | `32d5ac65dc70` | idéntico | |
| `backend/app/application/__init__.py` | `71d1a8acaf5a` | `71d1a8acaf5a` | idéntico | |
| `backend/app/application/audit.py` | `6b977fdc699b` | `6b977fdc699b` | idéntico | |
| `backend/app/application/clock.py` | `df73818f178a` | `df73818f178a` | idéntico | |
| `backend/app/application/ports/__init__.py` | `15c1b499d4cb` | `15c1b499d4cb` | idéntico | |
| `backend/app/application/ports/access.py` | `fa308731972e` | `fa308731972e` | idéntico | |
| `backend/app/application/ports/audit_trail.py` | `79082f75adee` | `79082f75adee` | idéntico | |
| `backend/app/application/ports/cases.py` | `32e873c8e74a` | `32e873c8e74a` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/app/application/ports/changes.py` | `9a33d1b9195d` | `9a33d1b9195d` | adaptado | Docstring: quién publica los avisos en el transcriptor; F7: dice «ADR-0007 del localizador» |
| `backend/app/application/ports/credits.py` | `1f476efa7fc2` | `1f476efa7fc2` | adaptado | Precio del minuto de audio (ADR-0005) |
| `backend/app/application/ports/health.py` | `c152affa2c7f` | `c152affa2c7f` | idéntico | |
| `backend/app/application/use_cases/__init__.py` | `0d86e5217f89` | `0d86e5217f89` | idéntico | |
| `backend/app/application/use_cases/access.py` | `2997dbcbdbd3` | `2997dbcbdbd3` | adaptado | Docstring: cookie `transcriptor_sesion` |
| `backend/app/application/use_cases/audit_trail.py` | `6541b40b7988` | `6541b40b7988` | idéntico | |
| `backend/app/application/use_cases/cases.py` | `b24df80b67b3` | `b24df80b67b3` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/app/application/use_cases/changes.py` | `45aebb7bf443` | `45aebb7bf443` | adaptado | F7: el docstring dice «ADR-0007 del localizador» (el ADR-0007 del transcriptor es otro) |
| `backend/app/application/use_cases/check_health.py` | `d0c222d43f08` | `d0c222d43f08` | idéntico | |
| `backend/app/application/use_cases/credits.py` | `79931af2af1b` | `79931af2af1b` | adaptado | Cobro por minuto empezado de audio (`quote`, `check`, `charge`; ADR-0005) |
| `backend/app/application/use_cases/login.py` | `28277de9e561` | `28277de9e561` | idéntico | |
| `backend/app/core/__init__.py` | `704af0cffb31` | `704af0cffb31` | idéntico | |
| `backend/app/core/config.py` | `72a084cbb9e9` | `72a084cbb9e9` | adaptado | Sin fuentes, consultas, automáticas, correo, IMEI ni calles; F7: dice «ADR-0007 del localizador» |
| `backend/app/core/logging.py` | `a62e35843a0a` | `a62e35843a0a` | adaptado | F7: los errores de SQLAlchemy y psycopg salen sin su mensaje (el DETAIL trae los datos del renglón): solo tipo, SQLSTATE y restricción |
| `backend/app/domain/__init__.py` | `16ffd9086831` | `16ffd9086831` | idéntico | |
| `backend/app/domain/access.py` | `3299e5f9d9ee` | `3299e5f9d9ee` | idéntico | |
| `backend/app/domain/audit_trail.py` | `dd2e7506c661` | `dd2e7506c661` | adaptado | Grupos de la bitácora: acceso, audios, reportes, carpetas y diccionario |
| `backend/app/domain/cases.py` | `bd4cdf674143` | `bd4cdf674143` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/app/domain/changes.py` | `16c5d5d7e103` | `16c5d5d7e103` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `backend/app/domain/credentials.py` | `06fc2c5ebfe2` | `06fc2c5ebfe2` | adaptado | Emisor TOTP «Oráculo Transcriptor» |
| `backend/app/domain/credits.py` | `331cce91c8d0` | `331cce91c8d0` | adaptado | Precio del minuto de audio en vez del de cada compañía (ADR-0005) |
| `backend/app/domain/errors.py` | `fb0cbc2daa66` | `fb0cbc2daa66` | idéntico | |
| `backend/app/domain/health.py` | `55862a04fa6d` | `55862a04fa6d` | idéntico | |
| `backend/app/main.py` | `4cb82cde3086` | `4cb82cde3086` | adaptado | Arranque del transcriptor: sin fuentes, consultas, automáticas ni casos (F3); F7: dice «ADR-0007 del localizador» |
| `backend/pyproject.toml` | `acfafecefc0f` | `acfafecefc0f` | adaptado | Nombre y descripción del transcriptor; mypy sobre `app` y `tests` |
| `backend/tests/__init__.py` | `01115a388431` | `01115a388431` | idéntico | |
| `backend/tests/conftest.py` | `f54ef4b17ffe` | `f54ef4b17ffe` | adaptado | Base y Redis de prueba del transcriptor |
| `backend/tests/integration/__init__.py` | `28f19ad18d96` | `28f19ad18d96` | idéntico | |
| `backend/tests/integration/conftest.py` | `f9f99f157001` | `f9f99f157001` | idéntico | |
| `backend/tests/integration/test_audit_trail_repository.py` | `337569b914b0` | `337569b914b0` | idéntico | |
| `backend/tests/integration/test_cases_repository.py` | `7af365297b35` | `7af365297b35` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se prueban en `tests/integration/test_audios_repository.py` (F3) |
| `backend/tests/integration/test_credits_repository.py` | `a7613250f5b4` | `a7613250f5b4` | adaptado | Precio del minuto de audio |
| `backend/tests/integration/test_health_integration.py` | `feb55f208a4d` | `feb55f208a4d` | idéntico | |
| `backend/tests/integration/test_migrations.py` | `1a4144539faa` | `1a4144539faa` | adaptado | Migración 0001 propia; F7: pruebas de la 0004 |
| `backend/tests/integration/test_redis_changes.py` | `3cdee8027464` | `3cdee8027464` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas; F7: dice «ADR-0007 del localizador» |
| `backend/tests/unit/__init__.py` | `e80175665877` | `e80175665877` | idéntico | |
| `backend/tests/unit/adapters/__init__.py` | `e3b0c44298fc` | `e3b0c44298fc` | idéntico | |
| `backend/tests/unit/api/__init__.py` | `e3b0c44298fc` | `e3b0c44298fc` | idéntico | |
| `backend/tests/unit/api/test_auth_endpoints.py` | `b4a560bb81b2` | `b4a560bb81b2` | adaptado | Secciones y emisor TOTP del transcriptor |
| `backend/tests/unit/api/test_cases_endpoint.py` | `f32fc7ce725e` | `f32fc7ce725e` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/tests/unit/api/test_credits_endpoint.py` | `65a5bbe5eeec` | `65a5bbe5eeec` | adaptado | Precio del minuto de audio |
| `backend/tests/unit/api/test_dev_user.py` | `73ed8612755b` | `73ed8612755b` | adaptado | Secciones del transcriptor |
| `backend/tests/unit/api/test_events_endpoint.py` | `9ac3729c005d` | `9ac3729c005d` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas; F7: dice «ADR-0007 del localizador» |
| `backend/tests/unit/api/test_health_endpoint.py` | `51b828a80111` | `51b828a80111` | idéntico | |
| `backend/tests/unit/application/__init__.py` | `e3b0c44298fc` | `e3b0c44298fc` | idéntico | |
| `backend/tests/unit/application/test_access_use_case.py` | `8f9379deb5ce` | `8f9379deb5ce` | idéntico | |
| `backend/tests/unit/application/test_audit_groups.py` | `fa0235bb5dbf` | `fa0235bb5dbf` | adaptado | Grupos de la bitácora del transcriptor |
| `backend/tests/unit/application/test_audit_trail_use_case.py` | `32eb790beaf2` | `32eb790beaf2` | idéntico | |
| `backend/tests/unit/application/test_cases_use_case.py` | `38564fc750cf` | `38564fc750cf` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma (dueña, compartir con personas, RLS); no queda nada del trayecto |
| `backend/tests/unit/application/test_change_hub.py` | `ba06d4aeef43` | `ba06d4aeef43` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `backend/tests/unit/application/test_change_publishing.py` | `7df5727574e5` | `7df5727574e5` | quitado | Probaba los avisos de consultas y automáticas |
| `backend/tests/unit/application/test_check_health.py` | `1738c90f4c74` | `1738c90f4c74` | idéntico | |
| `backend/tests/unit/application/test_credits_use_case.py` | `58ec6432a4c5` | `58ec6432a4c5` | adaptado | Cobro por minuto de audio |
| `backend/tests/unit/application/test_login_use_case.py` | `ccf0336d02cd` | `ccf0336d02cd` | idéntico | |
| `backend/tests/unit/core/__init__.py` | `e3b0c44298fc` | `e3b0c44298fc` | idéntico | |
| `backend/tests/unit/core/test_logging.py` | `40de34087c09` | `40de34087c09` | adaptado | F7: prueba de que un error de la base (y su causa) sale sin los datos del renglón |
| `backend/tests/unit/domain/__init__.py` | `e3b0c44298fc` | `e3b0c44298fc` | idéntico | |
| `backend/tests/unit/domain/test_access.py` | `f0ce04e036e2` | `f0ce04e036e2` | idéntico | |
| `backend/tests/unit/domain/test_audit_trail.py` | `a32f147e26c1` | `a32f147e26c1` | idéntico | |
| `backend/tests/unit/domain/test_cases.py` | `e586bf2b5cd0` | `e586bf2b5cd0` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se escriben en F3 |
| `backend/tests/unit/domain/test_changes.py` | `bbd1558210b0` | `bbd1558210b0` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `backend/tests/unit/domain/test_credentials.py` | `3ce3368936d5` | `3ce3368936d5` | adaptado | Emisor TOTP del transcriptor |
| `backend/tests/unit/domain/test_credits.py` | `ac2b18ce7f53` | `ac2b18ce7f53` | adaptado | Precio del minuto de audio |
| `backend/tests/unit/fake_access.py` | `bf3141cea540` | `bf3141cea540` | idéntico | |
| `backend/tests/unit/fake_cases.py` | `fe3ecda15025` | `fe3ecda15025` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se escriben en F3 |
| `backend/tests/unit/fake_changes.py` | `6ad742efe77f` | `6ad742efe77f` | adaptado | F7: el docstring dice «ADR-0007 del localizador» (el ADR-0007 del transcriptor es otro) |
| `backend/tests/unit/fake_credits.py` | `df340c037849` | `df340c037849` | adaptado | Precio inicial: minuto de audio |
| `backend/uv.lock` | `a3127cbb9cca` | `a3127cbb9cca` | adaptado | Regenerado con las dependencias del transcriptor |
| `frontend/.prettierignore` | `a5b26b92bccd` | `a5b26b92bccd` | idéntico | |
| `frontend/.prettierrc.json` | `733f4d43cd40` | `733f4d43cd40` | idéntico | |
| `frontend/eslint.config.js` | `a80213dc4a8d` | `a80213dc4a8d` | idéntico | |
| `frontend/index.html` | `99b42d152e3b` | `99b42d152e3b` | adaptado | Título «Transcriptor» e icono de Oráculo (sin globo) |
| `frontend/package-lock.json` | `e22057f1280e` | `e22057f1280e` | adaptado | Sin MapLibre ni Protomaps |
| `frontend/package.json` | `4142a27254c4` | `4142a27254c4` | adaptado | Nombre y descripción del transcriptor; sin MapLibre ni Protomaps |
| `frontend/src/assets/brand/README.md` | `3a928252a27a` | `3a928252a27a` | idéntico | |
| `frontend/src/assets/brand/oraculo-icon.svg` | `2a412dba3c1f` | `2a412dba3c1f` | idéntico | |
| `frontend/src/assets/fonts/LICENSE-Exo2.txt` | `7644b74e0721` | `7644b74e0721` | idéntico | |
| `frontend/src/assets/fonts/LICENSE-Inter.txt` | `3b0a5fca3d17` | `3b0a5fca3d17` | idéntico | |
| `frontend/src/assets/fonts/LICENSE-MaterialIcons.txt` | `cfc7749b96f6` | `cfc7749b96f6` | idéntico | |
| `frontend/src/assets/fonts/README.md` | `3b93f6f59b40` | `3b93f6f59b40` | idéntico | |
| `frontend/src/assets/fonts/exo-2-latin-500-normal.woff2` | `78b3f89f9423` | `78b3f89f9423` | idéntico | |
| `frontend/src/assets/fonts/exo-2-latin-600-normal.woff2` | `fd2112e53440` | `fd2112e53440` | idéntico | |
| `frontend/src/assets/fonts/exo-2-latin-700-normal.woff2` | `96c87b1597ae` | `96c87b1597ae` | idéntico | |
| `frontend/src/assets/fonts/inter-latin-400-normal.woff2` | `8909904ab6c8` | `8909904ab6c8` | idéntico | |
| `frontend/src/assets/fonts/inter-latin-500-normal.woff2` | `f3779f1efccc` | `f3779f1efccc` | idéntico | |
| `frontend/src/assets/fonts/inter-latin-600-normal.woff2` | `f9a06e79cd3a` | `f9a06e79cd3a` | idéntico | |
| `frontend/src/assets/fonts/inter-latin-700-normal.woff2` | `6f56409fd3d6` | `6f56409fd3d6` | idéntico | |
| `frontend/src/assets/fonts/material-icons-v145.woff2` | `8265f6478639` | `8265f6478639` | idéntico | |
| `frontend/src/assets/fonts/orbitron-400.woff2` | `9320ca80be2f` | `9320ca80be2f` | idéntico | |
| `frontend/src/assets/fonts/orbitron-700.woff2` | `ee6acc5ad534` | `ee6acc5ad534` | idéntico | |
| `frontend/src/assets/fonts/roboto-300.woff2` | `299f10a52fe1` | `299f10a52fe1` | idéntico | |
| `frontend/src/assets/fonts/roboto-400.woff2` | `425c0713a817` | `425c0713a817` | idéntico | |
| `frontend/src/assets/fonts/roboto-500.woff2` | `5bcc3aa180e7` | `5bcc3aa180e7` | idéntico | |
| `frontend/src/components/Access/AccessPage.tsx` | `e482aa71eaaa` | `e482aa71eaaa` | adaptado | Sin «Búsquedas» del equipo; F9: portada con cifras y fichas con iniciales |
| `frontend/src/components/Access/ApiKeyRow.test.tsx` | `2701ddf137ff` | `2701ddf137ff` | idéntico | |
| `frontend/src/components/Access/ApiKeyRow.tsx` | `678b4c45e060` | `678b4c45e060` | idéntico | |
| `frontend/src/components/Access/AuditTrail.tsx` | `647a06188069` | `647a06188069` | adaptado | Texto: qué registra la bitácora del transcriptor; F9: línea de tiempo |
| `frontend/src/components/Access/LoginSettings.tsx` | `2949408d9b2c` | `2949408d9b2c` | idéntico | |
| `frontend/src/components/Access/NewKeyNotice.tsx` | `2e625e8ea026` | `2e625e8ea026` | idéntico | |
| `frontend/src/components/Access/SecurityActions.tsx` | `bdd22e1a31bf` | `bdd22e1a31bf` | adaptado | «sus audios y la bitácora se quedan» |
| `frontend/src/components/Access/TeamFilters.tsx` | `f70320f80ebc` | `f70320f80ebc` | quitado | «Búsquedas» del equipo (consultas) |
| `frontend/src/components/Access/TeamSummary.tsx` | `19f34b4d67e2` | `19f34b4d67e2` | quitado | «Búsquedas» del equipo (consultas) |
| `frontend/src/components/Access/TemporaryPasswordNotice.tsx` | `11e474a541fe` | `11e474a541fe` | adaptado | «el transcriptor le pedirá…» |
| `frontend/src/components/Access/UserForm.tsx` | `be714cb9a016` | `be714cb9a016` | idéntico | |
| `frontend/src/components/Access/UserKeys.tsx` | `151d462f080c` | `151d462f080c` | adaptado | «consulten el transcriptor» |
| `frontend/src/components/Access/auditText.test.ts` | `ecaa637a5784` | `ecaa637a5784` | adaptado | Pruebas de los grupos del transcriptor y de las frases de créditos; F3: de audios y de carpetas («el caso» pasa a «la carpeta»); F4: del diccionario (`dictionary.*`) y de «Volver a analizar»; F5: de los reportes (`report.audio_generated`, `report.case_generated`); F7: de «Volver a transcribir», con y sin cobro, y de corregir y restaurar un renglón; F9: clave sugerida descartada |
| `frontend/src/components/Access/auditText.ts` | `c64b9e44a97e` | `c64b9e44a97e` | adaptado | Grupos del transcriptor (audios, diccionario) y frases de créditos; F3: frases de audios (subir, escuchar, renombrar, mover, reintentar, borrar, borrado por antigüedad) y de carpetas; F4: el diccionario va con el prefijo `dictionary` (en lugar de `topic` y `keyword`) y sus frases (temas y palabras: crear, editar, borrar, pasar al equipo), y «Volver a analizar» (`audio.reanalysis_requested`); F5: los reportes de un audio y de una carpeta (`report.audio_generated`, `report.case_generated`), con el formato y cuántos audios; F7: «Volver a transcribir» (`audio.retranscribe_requested`), con «(sin cobro)» si no se cobró, corregir y restaurar un renglón (`audio.segment_edited`, `audio.segment_restored`), con el número de renglón y qué se cambió, sin el texto, y unir y separar letras (`audio.speakers_merged`, `audio.speakers_split`), con las letras y cuántos renglones, sin el texto; F9: clave sugerida descartada |
| `frontend/src/components/Access/ownKey.ts` | `48da4e6517d9` | `48da4e6517d9` | idéntico | |
| `frontend/src/components/Auth/ChangePasswordDialog.tsx` | `f1af8b7aed2f` | `f1af8b7aed2f` | adaptado | «el transcriptor abierto» |
| `frontend/src/components/Auth/CodeField.tsx` | `4950434b03c3` | `4950434b03c3` | idéntico | |
| `frontend/src/components/Auth/EnrollStep.tsx` | `600ea4b480a3` | `600ea4b480a3` | adaptado | Código de «Oráculo Transcriptor» |
| `frontend/src/components/Auth/GatewayNotice.tsx` | `30c00eaf500c` | `30c00eaf500c` | adaptado | «Oráculo · Transcriptor» |
| `frontend/src/components/Auth/LoginScreen.tsx` | `11e4bcf891ff` | `11e4bcf891ff` | adaptado | «Oráculo · Transcriptor» y su código de Authenticator |
| `frontend/src/components/Auth/PasswordField.tsx` | `00c51d79ff14` | `00c51d79ff14` | idéntico | |
| `frontend/src/components/Auth/UserCapsule.tsx` | `4245523f089e` | `4245523f089e` | idéntico | |
| `frontend/src/components/ConfirmDelete.test.tsx` | `2b5ccf7af026` | `2b5ccf7af026` | idéntico | |
| `frontend/src/components/ConfirmDelete.tsx` | `29a3e3cc3269` | `29a3e3cc3269` | idéntico | |
| `frontend/src/components/Credits/CreditCost.tsx` | `c5fd2c33c64c` | `c5fd2c33c64c` | adaptado | Costo de un audio: minutos × precio del minuto |
| `frontend/src/components/Credits/CreditsAdmin.tsx` | `f68c3ab21705` | `f68c3ab21705` | adaptado | Un solo precio, el del minuto de audio: sin compañías; F9: clases del rediseño |
| `frontend/src/components/Credits/CreditsButton.tsx` | `850b07597cc4` | `850b07597cc4` | idéntico | |
| `frontend/src/components/Credits/MyCreditsDialog.tsx` | `d1bd6215228e` | `d1bd6215228e` | adaptado | Precio del minuto de audio en vez del de cada compañía |
| `frontend/src/components/Deliveries/Modal.test.tsx` | `54e902275ad9` | `54e902275ad9` | idéntico | |
| `frontend/src/components/Deliveries/Modal.tsx` | `d2547642c176` | `d2547642c176` | adaptado | Sin el vidrio del globo (`GLASS`) |
| `frontend/src/components/LiveUpdatesProvider.test.tsx` | `f036ac16c0ca` | `f036ac16c0ca` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `frontend/src/components/LiveUpdatesProvider.tsx` | `5b0a2577d7c9` | `5b0a2577d7c9` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `frontend/src/components/Reports/ReportButton.test.tsx` | `39a32726c75a` | `39a32726c75a` | reescrito | F5: las pruebas del botón de un audio y de una carpeta (descarga, «Generando…», «Listo», 409, 404 y apagado con su motivo), con la misma forma |
| `frontend/src/components/Reports/ReportButton.tsx` | `041e5e46eb2f` | `041e5e46eb2f` | reescrito | F5: «Generar reporte» de un audio o de una carpeta con la misma ventana de dos formatos (PDF y HTML); sin periodo, mapa, colores ni coincidencias, y el de un audio apagado con su motivo si no está listo |
| `frontend/src/components/UndoToast.tsx` | `1e7c27365514` | `1e7c27365514` | idéntico | |
| `frontend/src/components/ui/CountUp.tsx` | `ac5045635a92` | `ac5045635a92` | idéntico | |
| `frontend/src/components/ui/DecodeText.test.tsx` | `592aa3950340` | `592aa3950340` | idéntico | |
| `frontend/src/components/ui/DecodeText.tsx` | `8e706c214748` | `8e706c214748` | idéntico | |
| `frontend/src/components/ui/Heartbeat.tsx` | `7a17e7678e2f` | `7a17e7678e2f` | idéntico | |
| `frontend/src/components/ui/HudButton.tsx` | `a6baf28e810c` | `a6baf28e810c` | idéntico | |
| `frontend/src/components/ui/HudChip.tsx` | `cd404433fbe1` | `cd404433fbe1` | idéntico | |
| `frontend/src/components/ui/HudDatePicker.test.tsx` | `d1425bfe0b3f` | `d1425bfe0b3f` | idéntico | |
| `frontend/src/components/ui/HudDatePicker.tsx` | `6e250ba98134` | `6e250ba98134` | idéntico | |
| `frontend/src/components/ui/HudDock.test.tsx` | `28dd35307c62` | `28dd35307c62` | idéntico | |
| `frontend/src/components/ui/HudDock.tsx` | `0235804bc8fc` | `0235804bc8fc` | idéntico | |
| `frontend/src/components/ui/HudPanel.tsx` | `1244f2a269b8` | `1244f2a269b8` | idéntico | |
| `frontend/src/components/ui/HudSegmented.tsx` | `a4400b5038d1` | `a4400b5038d1` | idéntico | |
| `frontend/src/components/ui/HudSelect.test.tsx` | `cfe121a0baee` | `cfe121a0baee` | idéntico | |
| `frontend/src/components/ui/HudSelect.tsx` | `aa028e173eaf` | `aa028e173eaf` | idéntico | |
| `frontend/src/components/ui/HudSwitch.tsx` | `d31399de09e5` | `d31399de09e5` | idéntico | |
| `frontend/src/components/ui/HudTabs.tsx` | `7762b8306bcc` | `7762b8306bcc` | idéntico | |
| `frontend/src/components/ui/HudTimePicker.test.tsx` | `d12bfa86ff86` | `d12bfa86ff86` | idéntico | |
| `frontend/src/components/ui/HudTimePicker.tsx` | `ead285f76b99` | `ead285f76b99` | idéntico | |
| `frontend/src/components/ui/Icon.test.tsx` | `2156368d4c9f` | `2156368d4c9f` | idéntico | |
| `frontend/src/components/ui/Icon.tsx` | `619cc5d8bb51` | `619cc5d8bb51` | adaptado | Iconos de la maqueta del transcriptor; `more_horiz`, `replay_10` y `forward_10` para el rediseño del audio (16/12/2026); `call_merge` para «Unir con el siguiente» (F8, 19/12/2026) |
| `frontend/src/components/ui/README.md` | `91926097c767` | `91926097c767` | idéntico | |
| `frontend/src/components/ui/SectionHeading.tsx` | `aff4db30a967` | `aff4db30a967` | idéntico | |
| `frontend/src/components/ui/Sparkline.tsx` | `dc659f7b2c5a` | `dc659f7b2c5a` | quitado | Solo la usaba «Búsquedas» del equipo |
| `frontend/src/config/api.test.ts` | `a74fa6cab3aa` | `a74fa6cab3aa` | idéntico | |
| `frontend/src/config/api.ts` | `e2cbc4c9cbbf` | `e2cbc4c9cbbf` | idéntico | |
| `frontend/src/hooks/liveUpdates.test.ts` | `e86f0c42ee5b` | `e86f0c42ee5b` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `frontend/src/hooks/liveUpdates.ts` | `2935df5e50af` | `2935df5e50af` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `frontend/src/hooks/useAccess.ts` | `c34127516fca` | `c34127516fca` | idéntico | |
| `frontend/src/hooks/useAppConfig.ts` | `3047ebee4e81` | `3047ebee4e81` | idéntico | |
| `frontend/src/hooks/useAuth.test.tsx` | `0f575dc72d4a` | `0f575dc72d4a` | adaptado | Al salir solo limpia el almacén de avisos |
| `frontend/src/hooks/useAuth.ts` | `7a2109d75679` | `7a2109d75679` | adaptado | Al salir solo limpia el almacén de avisos |
| `frontend/src/hooks/useCases.ts` | `5a6489ea7285` | `5a6489ea7285` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma; no queda nada del trayecto |
| `frontend/src/hooks/useCredits.ts` | `6a81afcd9d4b` | `6a81afcd9d4b` | adaptado | Costo de un audio; sin agregar ni quitar compañías |
| `frontend/src/hooks/useDebouncedValue.ts` | `435077338083` | `435077338083` | idéntico | |
| `frontend/src/hooks/useDownloads.test.ts` | `b5641b078a50` | `b5641b078a50` | reescrito | F5: prueba `saveFile` (nombre de la API o de respaldo) y la frase de cada error en lugar de la pestaña del HTML |
| `frontend/src/hooks/useDownloads.ts` | `426fac0cc18d` | `426fac0cc18d` | reescrito | F5: `saveFile` igual y `useReportDownload` de un audio o de una carpeta; el HTML se descarga como el PDF (no abre pestaña) y los errores 409 y 404 tienen frase propia |
| `frontend/src/hooks/useMediaQuery.test.ts` | `1e11d59a0417` | `1e11d59a0417` | idéntico | |
| `frontend/src/hooks/useMediaQuery.ts` | `31661f7db28a` | `31661f7db28a` | idéntico | |
| `frontend/src/hooks/useOffline.ts` | `01f697d140b5` | `01f697d140b5` | idéntico | |
| `frontend/src/main.tsx` | `3fb4d2987885` | `3fb4d2987885` | adaptado | Carga `styles/transcriptor.css` después de las copias |
| `frontend/src/services/access.test.ts` | `98ae0d7359d1` | `98ae0d7359d1` | idéntico | |
| `frontend/src/services/access.ts` | `976e459377b5` | `976e459377b5` | adaptado | Grupos de la bitácora del transcriptor |
| `frontend/src/services/appConfig.test.ts` | `3e65c030eccb` | `3e65c030eccb` | idéntico | |
| `frontend/src/services/appConfig.ts` | `a52ef88a85ff` | `a52ef88a85ff` | idéntico | |
| `frontend/src/services/auth.ts` | `719b02e8ab91` | `719b02e8ab91` | adaptado | Secciones del transcriptor |
| `frontend/src/services/cases.test.ts` | `f3bbae1be310` | `f3bbae1be310` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma; no queda nada del trayecto |
| `frontend/src/services/cases.ts` | `2d70651dac9d` | `2d70651dac9d` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma; no queda nada del trayecto |
| `frontend/src/services/credits.test.ts` | `6295bb95b6a2` | `6295bb95b6a2` | idéntico | |
| `frontend/src/services/credits.ts` | `65e6bf383593` | `65e6bf383593` | adaptado | Precio del minuto de audio en vez del de cada compañía |
| `frontend/src/services/events.ts` | `afda1a6ae982` | `afda1a6ae982` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas; F7: la etapa «Separando hablantes» (`diarizing`) |
| `frontend/src/services/http.test.ts` | `5380ca4b6463` | `5380ca4b6463` | idéntico | |
| `frontend/src/services/http.ts` | `d8830cf21fc3` | `d8830cf21fc3` | adaptado | Evento `transcriptor:sesion-terminada`; F3: `sendFile`, la subida de un archivo con su avance (XMLHttpRequest) |
| `frontend/src/services/reports.test.ts` | `401d48a4f98f` | `401d48a4f98f` | reescrito | F5: las pruebas de los dos GET (ruta, formato, nombre del archivo, 409 y 404), con la misma forma |
| `frontend/src/services/reports.ts` | `50ac9c231e0b` | `50ac9c231e0b` | reescrito | F5: `fetchAudioReport` y `fetchCaseReport` por GET (`audios/{id}/report` y `cases/{id}/report` con `format`) en lugar de los POST de carpetas y consultas con periodo, radio y colores |
| `frontend/src/store/access.ts` | `1343a84f2d9b` | `1343a84f2d9b` | adaptado | Sin «Búsquedas» del equipo |
| `frontend/src/store/cases.test.ts` | `9e990e95d762` | `9e990e95d762` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se escriben en F3 |
| `frontend/src/store/cases.ts` | `fc91a3ff9907` | `fc91a3ff9907` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se escriben en F3 |
| `frontend/src/store/connection.ts` | `21b0518cf034` | `21b0518cf034` | idéntico | |
| `frontend/src/store/live.ts` | `e8883798e9bf` | `e8883798e9bf` | adaptado | Avisos en vivo de audios, carpetas y diccionario (`Change` con etapa) en vez de consultas y automáticas |
| `frontend/src/store/session.test.ts` | `ef0cc09839f4` | `ef0cc09839f4` | quitado | Estado de la pantalla «Localizar» |
| `frontend/src/store/session.ts` | `3db51b695d1b` | `3db51b695d1b` | quitado | Estado de la pantalla «Localizar» |
| `frontend/src/styles/casos.css` | `0acd0d44cb28` | `0acd0d44cb28` | idéntico | |
| `frontend/src/styles/colores3d.css` | `189a3a69c720` | `189a3a69c720` | idéntico | |
| `frontend/src/styles/desplegables.css` | `d4197cd9a363` | `d4197cd9a363` | idéntico | |
| `frontend/src/styles/destello.css` | `fbadf02315c1` | `fbadf02315c1` | idéntico | |
| `frontend/src/styles/hud.css` | `6a3dea596446` | `6a3dea596446` | idéntico | |
| `frontend/src/styles/index.css` | `3d4cc5378b4c` | `3d4cc5378b4c` | idéntico | |
| `frontend/src/styles/mando.css` | `f73af9a29d82` | `f73af9a29d82` | idéntico | |
| `frontend/src/styles/reportes.css` | `f49bdbc3bf8b` | `f49bdbc3bf8b` | idéntico | |
| `frontend/src/styles/secciones-celular.css` | `74b98b6671cc` | `74b98b6671cc` | idéntico | |
| `frontend/src/styles/vidrio.css` | `23d2a9075189` | `23d2a9075189` | quitado | Dejaba ver el globo detrás de los paneles; sin globo, el acabado es el mate de la maqueta |
| `frontend/src/test/withQuery.tsx` | `e208b4cf8ce5` | `e208b4cf8ce5` | idéntico | |
| `frontend/src/ui/calendar.test.ts` | `f8d4653b8a10` | `f8d4653b8a10` | idéntico | |
| `frontend/src/ui/calendar.ts` | `fd658eb83d8b` | `fd658eb83d8b` | idéntico | |
| `frontend/src/ui/casePeriod.test.ts` | `bcc8f67a82c4` | `bcc8f67a82c4` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se escriben en F3 |
| `frontend/src/ui/casePeriod.ts` | `8c4cfb729190` | `8c4cfb729190` | quitado | Carpetas de números con trayecto del localizador; las carpetas de audios se escriben en F3 |
| `frontend/src/ui/cases.test.ts` | `818b10e94824` | `818b10e94824` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma; no queda nada del trayecto |
| `frontend/src/ui/cases.ts` | `fab1092f82fa` | `fab1092f82fa` | reescrito | F3: carpetas de audios, escrito de nuevo con la misma forma; no queda nada del trayecto |
| `frontend/src/ui/copyText.test.ts` | `6addf4da2031` | `6addf4da2031` | idéntico | |
| `frontend/src/ui/copyText.ts` | `2c745c457794` | `2c745c457794` | idéntico | |
| `frontend/src/ui/credits.ts` | `674cb31918a1` | `674cb31918a1` | adaptado | Minutos cobrables y costo de un audio |
| `frontend/src/ui/dates.test.ts` | `d9173102f6aa` | `d9173102f6aa` | idéntico | |
| `frontend/src/ui/dates.ts` | `c123bbed35e4` | `c123bbed35e4` | idéntico | |
| `frontend/src/ui/elapsed.test.ts` | `55a771970560` | `55a771970560` | idéntico | |
| `frontend/src/ui/elapsed.ts` | `93c8454a8dbe` | `93c8454a8dbe` | idéntico | |
| `frontend/src/ui/enterKey.ts` | `68de8430b4c7` | `68de8430b4c7` | idéntico | |
| `frontend/src/ui/hudCollapse.ts` | `6c6700f950b3` | `6c6700f950b3` | idéntico | |
| `frontend/src/ui/motion.test.ts` | `a48a53f2a0ea` | `a48a53f2a0ea` | adaptado | Sin la prueba de `Sparkline` |
| `frontend/src/ui/motion.ts` | `7d5abe9de428` | `7d5abe9de428` | idéntico | |
| `frontend/src/ui/notify.test.ts` | `26b8dacea17a` | `26b8dacea17a` | quitado | Avisos de consultas en curso |
| `frontend/src/ui/notify.ts` | `ba8aba3956c0` | `ba8aba3956c0` | quitado | Avisos de consultas en curso |
| `frontend/src/ui/select.test.ts` | `8244b48e96fb` | `8244b48e96fb` | idéntico | |
| `frontend/src/ui/select.ts` | `ee8ce2cf5468` | `ee8ce2cf5468` | idéntico | |
| `frontend/src/ui/texts.ts` | `db56dd6f14d7` | `db56dd6f14d7` | adaptado | Solo el selector de hora, las secciones y los créditos por minuto; cada fase agrega sus frases (F3: Transcribir, Audios y Casos; F4: el análisis, el diccionario y el interés en «Audios», y se quitan los avisos «llega en la F4»; F5: «Generar reporte»; F7: la nota del resumen de respaldo, la etapa «Separando hablantes», el nombre del motor, lo que dijo la IA (`INSIGHT_TEXTS`), «Volver a transcribir», el rótulo de la carpeta abierta y la corrección a mano de un renglón); F7, regla de Benji del 11-12/12/2026: ninguna frase dice cómo ni con qué se hizo algo (sin «IA», proveedor, modelo, «motor» ni costos en dinero), lo revisa `ui/texts.guard.test.tsx` |
| `frontend/src/ui/timePicker.test.ts` | `acc79a680abe` | `acc79a680abe` | idéntico | |
| `frontend/src/ui/timePicker.ts` | `0ccaf49a1fcd` | `0ccaf49a1fcd` | idéntico | |
| `frontend/src/ui/waiting.ts` | `7bedc3f14631` | `7bedc3f14631` | quitado | Espera de consultas en curso |
| `frontend/tsconfig.app.json` | `543b7b96f860` | `543b7b96f860` | idéntico | |
| `frontend/tsconfig.json` | `e8d6f7b50828` | `e8d6f7b50828` | idéntico | |
| `frontend/tsconfig.node.json` | `6c362831a268` | `6c362831a268` | idéntico | |
| `frontend/vite.config.ts` | `f83b3d7a02c8` | `f83b3d7a02c8` | adaptado | Puerto 5175 y API 8002; sin /tiles |
| `nginx/README.md` | `1f7a33a69a76` | `1f7a33a69a76` | adaptado | Puerto 8082 y sitio `transcriptor.conf`; F7: dice «ADR-0007 del localizador» |
| `nginx/encabezados-seguridad.conf.template` | `dc2f32caa5e4` | `dc2f32caa5e4` | adaptado | F3: `media-src 'self' blob:` para medir la duración del audio antes de subirlo; sin la nota del worker de MapLibre |
| `nginx/localizador.conf.template` | `17f7e7605204` | `17f7e7605204` | quitado | Renombrado a `nginx/transcriptor.conf.template`, sin /tiles/ ni el worker de MapLibre |
| `nginx/nginx.conf.template` | `4d7c6e30f37d` | `4d7c6e30f37d` | adaptado | Incluye `transcriptor.conf`; F3: su log va sin lo que sigue al «?» (la búsqueda de «Audios» puede traer parte de un nombre) |
| `nginx/proxy-api.conf.template` | `8c0b6204604a` | `8c0b6204604a` | adaptado | Puertos del transcriptor |
| `scripts/dev/base_datos.sh` | `e2b24d998d0c` | `e2b24d998d0c` | adaptado | Puerto 5434; F6: el comentario del respaldo habla de la VM |
| `scripts/dev/comun.sh` | `6ed2192bc653` | `6ed2192bc653` | adaptado | Entorno `~/.venvs/transcriptor` y datos en `/var/lib/transcriptor`; F6: la VM es de esta fase |
| `scripts/dev/instalar_wsl.sh` | `74150ae843be` | `74150ae843be` | adaptado | Puerto 5434; F6: Pango es del reporte (ADR-0006) y la VM, de la F6 |
| `scripts/dev/servicios.sh` | `0d32c0e5cc5a` | `0d32c0e5cc5a` | adaptado | Puertos propios del transcriptor; no choca con el monitor ni el localizador. F3: trabajador de la cola, carpeta de audios y tope de subida de nginx |
| `scripts/dev/verificar_copia.sh` | `0d7367e8e272` | `0d7367e8e272` | adaptado | Contra el localizador; columna «Estado» con «quitado» |

## Del monitor de noticias (F6, 09/12/2026)

El localizador no tiene scripts de servidor en su repositorio (su VM se armó a mano), así que estas piezas vienen del monitor (`monitor-noticias@7d2d1a6`, commit de copia `8d5d35c`, sin cambios) y se adaptaron en el commit siguiente. `make verificar-copia` no las revisa: compara contra el localizador.

- `scripts/servidor/README.md`: describe los archivos del transcriptor y lleva a `docs/despliegue-vm.md`.
- `scripts/servidor/monitor-noticias.service.template` → `transcriptor.service.template`: `servicios.sh up/down` como el localizador en su VM, sin depender de los PostgreSQL, Redis y nginx del sistema.
- `scripts/servidor/sudoers-monitor-noticias.template` → `sudoers-transcriptor.template`: solo manejar el servicio; los procesos son del usuario.
- `scripts/servidor/instalar_servicio.sh`: instala el servicio y los permisos, y activa «linger» (lo que tiró al PostgreSQL del localizador del 05 al 07/12/2026); sin temporizador ni `www-data`.
- `scripts/servidor/actualizar.sh`: rama `main`, a mano y con el OK de Benji; respalda la base antes de migrar y no corre si hay audios transcribiéndose.
- `docs/gateway-oraculo.md`: reescrito con la misma forma (no se copió tal cual porque trae IP internas del monitor); slug `transcriptor`, puerto 8082, subida de audios, SSE y reportes.
- No se trajeron `monitor-noticias-actualizar.service.template` ni `.timer`: en el transcriptor no hay actualización automática.

## Del monitor de noticias (F7, 14/12/2026)

Fragmentos (no archivos enteros: dependen de piezas del monitor que el transcriptor no tiene, como `Provider`, su jerarquía de errores y sus prompts) de `monitor-noticias@9e78a4f`; commits de copia: `4eabb55` `feat(transcription): cliente de OpenAI y recodificador de audio` (el cliente) y `a271371` `feat(analysis): análisis de la llamada con OpenAI y su aterrizaje` (la API de respuestas y el analista). `make verificar-copia` no los revisa. Las huellas son `sha256` de `git show 9e78a4f:<archivo>`, en sus primeras 12 cifras.

- `backend/app/adapters/providers/http.py` (último cambio `f64e847`, huella `833d851895f1`) → `backend/app/adapters/openai/client.py`: se tomaron `build_wait` (exponencial de 1 a 8 s con espera mínima tras un 429), el semáforo y la traducción por código. Se cambió: `Retry-After` (y `retry-after-ms`); falta de saldo por `error.code` en lugar de `no_credit_statuses`; multipart con campos repetidos; los mensajes y logs sin el cuerpo del error (el 401 de OpenAI repite la llave enmascarada); el cliente `httpx2` compartido en lugar de uno propio.
- `backend/app/adapters/llm/openai.py` (último cambio `a9fb195`, huella `f25f93d4f001`) → `backend/app/adapters/openai/responses.py` y `backend/app/adapters/analysis/openai.py`: se tomaron `request_body` (ahora con `instructions`, `store: false` y `effort` configurable), `output_text`, `usage_of` (más las fichas de razonamiento) y el ciclo de `_complete` (2 intentos con el error de validación). Se agregó: `refusal_of`, `incomplete_reason` y el reintento con más fichas si la respuesta se cortó.
- `backend/app/adapters/llm/common.py` (último cambio `6824d6f`, huella `a065095e32fa`) → `backend/app/adapters/openai/responses.py`: `RETRY_NOTE` y `RETRY_ERROR_CHARS`, idénticos.
