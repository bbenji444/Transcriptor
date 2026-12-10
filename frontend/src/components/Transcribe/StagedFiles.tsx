/**
 * «Por subir»: los audios elegidos antes de mandarlos, cada uno con su
 * tamaño, su duración medida en el navegador y lo que va a costar, o el
 * motivo por el que no se puede subir (formato, tamaño, duración).
 *
 * Abajo: la carpeta (opcional; solo las propias y abiertas, porque el
 * servidor solo deja subir a carpetas propias), el costo total contra el
 * saldo (`CreditCost` con uno; la suma con varios, porque cada audio cobra
 * sus propios minutos empezados), el aviso de que se cobra al terminar y no
 * al subir, y «Subir y transcribir».
 *
 * Sin créditos (saldo 0) no deja subir y ofrece pedir más, como Localizar.
 *
 * No hace: no sube nada (`useStartUploads`) ni cobra (el servidor).
 */
import { useId, useState } from 'react';

import { useStartUploads } from '../../hooks/useAudios';
import { useCases } from '../../hooks/useCases';
import { useCreditPrices, useMyBalance } from '../../hooks/useCredits';
import { type StagedAudio, useUploadsStore } from '../../store/uploads';
import { formatSeconds, formatSize } from '../../ui/audios';
import { audioCost } from '../../ui/credits';
import { CREDIT_TEXTS, TRANSCRIBE_TEXTS } from '../../ui/texts';
import { CreditCost } from '../Credits/CreditCost';
import { MyCreditsDialog } from '../Credits/MyCreditsDialog';
import { HudButton } from '../ui/HudButton';
import { HudPanel } from '../ui/HudPanel';
import { HudSelect } from '../ui/HudSelect';
import { Icon } from '../ui/Icon';

/** «Sin carpeta» en el selector (los ids de las carpetas empiezan en 1). */
const NO_FOLDER = 0;

function durationText(item: StagedAudio): string {
  if (item.durationSeconds === undefined) return TRANSCRIBE_TEXTS.measuring;
  if (item.durationSeconds === null) return TRANSCRIBE_TEXTS.unmeasured;
  return formatSeconds(item.durationSeconds);
}

function StagedRow({ item, cost }: { item: StagedAudio; cost: number | undefined }) {
  const unstage = useUploadsStore((state) => state.unstage);
  const costText =
    item.error === null && cost !== undefined ? TRANSCRIBE_TEXTS.fileCost(cost) : null;
  return (
    <li className="tr-staged-row" data-error={item.error !== null || undefined}>
      <Icon name={item.error ? 'warning' : 'mic'} className="tr-staged-icon" />
      <div className="tr-q-name">
        <b title={item.file.name}>{item.file.name}</b>
        <small>
          {formatSize(item.file.size)}
          {item.error === null && ` · ${durationText(item)}`}
          {costText && ` · ${costText}`}
        </small>
        {item.error && <small className="tr-error">{item.error}</small>}
      </div>
      <button
        type="button"
        className="hud-icon-btn"
        aria-label={TRANSCRIBE_TEXTS.remove(item.file.name)}
        title={TRANSCRIBE_TEXTS.remove(item.file.name)}
        onClick={() => {
          unstage(item.key);
        }}
      >
        <Icon name="close" />
      </button>
    </li>
  );
}

/** El costo de varios audios: cada uno cobra sus minutos empezados. */
function BatchCost({ items }: { items: readonly StagedAudio[] }) {
  const prices = useCreditPrices().data;
  const { balance } = useMyBalance();
  const measured = items.flatMap((item) =>
    typeof item.durationSeconds === 'number' ? [item.durationSeconds] : [],
  );
  const unknown = items.length - measured.length;
  if (items.length === 1) {
    const seconds = items[0]?.durationSeconds;
    return typeof seconds === 'number' ? (
      <CreditCost durationSeconds={seconds} />
    ) : (
      <p className="tr-nota">{TRANSCRIBE_TEXTS.costUnknown}</p>
    );
  }
  if (!prices) return null;
  const total = measured.reduce((sum, seconds) => sum + (audioCost(prices, seconds) ?? 0), 0);
  const short = typeof balance === 'number' && balance < total;
  let text: string = TRANSCRIBE_TEXTS.batchCost(total, measured.length);
  if (measured.length === 0) text = '';
  else if (total === 0) text = CREDIT_TEXTS.costFree;
  else if (balance === null) text = TRANSCRIBE_TEXTS.batchUnlimited(total);
  else if (typeof balance === 'number') {
    text += ` ${short ? CREDIT_TEXTS.costShort(balance) : CREDIT_TEXTS.costLeft(balance, balance - total)}`;
  }
  return (
    <div className="space-y-1">
      {text && (
        <p
          data-testid="costo-creditos"
          className={`flex items-start gap-1.5 text-xs ${short ? 'text-amber-200' : 'text-slate-300'}`}
        >
          <Icon name="toll" className="mt-px text-sm text-amber-300" />
          <span>{text}</span>
        </p>
      )}
      {unknown > 0 && <p className="tr-nota">{TRANSCRIBE_TEXTS.costPartial(unknown)}</p>}
    </div>
  );
}

