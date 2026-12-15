/**
 * Componente raíz: encabezado, menú de secciones a la izquierda y la pantalla activa.
 *
 * Sigue la forma de `App.tsx` del localizador (y este, la del monitor de
 * noticias), con cinco pestañas: «Transcribir» (subir un audio y ver su
 * texto y análisis), «Audios» (el historial), «Casos» (carpetas de audios),
 * «Diccionario» (temas y claves) y «Accesos» (personas, llaves, créditos y
 * bitácora; solo superusuarios). La pestaña vive en la URL
 * (#/transcribir, #/audios, …) para que se pueda recargar sin perderla; en
 * «Audios» y «Casos» puede llevar el id de lo abierto (#/audios/12,
 * #/casos/3; `ui/route.ts`). Al cambiar de pantalla, la página vuelve
 * arriba y, si el navegador puede, la nueva entra con una transición de
 * vista corta (F7, `ui/viewTransition.ts`). No hace llamadas HTTP.
 *
 * Sin globo ni estrellas (Benji, 09/12/2026): el fondo es el de Oráculo, la
 * cuadrícula tenue sobre negro, en todas las pantallas.
 *
 * Acceso (ADR-0042 y ADR-0043 del monitor): sin sesión se ve el aviso de que
 * el acceso lo da Oráculo (o «Entrar», si el servidor tiene PASSWORD_LOGIN).
 * Con sesión, solo las pestañas que el servidor da al rol en `/auth/me`.
 *
 * Forma de Oráculo core (ADR-0108 del monitor): a la izquierda su logo,
 * «ORÁCULO» y la etiqueta del módulo; la sesión a la derecha.
 *
 * Con sesión, todo va dentro de `LiveUpdatesProvider`: una sola conexión de
 * avisos en vivo por pestaña mantiene al día la cola de audios, las carpetas
 * y el diccionario sin recargar.
 */
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';

import oraculoIcon from './assets/brand/oraculo-icon.svg';
import { AccessPage } from './components/Access/AccessPage';
import { AudiosPage } from './components/Audios/AudiosPage';
import { CasesPage } from './components/Cases/CasesPage';
import { DictionaryPage } from './components/Dictionary/DictionaryPage';
import { GatewayNotice } from './components/Auth/GatewayNotice';
import { LoginScreen } from './components/Auth/LoginScreen';
import { UserCapsule } from './components/Auth/UserCapsule';
import { LiveUpdatesProvider } from './components/LiveUpdatesProvider';
import { TranscribePage } from './components/Transcribe/TranscribePage';
import { HudDock, type HudDockItem } from './components/ui/HudDock';
import { useAppConfig } from './hooks/useAppConfig';
import { useMe } from './hooks/useAuth';
import { safeOraculoUrl } from './services/appConfig';
import type { Me, Section } from './services/auth';
import { prefersReducedMotion } from './ui/motion';
import { parseRoute, type Route } from './ui/route';
import { swapWithTransition } from './ui/viewTransition';

// Cada sección con su icono y el nombre que cabe debajo de él en el menú.
const ALL_TABS: HudDockItem<Section>[] = [
  { id: 'transcribir', label: 'Transcribir', short: 'Transcribir', icon: 'graphic_eq' },
  { id: 'audios', label: 'Audios', short: 'Audios', icon: 'library_music' },
  { id: 'casos', label: 'Casos', short: 'Casos', icon: 'folder_shared' },
  { id: 'diccionario', label: 'Diccionario', short: 'Diccionario', icon: 'menu_book' },
  { id: 'accesos', label: 'Accesos', short: 'Accesos', icon: 'manage_accounts' },
];

/** Las secciones que el rol permite (lo dice el servidor en `/auth/me`). */
function tabsFor(me: Me): HudDockItem<Section>[] {
  return ALL_TABS.filter((t) => me.sections.includes(t.id));
}

/** La pantalla del `#`. Cualquier pestaña que el rol no tenga lleva a «Transcribir». */
function routeFromHash(me: Me): Route {
  return parseRoute(
    window.location.hash,
    tabsFor(me).map((t) => t.id),
  );
}

/**
 * La marca de Oráculo core: su logo, «ORÁCULO» y la etiqueta del módulo. Si
 * el servidor tiene ORACULO_URL, el logo regresa al Hub de Oráculo.
 */
function OraculoBrand() {
  const url = safeOraculoUrl(useAppConfig().data?.oraculo_url);
  const logo = (
    <>
      <span className="oraculo-icon-box" aria-hidden="true">
        <img src={oraculoIcon} alt="" width="50" height="50" />
      </span>
      <span className="oraculo-logo-text">Oráculo</span>
    </>
  );
  return (
    <div className="marca-encabezado flex min-w-0 items-center gap-3">
      {url ? (
        <a
          href={url}
          className="oraculo-logo"
          aria-label="Regresar a Oráculo"
          title="Regresar al sistema principal de Oráculo"
        >
          {logo}
        </a>
      ) : (
        <span className="oraculo-logo">{logo}</span>
      )}
      <h1 className="hud-chip">Transcriptor</h1>
    </div>
  );
}

