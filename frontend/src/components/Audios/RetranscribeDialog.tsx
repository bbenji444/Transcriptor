/**
 * «¿Volver a transcribir?» (F7, ADR-0007): antes de mandar otra vez el audio
 * se dice si se separan hablantes y que se vuelve a analizar, y cuánto
 * cuesta: a la dueña, como un audio nuevo (se cobra al terminar; si falla,
 * no se cobra y se queda la transcripción de ahora); a un superusuario en
 * un audio ajeno, nada. F7, parte 2: si hay renglones corregidos a mano,
 * avisa que se perderán. No dice con qué se transcribe (regla de Benji,
 * 11-12/12/2026).
 *
 * La abre `AudioView`, que manda la petición (`onConfirm`) y muestra sus
 * errores junto a los de las demás acciones. No hace: no decide quién puede
 * pedirlo (el botón solo se ofrece a quien puede, y el servidor lo revisa).
 */
import { AUDIO_TEXTS } from '../../ui/texts';
import { Modal } from '../Deliveries/Modal';
import { HudButton } from '../ui/HudButton';
import { Icon } from '../ui/Icon';

interface RetranscribeDialogProps {
  /** Si hoy se separan hablantes (`AudioLimits.separatesSpeakers`), o `null`. */
  separatesSpeakers: boolean | null;
  /** Lo que costó el audio (lo mismo que cuesta transcribirlo de nuevo). */
  cost: number;
  /** Un superusuario en un audio ajeno: no se le cobra a nadie. */
  free: boolean;
  /**
   * Cuántos renglones se corrigieron a mano (F7, parte 2): los renglones
   * nuevos los reemplazan, así que se avisa antes.
   */
  editedSegments?: number;
  /** Cuántos renglones se unieron a mano (F8): también se pierden. */
  joinedSegments?: number;
  /** Mientras se manda la petición. */
  pending: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export function RetranscribeDialog({
  separatesSpeakers,
  cost,
  free,
  editedSegments = 0,
  joinedSegments = 0,
  pending,
  onConfirm,
  onClose,
}: RetranscribeDialogProps) {
  const confirm = () => {
    if (!pending) onConfirm();
  };
  return (
    <Modal title={AUDIO_TEXTS.retranscribeTitle} onClose={onClose} onEnter={confirm}>
      <p className="text-sm text-slate-300">{AUDIO_TEXTS.retranscribeBody(separatesSpeakers)}</p>
      <p className="tr-campo-nota">
        {free ? AUDIO_TEXTS.retranscribeFree : AUDIO_TEXTS.retranscribeCost(cost)}
      </p>
      {editedSegments > 0 && (
        <p className="tr-aviso-correcciones" role="note">
          <Icon name="warning" />
          <span>{AUDIO_TEXTS.retranscribeLosesEdits(editedSegments)}</span>
        </p>
      )}
      {joinedSegments > 0 && (
        <p className="tr-aviso-correcciones" role="note">
          <Icon name="warning" />
          <span>{AUDIO_TEXTS.retranscribeLosesJoins(joinedSegments)}</span>
        </p>
      )}
      <div className="flex justify-end gap-2">
        <HudButton variant="ghost" size="sm" onClick={onClose}>
          {AUDIO_TEXTS.retranscribeCancel}
        </HudButton>
        <HudButton variant="solid" size="sm" disabled={pending} onClick={confirm}>
          {pending ? '…' : AUDIO_TEXTS.retranscribeConfirm}
        </HudButton>
      </div>
    </Modal>
  );
}
