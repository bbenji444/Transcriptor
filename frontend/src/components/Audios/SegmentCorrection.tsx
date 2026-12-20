/**
 * La corrección a mano de un renglón de la transcripción (F7, parte 2;
 * ADR-0008), dentro del texto del audio (`AudioPlayback`):
 *
 * - `EditButton`: el lápiz del renglón. Apagado, dice por qué (el audio no
 *   está listo, se está volviendo a transcribir, hay otra corrección
 *   abierta) y sigue recibiendo el foco para que se pueda leer.
 * - `SegmentEditor`: el modo edición. Un `textarea` que crece solo, quién
 *   habla (los hablantes del audio con su color y «Otra persona (C)»),
 *   «Guardar» y «Cancelar»; Ctrl+Enter (⌘+Enter) guarda y Esc cancela. Lo
 *   que no sirve se dice junto al texto. Si alguien más cambió el renglón a
 *   la vez, lo dice y deja elegir: «Usar el mío de todos modos» o
 *   «Descartar el mío».
 * - `EditedTag`: la etiqueta «Corregido a mano», un botón que abre quién,
 *   cuándo y el original (al pasar el ratón también lo dice su `title`).
 * - `EditedExtras`: «Ver original» (quién, cuándo y lo que escribió la
 *   máquina, en gris tenue; el mismo bloque que abre la etiqueta) y
 *   «Restaurar original», que pregunta antes (`ConfirmDelete`).
 * - `SpeakerPicker`: quién habla, un botón por letra con su color; lo usa
 *   también la ventana «Unir letras» (`SpeakerMerge`).
 *
 * La transcripción es evidencia: el original nunca se pierde en el
 * servidor, y aquí siempre se puede ver.
 *
 * No hace: no decide quién puede corregir (lo dice `AudioView` con lo que
 * manda el servidor) ni mueve el reproductor.
 */
import {
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
  type Ref,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';

import { useEditSegment, useRestoreSegment } from '../../hooks/useAudios';
import type { OriginalPanel } from '../../hooks/useOriginalPanel';
import {
  changedSegment,
  type Segment,
  type SegmentEditInput,
  type SpeakerProfile,
} from '../../services/audios';
import { speakerColor } from '../../ui/audios';
import { cleanSegmentText, editedTooltip, maxSegmentChars } from '../../ui/corrections';
import { speakerTitle } from '../../ui/insight';
import { useSpeakerNames } from '../../ui/speakerNames';
import { CORRECTION_TEXTS } from '../../ui/texts';
import { ConfirmDelete } from '../ConfirmDelete';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';

/** Que un clic en un control del renglón no lleve el audio a ese momento. */
function keepPlayback(event: MouseEvent): void {
  event.stopPropagation();
}

interface EditButtonProps {
  time: string;
  /** Por qué está apagado, o `null` si se puede corregir. */
  lockedReason: string | null;
  onEdit: () => void;
  buttonRef?: Ref<HTMLButtonElement>;
}

/** El lápiz del renglón. */
export function EditButton({ time, lockedReason, onEdit, buttonRef }: EditButtonProps) {
  const reasonId = useId();
  const locked = lockedReason !== null;
  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="tr-seg-lapiz"
        aria-label={CORRECTION_TEXTS.edit(time)}
        // Apagado con aria-disabled y no con disabled: así recibe el foco y
        // el ratón, y se puede leer por qué.
        aria-disabled={locked || undefined}
        aria-describedby={locked ? reasonId : undefined}
        title={lockedReason ?? CORRECTION_TEXTS.editHint}
        onClick={(event) => {
          event.stopPropagation();
          if (!locked) onEdit();
        }}
      >
        <Icon name="edit" />
      </button>
      {locked && (
        // `hidden`: es la descripción del botón (aria-describedby la lee aunque
        // esté oculta), no un texto más del renglón que el lector de pantalla
        // repita en cada uno al leer la transcripción.
        <span id={reasonId} hidden>
          {lockedReason}
        </span>
      )}
    </>
  );
}

/**
 * La etiqueta «Corregido a mano». Es un botón: al tocarla (también en
 * pantallas táctiles, donde no hay `title`) abre el bloque con quién,
 * cuándo y el original, y no mueve el audio.
 */
