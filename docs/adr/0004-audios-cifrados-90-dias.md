# ADR-0004: Audios cifrados en disco, borrados a los 90 días

- **Estado:** aceptado (09/12/2026). Benji: «retención 90 días».
- **Fase:** F3.

## Contexto

Los audios son de investigaciones penales. Hay que guardarlos para escucharlos junto al texto, pero no para siempre, y nadie que copie el disco o un respaldo debería poder oírlos.

## Decisión

- **Cifrado:** cada audio se guarda en `AUDIO_DIR` con AES-256-GCM (la misma técnica de `secret_box`, copiada del localizador). La llave se deriva con HKDF de `AUDIO_KEY`, un secreto propio del `.env`, distinto de la pimienta de las llaves. El archivo en disco se nombra con un identificador al azar, nunca con el nombre original. Ese identificador va como dato asociado del cifrado: un archivo copiado encima de otro no se descifra.
- **La llave:** `make up` genera `AUDIO_KEY` al azar si el `.env` la trae vacía. En el servidor (`APP_ENV=production`) la API no arranca sin ella; solo en desarrollo hay una llave fija de respaldo (implementado en la F3, `app/adapters/storage/audio_vault.py`).
- **Lectura:** solo por la API, con sesión y RLS (el dueño, quien tenga la carpeta compartida o un superusuario). Cada vez que se escucha queda en la bitácora.
- **Borrado:** el trabajador revisa cada hora (`WORKER_PURGE_MINUTES`) y borra el archivo de los audios con más de `AUDIO_RETENTION_DAYS` (90). La fila del audio, su texto, su análisis y su reporte se quedan; la pantalla dice «Audio borrado por antigüedad».
- **Tope de tamaño:** `AUDIO_MAX_MB` (empieza en 100 MB) y `AUDIO_MAX_MINUTES` (empieza en 30), revisados en el servidor y en nginx.

## Alternativas consideradas

- **Sin cifrar, con permisos de carpeta:** más simple, pero un respaldo copiado se podría escuchar.
- **Guardar el audio en PostgreSQL:** los respaldos de la base crecerían con cada audio y el borrado a los 90 días no liberaría espacio sin `VACUUM FULL`.

## Consecuencias

- Perder `AUDIO_KEY` es perder los audios guardados (el texto sigue). Va en el respaldo del `.env`, aparte de los audios.
- El disco de la VM se dimensiona para 90 días de audio, no para siempre.
