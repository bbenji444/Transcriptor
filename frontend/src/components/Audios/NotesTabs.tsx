/**
 * Las pestañas de las notas de un audio (rediseño del 16/12/2026, al estilo
 * de Fireflies): «Resumen», «Fiscalía» y «Detalle», con la misma barra de
 * luz que se desliza de las pestañas del encabezado (`hud-tabs`).
 *
 * A diferencia de `HudTabs` (copia del localizador, enlaces con `#/ruta`),
 * estas cambian lo que se ve dentro de la misma página: son botones con
 * `role="tab"` y las flechas del teclado pasan de una a otra.
 *
 * Lo usa `AudioView`. No hace: no dibuja el contenido de cada pestaña.
 */
import { type CSSProperties, type KeyboardEvent, useLayoutEffect, useRef, useState } from 'react';

import { notesTabIds } from '../../ui/notesTabs';
import { DecodeText } from '../ui/DecodeText';

export interface NotesTab<T extends string> {
  id: T;
  label: string;
  /** Una cuenta chica junto al nombre (por ejemplo, cuántos temas); sin ella, nada. */
  count?: number;
}

interface NotesTabsProps<T extends string> {
  tabs: readonly NotesTab<T>[];
  active: T;
  onSelect: (id: T) => void;
  /** Prefijo de los `id`: la pestaña es `<prefijo>-tab-<id>` y su panel `<prefijo>-panel-<id>`. */
  idPrefix: string;
  /** Nombre de las pestañas, para el lector de pantalla. */
  label: string;
}

export function NotesTabs<T extends string>({
  tabs,
  active,
  onSelect,
  idPrefix,
  label,
}: NotesTabsProps<T>) {
  const listRef = useRef<HTMLDivElement>(null);
  const [hovered, setHovered] = useState<T | null>(null);
  const [bar, setBar] = useState({ x: 0, w: 0 });
  const target = hovered ?? active;

  // Se mide antes de pintar para que la barra no aparezca en el lugar viejo.
  useLayoutEffect(() => {
    const list = listRef.current;
    const tab = list?.querySelector<HTMLElement>(`[data-tab="${target}"]`);
    if (!list || !tab) return;
    const measure = () => {
      setBar({ x: tab.offsetLeft, w: tab.offsetWidth });
    };
    measure();
    // Orbitron llega después del primer dibujo y cambia el ancho de cada pestaña.
    let alive = true;
    if ('fonts' in document) {
      void document.fonts.ready.then(() => {
        if (alive) measure();
      });
    }
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    observer?.observe(list);
    return () => {
      alive = false;
      observer?.disconnect();
    };
  }, [target, tabs]);

  // Flechas, Inicio y Fin pasan de pestaña (el patrón de pestañas de la WAI).
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = tabs.findIndex((tab) => tab.id === active);
    const moves: Partial<Record<string, number>> = {
      ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index - 1 + tabs.length) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    const next = moves[event.key];
    const tab = next === undefined ? undefined : tabs[next];
    if (!tab) return;
    event.preventDefault();
    onSelect(tab.id);
    listRef.current?.querySelector<HTMLElement>(`[data-tab="${tab.id}"]`)?.focus();
  };

  const style = {
    '--tab-x': `${String(bar.x)}px`,
    '--tab-w': `${String(bar.w)}px`,
  } as CSSProperties;
  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label={label}
      className="hud-tabs tr-notas-tabs"
      style={style}
      onKeyDown={onKeyDown}
      onMouseLeave={() => {
        setHovered(null);
      }}
    >
      {tabs.map((tab) => {
        const ids = notesTabIds(idPrefix, tab.id);
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            id={ids.tab}
            type="button"
            role="tab"
            data-tab={tab.id}
            aria-selected={selected}
            aria-controls={ids.panel}
            tabIndex={selected ? 0 : -1}
            className="hud-tab tr-notas-tab"
            onClick={() => {
              onSelect(tab.id);
            }}
            onMouseEnter={() => {
              setHovered(tab.id);
            }}
          >
            <DecodeText text={tab.label} />
            {tab.count !== undefined && tab.count > 0 && (
              <span className="tr-notas-cuenta">{tab.count}</span>
            )}
          </button>
        );
      })}
      <span aria-hidden="true" className="hud-tabs-bar" />
    </div>
  );
}