/** Mientras se sabe si hay sesión: el fondo de Oráculo, sin nada encima. */
function Gate({ children }: { children?: ReactNode }) {
  return <div className="fondo-oraculo relative h-dvh font-sans text-slate-100">{children}</div>;
}

/**
 * Sin sesión: el aviso de que el acceso lo da Oráculo. El formulario de
 * usuario y contraseña solo sale si el servidor lo tiene prendido
 * (`PASSWORD_LOGIN`) y no se entró por Oráculo.
 */
function SignIn() {
  const config = useAppConfig();
  // Mientras se sabe por dónde se entró, el fondo solo, sin un formulario
  // que luego desaparezca. Si la configuración falla, se ofrece entrar.
  if (config.isPending) return null;
  const withPassword = config.data?.password_login === true && !config.data.via_gateway;
  return withPassword ? <LoginScreen /> : <GatewayNotice />;
}

export function App() {
  const me = useMe();
  if (me.isPending) return <Gate />;
  if (me.error) {
    return (
      <Gate>
        <p role="alert" className="relative z-10 p-8 text-center text-sm text-rose-300">
          {me.error.message}
        </p>
      </Gate>
    );
  }
  if (!me.data) {
    return (
      <Gate>
        <SignIn />
      </Gate>
    );
  }
  // key: al cambiar de persona se monta todo de nuevo (nada de la anterior).
  return <Transcriptor key={me.data.username} me={me.data} />;
}

function Transcriptor({ me }: { me: Me }) {
  const oraculoUrl = safeOraculoUrl(useAppConfig().data?.oraculo_url);
  const tabs = tabsFor(me);
  const [route, setRoute] = useState<Route>(() => routeFromHash(me));
  const main = useRef<HTMLElement>(null);
  const tab = route.section;

  useEffect(() => {
    const onHashChange = () => {
      const next = routeFromHash(me);
      const swap = () => {
        // flushSync: la transición de vista toma la foto de la pantalla
        // nueva en cuanto esto vuelve, así que React tiene que haberla
        // dibujado ya.
        flushSync(() => {
          setRoute(next);
        });
        // Otra pantalla empieza arriba (si no, se quedaba a media página).
        if (main.current) main.current.scrollTop = 0;
      };
      // F7 (3.7): con transición si el navegador la tiene y no se pidió
      // reducir el movimiento; si no, inmediato como antes.
      swapWithTransition(swap, prefersReducedMotion());
    };
    window.addEventListener('hashchange', onHashChange);
    return () => {
      window.removeEventListener('hashchange', onHashChange);
    };
  }, [me]);

  return (
    // Avisos en vivo: lo que cambia en el servidor (un audio que avanzó en la
    // cola, una carpeta, el diccionario) aparece sin recargar.
    <LiveUpdatesProvider>
      <div className="fondo-oraculo relative h-dvh font-sans text-slate-100">
        {/* El encabezado de Oráculo, igual que en el localizador: la marca a
          la izquierda, la sesión a la derecha y el menú de secciones (HudDock). */}
        <header className="encabezado entrada-encabezado pointer-events-none absolute inset-x-0 top-0 z-30 flex h-[var(--header-h)] items-center px-3 sm:px-5">
          <div className="flex w-full min-w-0 items-center gap-2 sm:gap-5">
            <div className="pointer-events-auto min-w-0 shrink">
              <OraculoBrand />
            </div>
            <div className="flex min-w-0 flex-1 justify-center *:pointer-events-auto">
              <HudDock items={tabs} active={tab} label="Secciones" exitHref={oraculoUrl} />
            </div>
            <div className="pointer-events-auto shrink-0">
              <UserCapsule me={me} />
            </div>
          </div>
        </header>
        {/* Debajo del encabezado y a la derecha del menú. */}
        <main
          ref={main}
          data-seccion={tab}
          className="absolute inset-x-0 top-[var(--header-h)] bottom-0 overflow-auto pb-16 pl-[var(--dock-w)]"
        >
          {tab === 'transcribir' && <TranscribePage />}
          {tab === 'audios' && <AudiosPage audioId={route.id} />}
          {tab === 'casos' && <CasesPage caseId={route.id} />}
          {tab === 'diccionario' && <DictionaryPage />}
          {tab === 'accesos' && <AccessPage />}
        </main>
      </div>
    </LiveUpdatesProvider>
  );
}
