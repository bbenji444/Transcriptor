/**
 * Selector de hora de la consola táctica (F7, 01/12/2026).
 *
 * Reemplaza al `<input type="time">`: su lista la dibuja el navegador y no se
 * puede estilizar (Benji: «está horrible», salía gris como de Windows). Es
 * pieza nueva: el monitor tampoco tiene una (su `ScheduleForm` usa el campo
 * del navegador). Sigue a `HudSelect` y `HudDatePicker`:
 * - el campo es el mismo de los desplegables (`.hud-select`), con la hora en
 *   Orbitron;
 * - el selector se despliega desde el campo con escala y opacidad, con los
 *   corchetes cian de los paneles, hacia abajo o hacia arriba según quepa;
 * - dos columnas, horas (00–23) y minutos (de 5 en 5), que se desplazan
 *   suave hasta centrar la elegida bajo una banda de luz.
 *
 * Girar la rueda o arrastrar una columna también elige: al quedarse quieta
 * cuenta la que quedó al centro, y «Listo» toma lo que se ve (Benji,
 * 04/12/2026). Lo que pasa bajo la banda mientras una columna se desliza
 * sola hacia lo elegido con el teclado o el mouse no cuenta: Enter o
 * «Listo» a medio camino toman lo elegido. `placeholder` y `doneLabel` cambian «--:--» y «Listo» (en
 * «Horas fijas»: «+ Hora» y «Agregar»).
 *
 * Mouse: tocar una hora pasa a los minutos; tocar un minuto elige y cierra.
 * Teclado (patrón «listbox» de ARIA en cada columna): arriba y abajo mueven,
 * RePág y AvPág saltan, Inicio y Fin van a la orilla, izquierda y derecha
 * cambian de columna, escribir cifras salta («1», «4» → 14), Enter elige y
 * Escape cierra sin cambiar. Con «reducir movimiento» nada se desliza.
 *
 * Al cerrarse se encoge y se apaga en su lugar (`TIME_PICKER_CLOSE_MS`):
 * mientras tanto ya no es ventana (sin rol, escondido al lector de pantalla,
 * `inert` y sin recibir el mouse); el valor ya se eligió. Con «reducir movimiento» se va de
 * golpe.
 *
 * Se dibuja en `document.body` (portal) para que no lo recorte ningún panel.
 * Lo usa el formulario de búsquedas automáticas (`AutomaticForm`).
 *
 * No hace: no guarda el valor (lo recibe y avisa con `onChange`) ni revisa
 * el horario (eso es de `Deliveries/schedule.ts`).
 */