export function EditedTag({ segment, panel }: { segment: Segment; panel: OriginalPanel }) {
  const who = editedTooltip(segment);
  return (
    <button
      type="button"
      className="tr-corregido"
      title={who}
      aria-expanded={panel.open}
      aria-controls={panel.id}
      onClick={(event) => {
        event.stopPropagation();
        panel.toggle();
      }}
    >
      {CORRECTION_TEXTS.editedTag}
      <span className="tr-solo-lector">. {who}</span>
    </button>
  );
}

interface EditedExtrasProps {
  segment: Segment;
  time: string;
  /** Lo que dijo la IA de cada hablante (para nombrar al de la máquina). */
  profiles: ReadonlyMap<string, SpeakerProfile>;
  /** El bloque del original (lo comparte con la etiqueta). */
  panel: OriginalPanel;
  /** Si se ofrece «Restaurar original» (quien puede corregir). */
  restore: {
    audioId: number;
    position: number;
    lockedReason: string | null;
    onRestored: (position: number) => void;
  } | null;
}

/** «Ver original» y «Restaurar original» de un renglón corregido. */
export function EditedExtras({ segment, time, profiles, panel, restore }: EditedExtrasProps) {
  const names = useSpeakerNames();
  const text = segment.originalText ?? segment.text;
  const speaker = segment.originalSpeaker ?? segment.speaker;
  return (
    // Los clics aquí son de estos botones, no del reproductor.
    <div className="tr-seg-extras" onClick={keepPlayback}>
      <div className="tr-seg-extras-fila">
        <button
          type="button"
          className="tr-seg-enlace"
          aria-expanded={panel.open}
          aria-controls={panel.id}
          onClick={panel.toggle}
        >
          {panel.open ? CORRECTION_TEXTS.hideOriginal : CORRECTION_TEXTS.showOriginal}
        </button>
        {restore && <RestoreControl {...restore} time={time} />}
      </div>
      {panel.open && (
        <div id={panel.id} className="tr-seg-original">
          <p className="tr-seg-original-quien">{editedTooltip(segment)}</p>
          <p className="tr-seg-original-kicker">
            {CORRECTION_TEXTS.originalKicker} ·{' '}
            <span style={{ '--hab': speakerColor(speaker) } as CSSProperties}>
              {speakerTitle(speaker, profiles.get(speaker), names[speaker])}
            </span>
          </p>
          <p className="tr-seg-original-texto">{text}</p>
        </div>
      )}
    </div>
  );
}

interface RestoreControlProps {
  audioId: number;
  position: number;
  time: string;
  lockedReason: string | null;
  onRestored: (position: number) => void;
}

/** «Restaurar original», con su confirmación y su error. */
function RestoreControl({
  audioId,
  position,
  time,
  lockedReason,
  onRestored,
}: RestoreControlProps) {
  const restore = useRestoreSegment(audioId);
  if (lockedReason !== null) {
    return (
      // Se ve como el botón de siempre, apagado; con foco para leer por qué.
      <HudButton
        variant="danger"
        size="sm"
        aria-disabled="true"
        title={lockedReason}
        aria-label={`${CORRECTION_TEXTS.restore} ${CORRECTION_TEXTS.restoreWhat(time)}. ${lockedReason}`}
      >
        {CORRECTION_TEXTS.restore}
      </HudButton>
    );
  }
  return (
    <>
      <ConfirmDelete
        what={CORRECTION_TEXTS.restoreWhat(time)}
        label={CORRECTION_TEXTS.restore}
        verb={CORRECTION_TEXTS.restoreVerb}
        busy={restore.isPending}
        onConfirm={() => {
          restore.mutate(position, {
            onSuccess: () => {
              onRestored(position);
            },
          });
        }}
      />
      {restore.error && (
        <p role="alert" className="tr-seg-error">
          <Icon name="warning" />
          <span>{restore.error.message}</span>
        </p>
      )}
    </>
  );
}

interface SpeakerPickerProps {
  /** Los que se aceptan: los del audio y, al final, la siguiente letra libre. */
  speakers: readonly string[];
  /** El nombre del grupo para el lector de pantalla (por omisión, «Quién habla»). */
  groupLabel?: string;
  /** Los que ya tiene el audio (los demás son «Otra persona»). */
  present: ReadonlySet<string>;
  value: string;
  profiles: ReadonlyMap<string, SpeakerProfile>;
  disabled: boolean;
  onChange: (speaker: string) => void;
}

/**
 * Quién habla: un botón por hablante con su color (como en la leyenda); las
 * flechas cambian de uno a otro (un grupo de opciones, `radiogroup`).
 */
