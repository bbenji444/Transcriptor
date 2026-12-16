/**
 * «Unir letras» (F7, parte 2; ADR-0008): cuando la máquina partió una misma
 * voz en dos letras, pasa todos los renglones de una a la otra de un jalón,
 * en lugar de corregirlos uno por uno con el lápiz.
 *
 * - En la leyenda de los hablantes (`SpeakerLegend`), cada letra lleva
 *   «Unir con…» y, si el análisis cree que es la misma voz que otra letra
 *   que todavía habla, el directo «Unir con A».
 * - Antes de unir pregunta en una ventana (`Modal`): con qué letra (si hay
 *   más de una; la «misma voz» va elegida) y lo que va a pasar («Los 2
 *   renglones de C pasarán a A. Cada renglón conserva su original y se puede
 *   restaurar.»). Enter une, también con el foco en la letra elegida; Esc o
 *   «Cancelar» cierran.
 * - Al unir, un aviso abajo deja deshacer (`UndoToast`); después, la nota
 *   «Letras unidas a mano: C → A» de la leyenda lleva «Separar C».
 * - Las letras no se vuelven a nombrar: «Hablantes: A, B, D» está bien.
 *
 * El foco: al cerrar la ventana regresa al botón que la abrió; al unir va a
 * «Separar C» (la letra C ya no está en la leyenda) y al separar, a «Unir
 * con…» de C, en cuanto llega el audio como quedó (`useFocusWhenShown`). Lo
 * que pasó se anuncia también al lector de pantalla.
 *
 * La usa `AudioPlayback`, solo para quien puede corregir. No hace: no decide
 * quién puede (lo dice el servidor con `canEdit`) ni rehace el análisis (lo
 * pide el servidor; `AudioView` dice «Actualizando el análisis…» con los
 * renglones que avisa `onChanged`).
 */
