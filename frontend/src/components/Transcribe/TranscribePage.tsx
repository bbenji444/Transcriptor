/**
 * «Transcribir» (maqueta aprobada el 09/12/2026): arriba, la zona para
 * soltar o elegir audios con lo que está por subir (`StagedFiles`) y, a un
 * lado, «En proceso» (`QueuePanel`); abajo, el resultado abierto
 * (`AudioView`) o, si no hay ninguno, su silueta quieta con una frase.
 *
 * Un archivo soltado fuera de la zona no se abre en el navegador (eso
 * saldría de la página y cortaría las subidas): toda la página lo ignora.
 *
 * Lo elegido, lo que se sube y el resultado abierto viven en
 * `store/uploads.ts`: cambiar de sección y regresar no los pierde.
 *
 * No hace: no revisa ni sube archivos (`hooks/uploadQueue.ts`).
 */
import { useCallback, useEffect, useRef } from 'react';

import { demoFromFiles } from '../../hooks/demoDrop';
import { useAudioLimits, useIsSuperuser } from '../../hooks/useAudios';
import { stageAudios } from '../../hooks/uploadQueue';
import { useDemoStore } from '../../store/demo';
import { useUploadsStore } from '../../store/uploads';
import { prefersReducedMotion } from '../../ui/motion';
import { COMMON_TEXTS, SECTION_TEXTS, TRANSCRIBE_TEXTS } from '../../ui/texts';
import { AudioView } from '../Audios/AudioView';
import { HudSwitch } from '../ui/HudSwitch';
import { SectionHeading } from '../ui/SectionHeading';
import { DropZone } from './DropZone';
import { QueuePanel } from './QueuePanel';
import { StagedFiles } from './StagedFiles';

/** Si lo que se arrastra son archivos (no texto ni un enlace). */
function draggingFiles(event: DragEvent): boolean {
  return event.dataTransfer?.types.includes('Files') === true;
}

export function TranscribePage() {
  const limits = useAudioLimits();
  const staged = useUploadsStore((state) => state.staged);
  const selectedId = useUploadsStore((state) => state.selectedId);
  const select = useUploadsStore((state) => state.select);
  const result = useRef<HTMLElement>(null);
  // La demostración (ADR-0013): solo superusuarios, y solo si la encienden.
  const superuser = useIsSuperuser();
  const demoArmed = useDemoStore((state) => state.armed);
  const setDemoArmed = useDemoStore((state) => state.setArmed);
  const demoNotice = useDemoStore((state) => state.notice);
  const demoOn = superuser && demoArmed;

  // Soltar un archivo fuera de la zona no lo abre en la pestaña.
  useEffect(() => {
    const ignore = (event: DragEvent) => {
      if (draggingFiles(event)) event.preventDefault();
    };
    window.addEventListener('dragover', ignore);
    window.addEventListener('drop', ignore);
    return () => {
      window.removeEventListener('dragover', ignore);
      window.removeEventListener('drop', ignore);
    };
  }, []);

  // Al tocar un audio de la cola, su resultado se abre y la página baja a él.
  const open = useCallback(
    (id: number) => {
      select(id);
      window.requestAnimationFrame(() => {
        result.current?.scrollIntoView({
          block: 'start',
          behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        });
      });
    },
    [select],
  );

  const close = useCallback(() => {
    select(null);
  }, [select]);

  return (
    <div className="tr-page seccion-tactil">
      <div className="tr-head hud-reveal">
        <SectionHeading
          kicker={COMMON_TEXTS.kicker}
          title={SECTION_TEXTS.transcribir.title}
          description={SECTION_TEXTS.transcribir.description}
        />
      </div>
      {limits.error && (
        <p role="alert" className="tr-banner tr-banner--falla">
          {limits.error.message}
        </p>
      )}
      <div className="tr-top">
        <div className="tr-col">
          <DropZone
            limits={limits.data}
            onFiles={(files) => {
              // En modo demostración nada se sube: se muestran los pasos.
              if (demoOn) void demoFromFiles(files);
              else if (limits.data) void stageAudios(files, limits.data);
            }}
          />
          {superuser && (
            <div className="tr-demo-modo">
              <HudSwitch
                checked={demoArmed}
                onChange={setDemoArmed}
                label={TRANSCRIBE_TEXTS.demoMode}
              />
              <span aria-hidden="true">{TRANSCRIBE_TEXTS.demoMode}</span>
              {demoArmed && <small>{TRANSCRIBE_TEXTS.demoModeHint}</small>}
            </div>
          )}
          {demoOn && demoNotice && (
            <p role="alert" className="tr-banner">
              {demoNotice}
            </p>
          )}
          {staged.length > 0 && <StagedFiles />}
        </div>
        <QueuePanel selectedId={selectedId} onSelect={open} onFinished={select} />
      </div>
      <section ref={result} aria-label={TRANSCRIBE_TEXTS.resultTitle} className="tr-result-zona">
        {selectedId === null ? (
          // F7 (3.9): sin audio abierto, la silueta quieta de un resultado
          // (la onda y tres renglones) con la frase encima.
          <div className="tr-result-vacio">
            <div aria-hidden="true" className="tr-vacio-silueta">
              <span className="tr-vacio-onda" />
              <span />
              <span />
              <span />
            </div>
            <p>{TRANSCRIBE_TEXTS.resultEmpty}</p>
          </div>
        ) : (
          <AudioView key={selectedId} id={selectedId} onClose={close} onDeleted={close} />
        )}
      </section>
    </div>
  );
}
