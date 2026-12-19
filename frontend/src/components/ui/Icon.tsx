/**
 * Icono de Material Icons, la letra de iconos de Oráculo core (ADR-0108).
 *
 * La letra convierte el nombre (`close`, `chevron_right`…) en el dibujo. El
 * nombre va en `data-icon` y lo escribe el CSS (`.hud-icon::before`), no el
 * texto de la página: así no aparece al copiar, al buscar con Ctrl+F ni en el
 * texto de los botones. Va oculto para el lector de pantalla: el botón o
 * enlace que lo lleva ya se nombra con su texto o con `aria-label`.
 *
 * Mide 1.25 veces el texto de al lado (`.hud-icon` en hud.css); para otro
 * tamaño se pasa una clase `text-*`.
 *
 * No hace: no carga la letra (eso es `@font-face` en `styles/index.css`).
 */

/**
 * Los iconos que usa el transcriptor (la lista viene del monitor y el localizador). Van en una lista cerrada para que un error
 * de dedo no deje una palabra suelta en pantalla («chevron_rigth»). Para
 * agregar uno, se busca su nombre en https://fonts.google.com/icons (estilo
 * «Material Icons») y se revisa que la letra autoalojada lo traiga.
 *
 * Los de las plataformas (ADR-0117: facebook, tiktok, reddit, telegram,
 * newspaper, smart_display, photo_camera, language) se revisaron el
 * 18/11/2026 leyendo las ligaduras de `material-icons-v145.woff2` con
 * fontTools. La letra no trae X, YouTube ni Instagram: X va como letra y los
 * otros dos con un dibujo parecido (`Explore/platforms.ts`). `logout` («Salir»
 * del menú) se revisó igual el 20/11/2026.
 *
 * En «Localizar» (27/11/2026) se agregaron `content_paste`, `directions`,
 * `my_location`, `refresh`, `share` y `zoom_out_map`, revisados en el
 * navegador: cada uno se dibuja como un solo ícono cuadrado. Después, igual,
 * `content_copy` («Copiar coordenadas» de la ficha). `schedule` (el reloj de
 * las consultas automáticas en el historial) y `toll` (las monedas de los
 * créditos) se revisaron igual el 07/12/2026, y también `search_off` («Sin
 * resultado») y `wifi_off` («Sin conexión») de los avisos de las consultas.
 *
 * En el transcriptor (09/12/2026) se agregaron los de la maqueta aprobada
 * (`graphic_eq`, `library_music`, `menu_book`, `upload_file`,
 * `record_voice_over`, `play_arrow`, `pause`, `picture_as_pdf`, `add`,
 * `edit`, `delete`, `check_circle`, `person`, `vpn_key`, `folder`, `mic`,
 * `sell` y `visibility`), revisados con la misma letra en la maqueta.
 *
 * En el rediseño del audio (16/12/2026) se agregaron `replay_10` y
 * `forward_10` (−10 s y +10 s del reproductor) y `more_horiz` (el menú
 * «Más acciones»), revisados en el navegador con la letra autoalojada.
 *
 * En la F8 (19/12/2026) se agregó `call_merge` («Unir con el siguiente» de
 * un renglón), revisado leyendo las ligaduras de la letra con fontTools.
 */
export type IconName =
  | 'account_circle'
  | 'add'
  | 'arrow_forward'
  | 'calendar_today'
  | 'call_merge'
  | 'check'
  | 'check_circle'
  | 'chevron_left'
  | 'chevron_right'
  | 'close'
  | 'content_copy'
  | 'content_paste'
  | 'dark_mode'
  | 'delete'
  | 'description'
  | 'directions'
  | 'download'
  | 'edit'
  | 'expand_less'
  | 'expand_more'
  | 'facebook'
  | 'filter_alt'
  | 'folder'
  | 'forward_10'
  | 'folder_shared'
  | 'graphic_eq'
  | 'history'
  | 'key'
  | 'label'
  | 'language'
  | 'library_music'
  | 'light_mode'
  | 'list'
  | 'logout'
  | 'manage_accounts'
  | 'menu_book'
  | 'mic'
  | 'monitor_heart'
  | 'more_horiz'
  | 'my_location'
  | 'newspaper'
  | 'open_in_new'
  | 'palette'
  | 'pause'
  | 'person'
  | 'photo_camera'
  | 'picture_as_pdf'
  | 'play_arrow'
  | 'power_settings_new'
  | 'public'
  | 'radar'
  | 'record_voice_over'
  | 'reddit'
  | 'replay_10'
  | 'refresh'
  | 'schedule'
  | 'science'
  | 'search'
  | 'search_off'
  | 'sell'
  | 'send'
  | 'share'
  | 'smart_display'
  | 'telegram'
  | 'tiktok'
  | 'toll'
  | 'tune'
  | 'upload_file'
  | 'visibility'
  | 'vpn_key'
  | 'warning'
  | 'wifi_off'
  | 'zoom_out_map';

interface IconProps {
  name: IconName;
  /** Clases extra: tamaño (`text-lg`), color, giro… */
  className?: string;
}

export function Icon({ name, className }: IconProps) {
  return (
    <span
      aria-hidden="true"
      data-icon={name}
      className={className ? `hud-icon ${className}` : 'hud-icon'}
    />
  );
}