import {
  type KeyboardEvent,
  type RefObject,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from 'react';
import { createPortal } from 'react-dom';

import { useFocusAfterRender } from '../../hooks/useFocusAfterRender';
import { useMergeSpeakers, useSplitSpeaker } from '../../hooks/useAudios';
import type { Segment, SpeakerProfile } from '../../services/audios';
import {
  linesOf,
  mergeButtonId,
  presentSpeakers,
  sameVoiceTarget,
  splitButtonId,
} from '../../ui/corrections';
import { isPlainEnter } from '../../ui/enterKey';
import { MERGE_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';
import { UndoToast } from '../UndoToast';
import { SpeakerPicker } from './SegmentCorrection';
import { type LegendControls, SpeakerLegend } from './SpeakerLegend';
import type { LegendNaming } from './SpeakerNameEditor';

interface SpeakerMergeProps {
  audioId: number;
  segments: readonly Segment[];
  /** Lo que dijo la IA de cada hablante, por su letra (vacío sin IA). */
  profiles: ReadonlyMap<string, SpeakerProfile>;
  /**
   * Por qué no se puede unir ahora (el audio no está listo, se vuelve a
   * transcribir, hay una corrección abierta), o `null`.
   */
  lockedReason: string | null;
  /** Esos renglones cambiaron de letra (para «Actualizando el análisis…»). */
  onChanged: (positions: readonly number[]) => void;
  /** Ponerles nombre a los participantes (pasa a la leyenda); sin esto, no. */
  naming?: LegendNaming;
}

/**
 * Llevar el foco a un botón que todavía no se dibuja: el de la letra unida o
 * separada aparece cuando llega el audio como quedó, que puede ser uno o dos
 * dibujos después de que la ventana o el botón pulsado ya desaparecieron (y
 * el foco quedó en `<body>`). Se intenta después de cada dibujo hasta que
 * aparece, mientras el foco siga perdido o en estos mismos controles (el
 * botón pulsado que está por irse): si la persona ya se movió a otro lado,
 * no se le quita.
 *
 * @param own Lo que dibuja `SpeakerMerge` en la leyenda (el aviso va sobre
 *   body: al pulsar «Deshacer» desaparece y el foco queda en `<body>`).
 * @returns Una función que recibe los ids candidatos, en orden de preferencia.
 */
function useFocusWhenShown(own: RefObject<HTMLElement | null>): (ids: readonly string[]) => void {
  const pending = useRef<readonly string[] | null>(null);
  const [, setTick] = useState(0);
  useEffect(() => {
    const ids = pending.current;
    if (ids === null) return;
    const active = document.activeElement;
    const ours = active === null || active === document.body || own.current?.contains(active);
    if (!ours) {
      pending.current = null;
      return;
    }
    for (const id of ids) {
      const target = document.getElementById(id);
      if (target) {
        target.focus();
        pending.current = null;
        return;
      }
    }
  });
  return useCallback((ids: readonly string[]) => {
    pending.current = [...ids];
    // Un dibujo más, por si nada más cambia (el botón ya estaba).
    setTick((tick) => tick + 1);
  }, []);
}

/** La ventana abierta: qué letra se va, entre cuáles se elige y cuál va elegida. */
interface Asking {
  from: string;
  choices: string[];
  into: string;
  /** El `id` del botón que la abrió. */
  opener: string;
}

export function SpeakerMerge({
  audioId,
  segments,
  profiles,
  lockedReason,
  onChanged,
  naming,
}: SpeakerMergeProps) {
  const merge = useMergeSpeakers(audioId);
  const split = useSplitSpeaker(audioId);
  const idPrefix = useId();
  const focusAfter = useFocusAfterRender();
  const own = useRef<HTMLDivElement>(null);
  const focusWhenShown = useFocusWhenShown(own);
  const [asking, setAsking] = useState<Asking | null>(null);
  const [undo, setUndo] = useState<{ from: string; into: string; round: number } | null>(null);
  // Cuántas veces se ha unido: cada unión dibuja su propio aviso, con sus 8 s.
  const merges = useRef(0);
  const [said, setSaid] = useState('');
  const busy = merge.isPending || split.isPending;
  const present = useMemo(() => presentSpeakers(segments), [segments]);

  const open = useCallback(
    (from: string, into: string | null, opener: string) => {
      merge.reset();
      split.reset();
      const others = present.filter((speaker) => speaker !== from);
      const same = sameVoiceTarget(from, profiles.get(from)?.sameAs ?? null, present);
      setAsking({
        from,
        choices: into === null ? others : [into],
        into: into ?? same ?? others[0] ?? '',
        opener,
      });
    },
    [merge, split, present, profiles],
  );

  const close = useCallback(() => {
    if (asking) focusAfter([asking.opener]);
    setAsking(null);
  }, [asking, focusAfter]);

  const confirm = useCallback(() => {
    if (!asking || merge.isPending || asking.into === '') return;
    const { from, into } = asking;
    merge.mutate(
      { from, into },
      {
        onSuccess: (result) => {
          setAsking(null);
          onChanged(result.positions);
          merges.current += 1;
          setUndo({ from, into, round: merges.current });
          setSaid(MERGE_TEXTS.merged(from, into));
          focusWhenShown([splitButtonId(idPrefix, from)]);
        },
      },
    );
  }, [asking, merge, onChanged, focusWhenShown, idPrefix]);

  const separate = useCallback(
    (letter: string) => {
      if (split.isPending) return;
      split.mutate(letter, {
        onSuccess: (result) => {
          setUndo(null);
          onChanged(result.positions);
          setSaid(MERGE_TEXTS.splitDone(letter, result.lines));
          focusWhenShown([mergeButtonId(idPrefix, letter), mergeButtonId(idPrefix, letter, true)]);
        },
      });
    },
    [split, onChanged, focusWhenShown, idPrefix],
  );

  const closeToast = useCallback(() => {
    setUndo(null);
  }, []);

  const controls: LegendControls = {
    idPrefix,
    lockedReason: lockedReason ?? (busy ? MERGE_TEXTS.busy : null),
    onMerge: open,
    onSplit: separate,
    splitting: split.isPending ? split.variables : null,
  };

  return (
    <div ref={own} className="tr-unir">
      <SpeakerLegend segments={segments} profiles={profiles} controls={controls} naming={naming} />
      {split.error && (
        <p role="alert" className="tr-seg-error">
          <Icon name="warning" />
          <span>{split.error.message}</span>
        </p>
      )}
      {/* Lo que pasó al unir o separar, para el lector de pantalla: el aviso
          de abajo llega ya escrito, y una región que aparece llena no
          siempre se lee. */}
      <p role="status" className="sr-only">
        {said}
      </p>
      {asking && (
        <MergeDialog
          asking={asking}
          count={linesOf(segments, asking.from)}
          profiles={profiles}
          pending={merge.isPending}
          error={merge.error?.message ?? null}
          onChoose={(into) => {
            setAsking({ ...asking, into });
          }}
          onConfirm={confirm}
          onClose={close}
        />
      )}
      {/* Sobre body: un panel con desenfoque de fondo encerraría su `position: fixed`.
          Fuera de .seccion-tactil, su clase le da los 44 px del celular. */}
      {undo &&
        createPortal(
          <div className="tr-aviso-deshacer">
            <UndoToast
              // Otra unión antes de que se vaya el aviso: uno nuevo, con su
              // tiempo completo (el mismo aviso heredaba el reloj de la anterior).
              key={undo.round}
              message={MERGE_TEXTS.merged(undo.from, undo.into)}
              busy={split.isPending}
              onUndo={() => {
                separate(undo.from);
              }}
              onClose={closeToast}
            />
          </div>,
          document.body,
        )}
    </div>
  );
}

interface MergeDialogProps {
  asking: Asking;
  /** Cuántos renglones tiene hoy la letra que se va. */
  count: number;
  profiles: ReadonlyMap<string, SpeakerProfile>;
  pending: boolean;
  error: string | null;
  onChoose: (into: string) => void;
  onConfirm: () => void;
  onClose: () => void;
}

/** La ventana «Unir letras»: con qué letra (si hay de dónde elegir) y lo que va a pasar. */
function MergeDialog({
  asking,
  count,
  profiles,
  pending,
  error,
  onChoose,
  onConfirm,
  onClose,
}: MergeDialogProps) {
  const choices = useRef<HTMLDivElement>(null);
  const bodyId = useId();
  const choosing = asking.choices.length > 1;
  // Al abrir, el foco va a la letra elegida: las flechas cambian de una a otra.
  useEffect(() => {
    choices.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus();
  }, []);
  // Las letras son botones, y `Modal` les deja Enter a los botones: con el
  // foco en la elegida, Enter no hacía nada. Aquí elegir ya es con las
  // flechas o un clic, así que Enter une (y `preventDefault` evita que el
  // botón también se pulse y que `Modal` lo cuente otra vez).
  const enterJoins = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!isPlainEnter(event.nativeEvent)) return;
    event.preventDefault();
    onConfirm();
  };
  return (
    <Modal title={MERGE_TEXTS.title} onClose={onClose} onEnter={onConfirm}>
      {choosing && (
        <div ref={choices} onKeyDown={enterJoins}>
          <p className="tr-campo-nota" aria-hidden="true">
            {MERGE_TEXTS.question(asking.from)}
          </p>
          <SpeakerPicker
            speakers={asking.choices}
            groupLabel={MERGE_TEXTS.question(asking.from)}
            present={new Set(asking.choices)}
            value={asking.into}
            profiles={profiles}
            disabled={pending}
            onChange={onChoose}
          />
        </div>
      )}
      <p id={bodyId} className="text-sm text-slate-300" aria-live="polite">
        {MERGE_TEXTS.body(count, asking.from, asking.into)}
      </p>
      {error && (
        <p role="alert" className="tr-seg-error">
          <Icon name="warning" />
          <span>{error}</span>
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <HudButton variant="ghost" size="sm" onClick={onClose}>
          {MERGE_TEXTS.cancel}
        </HudButton>
        <HudButton
          variant="solid"
          size="sm"
          disabled={pending}
          aria-describedby={bodyId}
          onClick={onConfirm}
        >
          {pending ? MERGE_TEXTS.merging : MERGE_TEXTS.confirm}
        </HudButton>
      </div>
    </Modal>
  );
}
