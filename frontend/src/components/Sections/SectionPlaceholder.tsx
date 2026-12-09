/**
 * Una sección que todavía no tiene su pantalla: el encabezado de la sección y
 * un aviso de en qué fase llega (F0, 09/12/2026).
 *
 * Cada fase reemplaza su uso por la pantalla de verdad (F3: «Transcribir»,
 * «Audios» y «Casos»; F4: «Diccionario»). Usa las piezas de la consola
 * táctica (`SectionHeading` y `.hud-empty`), como la maqueta aprobada.
 *
 * No hace: no pide nada al servidor.
 */
import { SectionHeading } from '../ui/SectionHeading';

interface SectionPlaceholderProps {
  title: string;
  description: string;
  /** Qué falta y cuándo llega. */
  pending: string;
}

export function SectionPlaceholder({ title, description, pending }: SectionPlaceholderProps) {
  return (
    <div className="tr-page">
      <SectionHeading kicker="Oráculo / Transcriptor" title={title} description={description} />
      <p className="hud-empty mt-6">{pending}</p>
    </div>
  );
}
