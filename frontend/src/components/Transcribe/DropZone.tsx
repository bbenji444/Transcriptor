/**
 * La zona para soltar los audios (maqueta aprobada el 09/12/2026): el aviso
 * punteado de la HUD, más grande, con una onda que respira y los formatos
 * que se aceptan. Al arrastrar encima se enciende como un campo enfocado.
 *
 * F8 (rediseño «Mesa de escucha», ADR-0011): los formatos van en una línea
 * («MP3, WAV, OPUS, M4A, AMR y otros 6 formatos») y no en una etiqueta por
 * formato; la lista completa queda al pasar el ratón y para el lector de
 * pantalla.
 *
 * Acepta uno o varios archivos, soltados o elegidos con «Elegir audios»
 * (el botón es lo que se alcanza con el teclado; tocar cualquier parte de la
 * zona también abre el selector).
 *
 * No hace: no revisa ni sube los archivos (los entrega con `onFiles`).
 */
import { type CSSProperties, type DragEvent, useRef, useState } from 'react';

import type { AudioLimits } from '../../services/audios';
import { TRANSCRIBE_TEXTS } from '../../ui/texts';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';
import { namedFormats } from '../../ui/formats';

/** Rayitas de la onda que respira (las de la maqueta). */
const WAVE_BARS = 15;

interface DropZoneProps {
  /** Lo que acepta el servidor; `undefined` mientras llega. */
  limits: AudioLimits | undefined;
  onFiles: (files: File[]) => void;
}

function hasFiles(event: DragEvent): boolean {
  return [...event.dataTransfer.types].includes('Files');
}

export function DropZone({ limits, onFiles }: DropZoneProps) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const accept = limits
    ? [...limits.extensions.map((ext) => `.${ext}`), 'audio/*'].join(',')
    : 'audio/*';
  const formats = namedFormats(limits?.extensions ?? []);
  const choose = () => {
    if (limits) input.current?.click();
  };

  return (
    <div
      className={`hud-panel hud-empty tr-drop hud-reveal ${over ? 'is-over' : ''}`}
      style={{ '--i': 1 } as CSSProperties}
      onClick={(event) => {
        // El clic del propio selector también sube hasta aquí: no se abre dos veces.
        if (event.target !== input.current) choose();
      }}
      onDragEnter={(event) => {
        if (!hasFiles(event)) return;
        event.preventDefault();
        setOver(true);
      }}
      onDragOver={(event) => {
        if (!hasFiles(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = 'copy';
      }}
      onDragLeave={(event) => {
        // Pasar por encima de lo de adentro también avisa «salió»: solo cuenta
        // si de verdad dejó la zona.
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        if (limits && event.dataTransfer.files.length > 0) {
          onFiles([...event.dataTransfer.files]);
        }
      }}
    >
      <div className="tr-drop-wave" aria-hidden="true">
        {Array.from({ length: WAVE_BARS }, (_, k) => (
          <i key={k} style={{ '--k': k } as CSSProperties} />
        ))}
      </div>
      <h3>{TRANSCRIBE_TEXTS.dropTitle}</h3>
      {limits ? (
        <>
          <p>{TRANSCRIBE_TEXTS.dropHint(limits.maxMinutes, limits.maxMb)}</p>
          <p className="tr-drop-formatos" title={TRANSCRIBE_TEXTS.formatsAll(limits.extensions)}>
            <span aria-hidden="true">
              {TRANSCRIBE_TEXTS.formatsLine(formats.shown, formats.others)}
            </span>
            <span className="sr-only">{TRANSCRIBE_TEXTS.formatsAll(limits.extensions)}</span>
          </p>
        </>
      ) : (
        <p>{TRANSCRIBE_TEXTS.dropLoading}</p>
      )}
      <HudButton
        variant="solid"
        className="tr-btn"
        disabled={!limits}
        onClick={(event) => {
          event.stopPropagation();
          choose();
        }}
      >
        <Icon name="upload_file" />
        {TRANSCRIBE_TEXTS.choose}
      </HudButton>
      <input
        ref={input}
        type="file"
        multiple
        accept={accept}
        hidden
        onChange={(event) => {
          const files = [...(event.target.files ?? [])];
          // Se vacía para que elegir el mismo archivo otra vez también avise.
          event.target.value = '';
          if (files.length > 0) onFiles(files);
        }}
      />
    </div>
  );
}
