/**
 * Un estado de pantalla que no es contenido (F8, rediseño «Mesa de
 * escucha», ADR-0011): vacío, sin resultados o error. Antes era una frase
 * suelta; ahora dice qué pasa (un ícono y un título), qué hacer (una línea
 * debajo) y, si se puede hacer algo, lo ofrece (`action`).
 *
 * Con `tone="error"` el ícono va en rojo y se anuncia como alerta; los
 * demás se anuncian como estado, sin interrumpir.
 *
 * Lo usan `AudioTable` (sin audios, sin resultados y error al cargar),
 * `AudioView` (audio que ya no existe) y `AudioPlayback` (sin habla y sin
 * coincidencias). No hace: no decide los textos (los recibe) ni reintenta
 * nada por su cuenta.
 */
import type { ReactNode } from 'react';

import { Icon, type IconName } from './ui/Icon';

interface StateNoticeProps {
  icon: IconName;
  /** Qué pasa, en una frase. */
  title: string;
  /** Qué hacer o qué no se perdió. */
  body?: string;
  /** `error` para lo que falló; `quiet` para lo que solo está vacío. */
  tone?: 'quiet' | 'error';
  /** Lo que se puede hacer: un botón o un enlace. */
  action?: ReactNode;
  className?: string;
}

export function StateNotice({
  icon,
  title,
  body,
  tone = 'quiet',
  action,
  className,
}: StateNoticeProps) {
  return (
    <div
      className={className ? `tr-estado ${className}` : 'tr-estado'}
      data-tono={tone}
      role={tone === 'error' ? 'alert' : 'status'}
    >
      <Icon name={icon} />
      <p className="tr-estado-titulo">{title}</p>
      {body && <p className="tr-estado-cuerpo">{body}</p>}
      {action}
    </div>
  );
}