export function SpeakerPicker({
  speakers,
  groupLabel = CORRECTION_TEXTS.speakerLabel,
  present,
  value,
  profiles,
  disabled,
  onChange,
}: SpeakerPickerProps) {
  const names = useSpeakerNames();
  const group = useRef<HTMLDivElement>(null);
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (step === undefined || disabled) return;
    event.preventDefault();
    const index = speakers.indexOf(value);
    const next = speakers[(index + step + speakers.length) % speakers.length];
    if (next === undefined) return;
    onChange(next);
    const buttons = group.current?.querySelectorAll<HTMLButtonElement>('[role="radio"]');
    buttons?.[speakers.indexOf(next)]?.focus();
  };
  return (
    <div
      ref={group}
      role="radiogroup"
      aria-label={groupLabel}
      className="tr-hablantes"
      onKeyDown={move}
    >
      {speakers.map((speaker) => {
        const checked = speaker === value;
        const label = present.has(speaker)
          ? speakerTitle(speaker, profiles.get(speaker), names[speaker])
          : CORRECTION_TEXTS.newSpeaker(speaker);
        return (
          <button
            key={speaker}
            type="button"
            role="radio"
            aria-checked={checked}
            tabIndex={checked ? 0 : -1}
            disabled={disabled}
            className="tr-hablante"
            style={{ '--hab': speakerColor(speaker) } as CSSProperties}
            onClick={() => {
              onChange(speaker);
            }}
          >
            <span
              aria-hidden="true"
              className="color-3d"
              style={{ '--color-3d': speakerColor(speaker) } as CSSProperties}
            />
            {label}
          </button>
        );
      })}
    </div>
  );
}

/** El texto y el hablante contra los que se compara (lo que había al empezar). */
interface Base {
  text: string;
  speaker: string;
}

interface SegmentEditorProps {
  audioId: number;
  position: number;
  segment: Segment;
  time: string;
  /** Los hablantes que se aceptan (`allowedSpeakers`). */
  speakers: readonly string[];
  profiles: ReadonlyMap<string, SpeakerProfile>;
  /** Se guardó (`true`) o se canceló (`false`). */
  onDone: (saved: boolean) => void;
  /** Se guardó una corrección en el servidor. */
  onCorrected: (position: number) => void;
}

