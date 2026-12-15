# nginx/

Configuración del nginx propio del módulo, el punto de entrada único: <http://localhost:8082>.

A diferencia del monitor de noticias, este nginx **no es el del sistema**. `make up` arranca su propio proceso con el usuario de Linux, para que el `make down` del monitor (que apaga `service nginx`) no lo afecte. Las configuraciones se generan en cada arranque en `~/.local/state/transcriptor/nginx/`.

| Ruta | Qué sirve |
|---|---|
| `/` | El frontend compilado (`frontend/dist`). |
| `/api/v1/events` | Los avisos en vivo (Server-Sent Events, ADR-0007 del localizador): sin búfer ni gzip y con 300 s de espera, para que cada aviso llegue al momento. |
| `/api/` | Reenvía a la API (uvicorn en `127.0.0.1:API_PORT`, 8002 en desarrollo). |
| `/tiles/` | Los PMTiles de `geodata/output/`, con soporte de peticiones Range. |

| Plantilla | Qué es |
|---|---|
| `nginx.conf.template` | La configuración principal: PID, logs y temporales en carpetas propias. |
| `transcriptor.conf.template` | El sitio. Viene del monitor (docs/piezas-del-monitor.md), sin el *mount* `/noticias/` ni las rutas largas de 240 s. |
| `proxy-api.conf.template` | Cómo se reenvía cada petición a la API: Host, IP real y encabezados `X-Oraculo-*`. |
| `encabezados-seguridad.conf.template` | Encabezados de seguridad, incluidos en cada bloque que los necesita. |

`make up` reemplaza las marcas `__PROJECT_ROOT__`, `__CONF_DIR__`, `__RUN_DIR__`, `__API_PORT__`, `__LISTEN__`, `__SENDFILE__` y `__GATEWAY_*__`.

## Detrás del gateway de Oráculo

Igual que en el monitor (sus ADR-0119 y 0123). Dos variables del `.env` lo controlan:

| Variable | Qué hace |
|---|---|
| `ORACULO_GATEWAY_IPS` | IP del proxy de Oráculo (separadas por espacio). Solo a ellas se les cree la IP real del analista (`X-Forwarded-For`) y los encabezados `X-Oraculo-*`; a cualquier otro se le borran. |
| `GATEWAY_ONLY` | `si`: solo entran el gateway y la propia máquina; los demás reciben 403. `no` (por defecto): sigue el acceso directo. |

Para revisar la configuración generada: `make up` corre `nginx -t` antes de arrancar y se detiene si hay errores.
