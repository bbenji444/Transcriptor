/**
 * La portada de una sección (F9): el encabezado de la pantalla sobre el piso
 * de ondas, igual que el de «Transcribir» y «Audios» (Benji, 22/12/2026:
 * «dale diseño a las demás secciones»).
 *
 * La usan «Casos», una carpeta abierta, «Diccionario» y «Accesos». El piso
 * es adorno (`WaveFloor`); cómo se acomoda lo decide `styles/secciones.css`
 * (`.f9-portada`).
 *
 * No hace: no pone título ni acciones (van dentro, como hijos).
 */
import type { ReactNode } from 'react';

import { WaveFloor } from '../Transcribe/WaveFloor';

interface SectionCoverProps {
  children: ReactNode;
  /** Clases de más para la caja (las que ya usaba el encabezado). */
  className?: string;
}

export function SectionCover({ children, className }: SectionCoverProps) {
  return (
    <div className={className ? `f9-portada ${className}` : 'f9-portada'}>
      {children}
      {/* Al final: es adorno y va por debajo de lo demás (lo acomoda la hoja). */}
      <WaveFloor />
    </div>
  );
}