export function StagedFiles() {
  const id = useId();
  const staged = useUploadsStore((state) => state.staged);
  const caseId = useUploadsStore((state) => state.caseId);
  const setCaseId = useUploadsStore((state) => state.setCaseId);
  const unstage = useUploadsStore((state) => state.unstage);
  const clearStaged = useUploadsStore((state) => state.clearStaged);
  const folders = useCases(true);
  const prices = useCreditPrices().data;
  const start = useStartUploads();
  const { balance, me } = useMyBalance();
  const [asking, setAsking] = useState(false);
  const valid = staged.filter((item) => item.error === null);
  const measuring = valid.some((item) => item.durationSeconds === undefined);
  const noCredits = balance === 0;
  const options = [
    { value: NO_FOLDER, label: TRANSCRIBE_TEXTS.noFolder },
    ...(folders.data ?? [])
      .filter((folder) => folder.status === 'open' || folder.id === caseId)
      .map((folder) => ({ value: folder.id, label: folder.name })),
  ];
  // Una carpeta que ya no está (se borró) vuelve a «Sin carpeta».
  const chosen = options.some((option) => option.value === caseId)
    ? (caseId ?? NO_FOLDER)
    : NO_FOLDER;
  const perFileCost = (seconds: number | null | undefined) =>
    typeof seconds === 'number' ? audioCost(prices, seconds) : undefined;

  const upload = () => {
    start(
      valid.map((item) => item.file),
      chosen === NO_FOLDER ? null : chosen,
    );
    // Los que no se pueden subir se quedan, con su motivo, hasta quitarlos.
    for (const item of valid) unstage(item.key);
  };

  return (
    <HudPanel className="tr-staged hud-reveal">
      <div className="hud-section-head">
        <span className="hud-section-title">{TRANSCRIBE_TEXTS.stagedTitle}</span>
        <HudButton size="sm" variant="ghost" onClick={clearStaged}>
          {TRANSCRIBE_TEXTS.clearStaged}
        </HudButton>
      </div>
      <ul className="tr-staged-list">
        {staged.map((item) => (
          <StagedRow key={item.key} item={item} cost={perFileCost(item.durationSeconds)} />
        ))}
      </ul>
      <div className="tr-staged-foot">
        {valid.length === 0 ? (
          <p className="tr-nota">{TRANSCRIBE_TEXTS.noneValid}</p>
        ) : (
          <>
            <div className="tr-staged-folder">
              <label htmlFor={`${id}-carpeta`} className="hud-label">
                {TRANSCRIBE_TEXTS.folder}
              </label>
              <HudSelect
                id={`${id}-carpeta`}
                size="sm"
                value={chosen}
                options={options}
                onChange={(value) => {
                  setCaseId(value === NO_FOLDER ? null : value);
                }}
              />
            </div>
            {!measuring && <BatchCost items={valid} />}
            <p className="tr-nota">
              <Icon name="check_circle" className="tr-nota-icono" />
              {TRANSCRIBE_TEXTS.chargeNote}
            </p>
            {noCredits && (
              <div className="tr-aviso" role="status">
                <span>{CREDIT_TEXTS.empty}</span>
                {me && (
                  <HudButton
                    size="sm"
                    onClick={() => {
                      setAsking(true);
                    }}
                  >
                    {CREDIT_TEXTS.askMore}
                  </HudButton>
                )}
              </div>
            )}
            <div className="tr-staged-actions">
              <HudButton
                variant="solid"
                className="tr-btn"
                disabled={measuring || noCredits}
                onClick={upload}
              >
                <Icon name="upload_file" />
                {measuring ? TRANSCRIBE_TEXTS.measuring : TRANSCRIBE_TEXTS.upload(valid.length)}
              </HudButton>
            </div>
          </>
        )}
      </div>
      {asking && me && (
        <MyCreditsDialog
          me={me}
          onClose={() => {
            setAsking(false);
          }}
        />
      )}
    </HudPanel>
  );
}
