/**
 * Unir un renglón con el siguiente y separarlo otra vez (F8; ADR-0009),
 * dentro del texto del audio (`AudioPlayback`):
 *
 * - `JoinedTag`: la etiqueta «Unido a mano» junto al tiempo.
 * - `JoinControls`: «Unir con el siguiente» (un botón de ícono junto al
 *   lápiz, que aparece igual que él: con el ratón o el foco; el último
 *   renglón no lo lleva) y, en un renglón
 *   unido, «Separar», que pregunta antes (`ConfirmDelete`) y avisa que lo
 *   corregido después de unir se pierde. Apagados dicen por qué y siguen
 *   recibiendo el foco. El error del servidor se dice junto al renglón.
 *
 * El renglón unido lleva el hablante del primero; se cambia con el lápiz.
 * Lo de antes de unir se conserva en el servidor.
 *
 * No hace: no decide quién puede unir (lo dice `AudioView` con lo que manda
 * el servidor) ni mueve el reproductor.
 */
import type { MouseEvent } from 'react';

import { useJoinSegment, useUnjoinSegment } from '../../hooks/useAudios';
import type { Segment } from '../../services/audios';
import { JOIN_TEXTS } from '../../ui/texts';
import { ConfirmDelete } from '../ConfirmDelete';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';

/** Que un clic en un control del renglón no lleve el audio a ese momento. */
function keepPlayback(event: MouseEvent): void {
  event.stopPropagation();
}

/** La etiqueta «Unido a mano» (con cuántas uniones, para el lector de pantalla). */
export function JoinedTag({ segment }: { segment: Pick<Segment, 'joined'> }) {
  return (
    <span className="tr-corregido tr-unido" title={JOIN_TEXTS.joinedHint(segment.joined)}>
      {JOIN_TEXTS.joinedTag}
      <span className="tr-solo-lector">. {JOIN_TEXTS.joinedHint(segment.joined)}</span>
    </span>
  );
}

interface JoinControlsProps {
  audioId: number;
  /** El renglón (desde 0). */
  position: number;
  segment: Segment;
  /** El que le sigue, o `undefined` si es el último. */
  next: Segment | undefined;
  time: string;
  /** Por qué no se puede ahora, o `null`. */
  lockedReason: string | null;
  /** Se unió (`removed`) o se separó (`added`) en ese renglón. */
  onJoined: (position: number, change: 'removed' | 'added') => void;
}

/** «Unir con el siguiente» y «Separar» de un renglón. */
export function JoinControls({
  audioId,
  position,
  segment,
  next,
  time,
  lockedReason,
  onJoined,
}: JoinControlsProps) {
  const join = useJoinSegment(audioId);
  const unjoin = useUnjoinSegment(audioId);
  const locked = lockedReason !== null;
  const busy = join.isPending || unjoin.isPending;
  const error = join.error ?? unjoin.error;
  if (!next && segment.joined === 0) return null;
  const extras = segment.joined > 0 || error !== null;
  return (
    <>
      {next && (
        <button
          type="button"
          className="tr-seg-lapiz tr-seg-unir"
          aria-label={JOIN_TEXTS.joinLabel(time)}
          // Apagado con aria-disabled: recibe el foco y se lee por qué.
          aria-disabled={locked || busy || undefined}
          title={lockedReason ?? JOIN_TEXTS.joinHint}
          onClick={(event) => {
            event.stopPropagation();
            if (locked || busy) return;
            unjoin.reset();
            join.mutate(
              { position, baseText: segment.text, nextBaseText: next.text },
              {
                onSuccess: () => {
                  onJoined(position, 'removed');
                },
              },
            );
          }}
        >
          <Icon name="call_merge" />
        </button>
      )}
      {extras && (
        // Los clics aquí son de estos botones, no del reproductor.
        <div className="tr-seg-extras" onClick={keepPlayback}>
          {segment.joined > 0 && (
            <div className="tr-seg-extras-fila">
              {locked ? (
                <HudButton
                  variant="danger"
                  size="sm"
                  aria-disabled="true"
                  title={lockedReason}
                  aria-label={`${JOIN_TEXTS.unjoin} ${JOIN_TEXTS.unjoinWhat(time)}. ${lockedReason}`}
                >
                  {JOIN_TEXTS.unjoin}
                </HudButton>
              ) : (
                <ConfirmDelete
                  what={JOIN_TEXTS.unjoinWhat(time)}
                  label={JOIN_TEXTS.unjoin}
                  verb={JOIN_TEXTS.unjoinVerb}
                  busy={busy}
                  onConfirm={() => {
                    join.reset();
                    unjoin.mutate(
                      { position, baseText: segment.text },
                      {
                        onSuccess: () => {
                          onJoined(position, 'added');
                        },
                      },
                    );
                  }}
                />
              )}
              {!locked && <span className="tr-seg-union-nota">{JOIN_TEXTS.unjoinNote}</span>}
            </div>
          )}
          {error && (
            <p role="alert" className="tr-seg-error">
              <Icon name="warning" />
              <span>{error.message}</span>
            </p>
          )}
        </div>
      )}
    </>
  );
}