/** El modo edición de un renglón. */
export function SegmentEditor({
  audioId,
  position,
  segment,
  time,
  speakers,
  profiles,
  onDone,
  onCorrected,
}: SegmentEditorProps) {
  const names = useSpeakerNames();
  const edit = useEditSegment(audioId);
  const field = useRef<HTMLTextAreaElement>(null);
  const errorId = useId();
  const hintId = useId();
  // Lo que había en pantalla al empezar: contra esto revisa el servidor que
  // nadie más lo haya cambiado (el renglón de afuera puede cambiar al
  // volver a pedir el audio).
  const [base, setBase] = useState<Base>(() => ({ text: segment.text, speaker: segment.speaker }));
  const [draft, setDraft] = useState(segment.text);
  const [speaker, setSpeaker] = useState(segment.speaker);
  const [invalid, setInvalid] = useState<string | null>(null);
  const [present] = useState(() => new Set(speakers.slice(0, -1)));
  const conflict = changedSegment(edit.error);
  const pending = edit.isPending;

  // El campo crece con el texto (sin barra de desplazamiento propia).
  useLayoutEffect(() => {
    const element = field.current;
    if (!element) return;
    element.style.height = 'auto';
    element.style.height = `${String(element.scrollHeight)}px`;
  }, [draft]);

  // Al abrir, el cursor queda al final del texto.
  useEffect(() => {
    const element = field.current;
    if (!element) return;
    element.focus();
    element.setSelectionRange(element.value.length, element.value.length);
  }, []);

  // `mine`: lo que se manda (lo que hay en el editor, salvo en «Usar el mío»).
  const save = (against: Base = base, mine: Base = { text: draft, speaker }) => {
    if (pending) return;
    const clean = cleanSegmentText(mine.text, maxSegmentChars(segment));
    if (!clean.ok) {
      setInvalid(clean.error);
      field.current?.focus();
      return;
    }
    setInvalid(null);
    const input: SegmentEditInput = { baseText: against.text, baseSpeaker: against.speaker };
    if (clean.text !== against.text) input.text = clean.text;
    if (mine.speaker !== against.speaker) input.speaker = mine.speaker;
    if (input.text === undefined && input.speaker === undefined) {
      // Nada cambió: no se manda ni queda en la bitácora.
      onDone(false);
      return;
    }
    edit.mutate(
      { position, input },
      {
        onSuccess: () => {
          onCorrected(position);
          onDone(true);
        },
      },
    );
  };

  const keepMine = () => {
    if (!conflict) return;
    const now: Base = { text: conflict.text, speaker: conflict.speaker ?? base.speaker };
    // «El mío» son los cambios de quien edita, no el renglón viejo que tenía
    // en pantalla: lo que no tocó se queda como lo dejó la otra persona.
    const clean = cleanSegmentText(draft, maxSegmentChars(segment));
    const mine: Base = {
      text: clean.ok && clean.text === base.text ? now.text : draft,
      speaker: speaker === base.speaker ? now.speaker : speaker,
    };
    setBase(now);
    setDraft(mine.text);
    setSpeaker(mine.speaker);
    save(now, mine);
  };

  const cancel = () => {
    if (!pending) onDone(false);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      cancel();
      return;
    }
    if (
      event.key === 'Enter' &&
      (event.ctrlKey || event.metaKey) &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      // Con el aviso del choque abierto, «Guardar» no está: el atajo hace lo
      // que el botón principal («Usar el mío»); contra lo de antes volvería
      // a chocar.
      if (conflict) keepMine();
      else save();
    }
  };

  const otherError = edit.error && !conflict ? edit.error.message : null;
  const error = invalid ?? otherError;
  return (
    // Los clics aquí son del editor: no llevan el audio a ese momento.
    <div
      role="group"
      aria-label={CORRECTION_TEXTS.editorLabel(time)}
      className="tr-seg-editor"
      onKeyDown={onKeyDown}
      onClick={keepPlayback}
    >
      {speakers.length > 1 && (
        <SpeakerPicker
          speakers={speakers}
          present={present}
          value={speaker}
          profiles={profiles}
          disabled={pending}
          onChange={setSpeaker}
        />
      )}
      <textarea
        ref={field}
        className="hud-input tr-seg-campo"
        aria-label={CORRECTION_TEXTS.textLabel}
        aria-invalid={invalid !== null || undefined}
        aria-describedby={error ? `${errorId} ${hintId}` : hintId}
        rows={1}
        value={draft}
        readOnly={pending}
        onChange={(event) => {
          setDraft(event.target.value);
          if (invalid) setInvalid(null);
        }}
      />
      {error && (
        <p id={errorId} role="alert" className="tr-seg-error">
          <Icon name="warning" />
          <span>{error}</span>
        </p>
      )}
      {conflict && (
        <div role="alert" className="tr-seg-choque">
          <p>{CORRECTION_TEXTS.conflict}</p>
          <blockquote>{conflict.text}</blockquote>
          {/* El hablante no se ve en la cita: si también cambió, se dice. */}
          {conflict.speaker !== null && conflict.speaker !== base.speaker && (
            <p>
              {CORRECTION_TEXTS.conflictSpeaker(
                speakerTitle(
                  conflict.speaker,
                  profiles.get(conflict.speaker),
                  names[conflict.speaker],
                ),
              )}
            </p>
          )}
          <div className="tr-seg-botones">
            <HudButton size="sm" disabled={pending} onClick={keepMine}>
              {CORRECTION_TEXTS.useMine}
            </HudButton>
            <HudButton
              size="sm"
              variant="ghost"
              disabled={pending}
              onClick={() => {
                onDone(false);
              }}
            >
              {CORRECTION_TEXTS.discardMine}
            </HudButton>
          </div>
        </div>
      )}
      <div className="tr-seg-pie">
        <p id={hintId} className="tr-campo-nota">
          {CORRECTION_TEXTS.keysHint}
        </p>
        {!conflict && (
          <div className="tr-seg-botones">
            <HudButton size="sm" variant="ghost" disabled={pending} onClick={cancel}>
              {CORRECTION_TEXTS.cancel}
            </HudButton>
            <HudButton
              size="sm"
              variant="solid"
              disabled={pending}
              aria-busy={pending || undefined}
              onClick={() => {
                save();
              }}
            >
              {pending ? CORRECTION_TEXTS.saving : CORRECTION_TEXTS.save}
            </HudButton>
          </div>
        )}
      </div>
    </div>
  );
}
