/**
 * Configuración de Vite (servidor de desarrollo y build) y de Vitest.
 *
 * Viene del monitor de noticias (docs/piezas-del-monitor.md). En desarrollo,
 * las peticiones a /api se reenvían a la API que corre en Ubuntu (WSL) y las
 * de /tiles al nginx del módulo; Windows los ve en localhost gracias al
 * reenvío de puertos de WSL2. A /tiles no se le pasan las cookies del
 * navegador. En producción, nginx hace ese papel (nginx/).
 *
 * Los puertos se leen del mismo .env que usa `make up` (raíz del repositorio),
 * así no quedan escritos dos veces: el monitor usa 8000, 8080 y 5173.
 */
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';

// Puerto del servidor de Vite. 5173 es el del monitor: con strictPort los dos
// pueden correr a la vez sin que Vite elija otro puerto en silencio.
const DEV_SERVER_PORT = 5174;
// Valores de .env.example, por si todavía no existe .env (por ejemplo, en pruebas).
const DEFAULT_API_PORT = '8001';
const DEFAULT_NGINX_LISTEN = '127.0.0.1:8081';
const DEFAULT_NGINX_PORT = '8081';

export default defineConfig(({ mode }) => {
  // '' = todas las variables, no solo las VITE_*: solo se leen aquí, en Node;
  // ninguna llega al código del navegador.
  const env = loadEnv(mode, '..', '');
  const apiPort = env.API_PORT || DEFAULT_API_PORT;
  // NGINX_LISTEN puede ser «127.0.0.1:8081», «8081» o llevar opciones después.
  const nginxPort =
    (env.NGINX_LISTEN || DEFAULT_NGINX_LISTEN).split(' ')[0].split(':').pop() ?? DEFAULT_NGINX_PORT;
  return {
    // Rutas relativas en el build: la pantalla funciona igual en la raíz
    // (acceso directo) que detrás del gateway de Oráculo, que no reescribe las
    // URLs metidas en el JavaScript (ADR-0119 del monitor).
    base: './',
    plugins: [react(), tailwindcss()],
    server: {
      port: DEV_SERVER_PORT,
      strictPort: true,
      proxy: {
        '/api': { target: `http://localhost:${apiPort}`, changeOrigin: false },
        // Teselas, fuentes y sprite: los sirve nginx con soporte de Range.
        '/tiles': {
          target: `http://localhost:${nginxPort}`,
          changeOrigin: false,
          // Sin cookies: las teselas son públicas y no las usan. El navegador
          // manda a localhost las cookies de cualquier otro proyecto que corra
          // ahí; con muchas, el encabezado pasa de los 8 KB que nginx acepta
          // por omisión (large_client_header_buffers) y responde 400, y el
          // globo queda sin mapa (02/12/2026).
          configure: (proxy) => {
            proxy.on('proxyReq', (proxyReq) => {
              proxyReq.removeHeader('cookie');
            });
          },
        },
      },
    },
    test: {
      environment: 'node',
      include: ['src/**/*.test.{ts,tsx}'],
    },
  };
});