import {
  type CSSProperties,
  type KeyboardEvent,
  type RefObject,
  type UIEvent,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import { createPortal } from 'react-dom';

import { prefersReducedMotion } from '../../ui/motion';
import { TEXTS } from '../../ui/texts';
import {
  clampIndex,
  DEFAULT_MINUTE_STEP,
  DEFAULT_TIME,
  formatTime,
  hourOptions,
  minuteOptions,
  parseTime,
  PICKER_WIDTH,
  type PickerPlacement,
  pickerPlacement,
  type TimeParts,
  twoDigits,
} from '../../ui/timePicker';
import { Icon } from './Icon';

interface HudTimePickerProps {
  /** `HH:MM` de 24 h, o vacío si no hay hora. */
  value: string;
  onChange: (value: string) => void;
  /** Nombre del campo para el lector de pantalla («Hora nueva»). */
  label: string;
  id?: string;
  disabled?: boolean;
  /** De cuántos en cuántos minutos (5 si no se dice). */
  minuteStep?: number;
  className?: string;
  /** Lo que dice el campo sin hora («--:--» si no se dice; «+ Hora» al agregar). */
  placeholder?: string;
  /** El botón que elige («Listo» si no se dice; «Agregar» al agregar). */
  doneLabel?: string;
}

type Column = 'hour' | 'minute';

// Lo escrito para saltar a una cifra se olvida tras esta pausa (la misma de
// `HudSelect`, como en un <select>).
const TYPEAHEAD_RESET_MS = 600;
// RePág y AvPág: una vista de la columna (se ven 5 renglones; salta 4 para
// que el último de antes siga a la vista como referencia).
const PAGE_STEP = 4;
// Inicio y Fin: más que cualquier columna, para llegar a la orilla.
const EDGE_STEP = 100;
const KEY_STEP: Readonly<Record<string, number>> = {
  ArrowDown: 1,
  ArrowUp: -1,
  PageDown: PAGE_STEP,
  PageUp: -PAGE_STEP,
  Home: -EDGE_STEP,
  End: EDGE_STEP,
};

// Tras esta pausa sin desplazarse, la columna quedó quieta: la opción que
// quedó bajo la banda de luz es la elegida (Benji, 04/12/2026: giraba la
// rueda a las 11:30, tocaba «Listo» y se quedaba en 09:00).
const SCROLL_SETTLE_MS = 120;
// Un desplazamiento suave termina en una posición con decimales: a menos de
// un píxel de su destino ya llegó.
const CENTERED_TOLERANCE_PX = 1;

/** Lo que dura la salida del selector (la de `desplegable-sale` en desplegables.css). */
export const TIME_PICKER_CLOSE_MS = 160;

/**
 * La opción que quedó al centro de una columna (bajo la banda de luz).
 *
 * Args:
 *   list: La columna.
 *
 * Returns:
 *   Su índice, o `null` si la columna no tiene tamaño (sin dibujar, como en
 *   jsdom): entonces vale lo que ya estaba elegido.
 */
function centeredIndex(list: HTMLElement | null): number | null {
  if (!list) return null;
  const box = list.getBoundingClientRect();
  if (box.height === 0) return null;
  const middle = box.top + box.height / 2;
  let best: number | null = null;
  let distance = Number.POSITIVE_INFINITY;
  Array.from(list.children).forEach((child, index) => {
    const row = child.getBoundingClientRect();
    const gap = Math.abs(row.top + row.height / 2 - middle);
    if (gap < distance) {
      distance = gap;
      best = index;
    }
  });
  return best;
}

/** La hora que se propone al abrir: la del campo o la de inicio de jornada. */
function startingParts(value: string): TimeParts {
  return parseTime(value) ?? parseTime(DEFAULT_TIME) ?? { hour: 0, minute: 0 };
}

/**
 * Centra la opción activa en su columna: suave si ya estaba abierto; de
 * golpe al abrir o con «reducir movimiento».
 *
 * Returns:
 *   Hasta dónde se desliza si el desplazamiento es suave (todavía va en
 *   camino), o `null` si ya quedó en su lugar.
 */
function centerActive(list: HTMLElement | null, index: number, smooth: boolean): number | null {
  const item = list?.children[index] as HTMLElement | undefined;
  if (!list || !item) return null;
  // En las orillas la columna no puede pasar de su principio ni de su final.
  const centered = item.offsetTop - (list.clientHeight - item.offsetHeight) / 2;
  const top = Math.min(Math.max(centered, 0), list.scrollHeight - list.clientHeight);
  // jsdom no implementa `scrollTo` en elementos.
  if (typeof list.scrollTo !== 'function') {
    list.scrollTop = top;
    return null;
  }
  const glide = smooth && !prefersReducedMotion();
  list.scrollTo({ top, behavior: glide ? 'smooth' : 'auto' });
  return glide && Math.abs(list.scrollTop - top) > CENTERED_TOLERANCE_PX ? top : null;
}

export function HudTimePicker({
  value,
  onChange,
  label,
  id,
  disabled = false,
  minuteStep = DEFAULT_MINUTE_STEP,
  className = '',
  placeholder = TEXTS.timePickerEmpty,
  doneLabel = TEXTS.timePickerDone,
}: HudTimePickerProps) {
  const autoId = useId();
  const dialogId = `${autoId}-hora`;
  const optionId = (column: Column, index: number) => `${autoId}-${column}-${String(index)}`;
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const hourRef = useRef<HTMLUListElement>(null);
  const minuteRef = useRef<HTMLUListElement>(null);
  const typed = useRef({ text: '', at: 0 });
  // Una espera por columna: girar los minutos no cancela la de las horas.
  const scrollTimers = useRef<Partial<Record<Column, number>>>({});
  // El primer centrado tras abrir va de golpe; los siguientes, suaves.
  const settled = useRef(false);
  // A dónde va cada columna mientras se desliza sola (al elegir con el
  // teclado o el mouse). Ese desplazamiento no es la rueda: lo que pasa bajo
  // la banda a medio camino no cuenta (04/12/2026: «1», «4» y Enter de
  // inmediato guardaba la hora de antes, la que aún estaba al centro).
  const gliding = useRef<Partial<Record<Column, number>>>({});
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState<PickerPlacement | null>(null);
  // Dónde estaba al cerrarse, mientras dura su salida; `null` sin salida.
  const [leaving, setLeaving] = useState<PickerPlacement | null>(null);
  const leaveTimer = useRef<number | undefined>(undefined);
  const [draft, setDraft] = useState<TimeParts>(() => startingParts(value));
  const [column, setColumn] = useState<Column>('hour');
  const chosen = parseTime(value);
  const hours = hourOptions();
  const minutes = minuteOptions(minuteStep, draft.minute);
  const hourIndex = hours.indexOf(draft.hour);
  const minuteIndex = minutes.indexOf(draft.minute);

  const close = useCallback(() => {
    if (open && place && !prefersReducedMotion()) {
      setLeaving(place);
      window.clearTimeout(leaveTimer.current);
      leaveTimer.current = window.setTimeout(() => {
        setLeaving(null);
      }, TIME_PICKER_CLOSE_MS);
    }
    setOpen(false);
    setPlace(null);
    settled.current = false;
  }, [open, place]);
  useEffect(
    () => () => {
      window.clearTimeout(leaveTimer.current);
    },
    [],
  );
  const openPicker = () => {
    if (disabled) return;
    window.clearTimeout(leaveTimer.current);
    setLeaving(null);
    setDraft(startingParts(value));
    setColumn('hour');
    setOpen(true);
  };
  const cancel = () => {
    close();
    triggerRef.current?.focus();
  };
  const commit = (parts: TimeParts) => {
    const next = formatTime(parts);
    if (next !== value) onChange(next);
    close();
    triggerRef.current?.focus();
  };

  // Se coloca antes de pintar, junto al campo; y otra vez si algo se mueve.
  useLayoutEffect(() => {
    if (!open) return;
    const reposition = () => {
      const trigger = triggerRef.current;
      if (!trigger) return;
      setPlace(
        pickerPlacement(trigger.getBoundingClientRect(), {
          width: window.innerWidth,
          height: window.innerHeight,
        }),
      );
    };
    // Desplazar una columna no mueve el campo: recolocar ahí haría brincar
    // la lista (lo que le pasó a `HudSelect` el 18/11/2026).
    const onScroll = (event: Event) => {
      if (!panelRef.current?.contains(event.target as Node)) reposition();
    };
    reposition();
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', reposition);
    return () => {
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', reposition);
    };
  }, [open]);

  // Clic fuera del campo y del selector: se cierra sin cambiar.
  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || panelRef.current?.contains(target)) return;
      close();
    };
    document.addEventListener('pointerdown', onPointerDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
    };
  }, [open, close]);

  // La columna en turno tiene el foco del navegador.
  useEffect(() => {
    if (!open || !place) return;
    const list: RefObject<HTMLUListElement | null> = column === 'hour' ? hourRef : minuteRef;
    list.current?.focus({ preventScroll: true });
  }, [open, place, column]);

  // La hora y el minuto elegidos quedan al centro, bajo la banda de luz.
  useEffect(() => {
    if (!open || !place) return;
    const smooth = settled.current;
    gliding.current = {
      hour: centerActive(hourRef.current, hourIndex, smooth) ?? undefined,
      minute: centerActive(minuteRef.current, minuteIndex, smooth) ?? undefined,
    };
    settled.current = true;
  }, [open, place, hourIndex, minuteIndex]);

  const setPart = (part: Column, index: number) => {
    const options = part === 'hour' ? hours : minutes;
    const picked = options[index];
    if (picked === undefined) return;
    setDraft((current) =>
      part === 'hour' ? { ...current, hour: picked } : { ...current, minute: picked },
    );
  };

  // La que quedó bajo la banda, o `null` si la columna va deslizándose sola
  // hacia la elegida (entonces vale la elegida).
  const userCentered = (part: Column): number | null =>
    gliding.current[part] === undefined
      ? centeredIndex(part === 'hour' ? hourRef.current : minuteRef.current)
      : null;

  // La hora como se ve en las columnas: si se giró la rueda y se toca
  // «Listo» antes de que se asiente, vale lo que quedó bajo la banda.
  const settledDraft = (): TimeParts => {
    const hour = userCentered('hour');
    const minute = userCentered('minute');
    return {
      hour: hour === null ? draft.hour : (hours[hour] ?? draft.hour),
      minute: minute === null ? draft.minute : (minutes[minute] ?? draft.minute),
    };
  };

  // Girar la rueda (o arrastrar con el dedo) también elige: al quedarse
  // quieta, la que quedó al centro.
  const onColumnScroll = (part: Column) => (event: UIEvent<HTMLUListElement>) => {
    const target = gliding.current[part];
    if (target !== undefined) {
      // Se desliza sola: al llegar deja de hacerlo; no es la rueda.
      if (Math.abs(event.currentTarget.scrollTop - target) <= CENTERED_TOLERANCE_PX) {
        gliding.current[part] = undefined;
      }
      return;
    }
    window.clearTimeout(scrollTimers.current[part]);
    scrollTimers.current[part] = window.setTimeout(() => {
      const index = centeredIndex(part === 'hour' ? hourRef.current : minuteRef.current);
      const active = part === 'hour' ? hourIndex : minuteIndex;
      if (index !== null && index !== active) setPart(part, index);
    }, SCROLL_SETTLE_MS);
  };
  const takeOver = (part: Column) => () => {
    gliding.current[part] = undefined;
  };
  useEffect(() => {
    const timers = scrollTimers.current;
    return () => {
      Object.values(timers).forEach((timer) => {
        window.clearTimeout(timer);
      });
    };
  }, []);

  // `now` es la hora de la tecla (`event.timeStamp`): así no se lee el reloj
  // mientras se dibuja.
  const typeahead = (part: Column, key: string, now: number) => {
    const text = now - typed.current.at < TYPEAHEAD_RESET_MS ? typed.current.text + key : key;
    typed.current = { text, at: now };
    // Dos cifras a lo más: con una tercera se empieza de nuevo.
    const query = text.length > 2 ? key : text;
    typed.current.text = query;
    const options = (part === 'hour' ? hours : minutes).map(twoDigits);
    // Primero la que empieza así («1» → 10, «14» → 14); si no hay, la cifra
    // sola con su cero («7» → 07).
    let found = options.findIndex((option) => option.startsWith(query));
    if (found < 0) found = options.indexOf(twoDigits(Number(query)));
    if (found >= 0) setPart(part, found);
  };

  const onColumnKey = (part: Column) => (event: KeyboardEvent<HTMLUListElement>) => {
    const step = KEY_STEP[event.key];
    const index = part === 'hour' ? hourIndex : minuteIndex;
    const count = part === 'hour' ? hours.length : minutes.length;
    if (step !== undefined) {
      event.preventDefault();
      setPart(part, clampIndex(index, step, count));
    } else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
      event.preventDefault();
      setColumn(event.key === 'ArrowRight' ? 'minute' : 'hour');
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      commit(settledDraft());
    } else if (event.key === 'Escape') {
      event.preventDefault();
      cancel();
    } else if (/^\d$/.test(event.key)) {
      event.preventDefault();
      typeahead(part, event.key, event.timeStamp);
    }
  };

  const placeStyle = (at: PickerPlacement): CSSProperties => ({
    left: at.left,
    width: PICKER_WIDTH,
    top: at.top,
    bottom: at.bottom,
  });
  // Abierto, donde se colocó; cerrándose, donde estaba.
  const shown = open ? place : leaving;
  const closing = !open && leaving !== null;
  // React 18 no conoce `inert`: se pone a mano para que la sombra no tome el foco.
  useEffect(() => {
    panelRef.current?.toggleAttribute('inert', closing);
  }, [closing]);

  const renderColumn = (part: Column) => {
    const options = part === 'hour' ? hours : minutes;
    const active = part === 'hour' ? hourIndex : minuteIndex;
    return (
      <div className="hud-hora-pista" data-turno={column === part || undefined}>
        <ul
          ref={part === 'hour' ? hourRef : minuteRef}
          role="listbox"
          tabIndex={0}
          aria-label={part === 'hour' ? TEXTS.timePickerHours : TEXTS.timePickerMinutes}
          aria-activedescendant={active >= 0 ? optionId(part, active) : undefined}
          className="hud-hora-columna"
          onKeyDown={onColumnKey(part)}
          onScroll={onColumnScroll(part)}
          // La rueda, el dedo o la barra toman la columna aunque vaya
          // deslizándose sola: desde ahí cuenta lo que quede al centro.
          onWheel={takeOver(part)}
          onTouchStart={takeOver(part)}
          onPointerDown={(event) => {
            if (event.target === event.currentTarget) takeOver(part)();
          }}
          onFocus={() => {
            setColumn(part);
          }}
        >
          {options.map((option, index) => (
            <li
              key={option}
              id={optionId(part, index)}
              role="option"
              aria-selected={index === active}
              className="hud-hora-opcion"
              onClick={() => {
                if (part === 'hour') {
                  setPart('hour', index);
                  setColumn('minute');
                } else {
                  commit({ ...draft, minute: option });
                }
              }}
            >
              {twoDigits(option)}
            </li>
          ))}
        </ul>
      </div>
    );
  };

  return (
    <>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? dialogId : undefined}
        aria-label={chosen ? `${label}: ${formatTime(chosen)}` : label}
        disabled={disabled}
        onClick={() => {
          if (open) close();
          else openPicker();
        }}
        onKeyDown={(event) => {
          if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && !open) {
            event.preventDefault();
            openPicker();
          }
        }}
        className={`hud-select hud-select--sm hud-hora-campo ${className}`}
      >
        <span className={chosen ? 'tabular-nums' : 'text-slate-500'}>
          {chosen ? formatTime(chosen) : placeholder}
        </span>
        <Icon name="expand_more" className="hud-select-chevron" />
      </button>
      {shown &&
        createPortal(
          <div
            ref={panelRef}
            id={dialogId}
            role={closing ? undefined : 'dialog'}
            aria-label={closing ? undefined : TEXTS.timePickerDialog(label)}
            aria-hidden={closing || undefined}
            data-above={shown.above}
            data-cerrando={closing || undefined}
            className="hud-hora"
            style={placeStyle(shown)}
          >
            {/* La hora que se está armando; la parte en turno brilla. */}
            <p className="hud-hora-lectura" aria-hidden="true">
              <span data-turno={column === 'hour' || undefined}>{twoDigits(draft.hour)}</span>
              <span className="hud-hora-dos-puntos">:</span>
              <span data-turno={column === 'minute' || undefined}>{twoDigits(draft.minute)}</span>
            </p>
            <div className="hud-hora-columnas">
              {renderColumn('hour')}
              {renderColumn('minute')}
            </div>
            <div className="flex justify-end border-t border-sky-400/10 pt-2">
              <button
                type="button"
                className="hud-calendar-link"
                onClick={() => {
                  commit(settledDraft());
                }}
              >
                {doneLabel}
              </button>
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
