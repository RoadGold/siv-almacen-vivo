/**
 * Recursos de marca de «Molinera Sequeiros».
 *
 * Los archivos WebP los genera `npm run generar:marca` a partir de los
 * originales de `frontend/marca/originales/` y quedan en `frontend/public/marca/`
 * (el backend sirve esa carpeta dentro de `frontend/dist`).
 *
 * Aquí solo vive la lógica pura: qué archivo corresponde a cada tema y cuándo
 * el horizontal de la cabecera cabe sin empujar las estaciones de trabajo.
 */

import type { Tema } from '@/shared/tema/tema';

/** Rutas de los recursos generados (tema claro y tema oscuro). */
export const RECURSOS = {
  horizontal: {
    claro: {
      360: '/marca/horizontal-claro-360.webp',
      640: '/marca/horizontal-claro-640.webp',
    },
    oscuro: {
      360: '/marca/horizontal-oscuro-360.webp',
      640: '/marca/horizontal-oscuro-640.webp',
    },
  },
  acceso: {
    claro: '/marca/acceso-claro.webp',
    oscuro: '/marca/acceso-oscuro.webp',
  },
  sello: {
    claro: '/marca/sello-claro.webp',
    oscuro: '/marca/sello-oscuro.webp',
  },
} as const;

/** Altura con la que se dibuja el horizontal en la cabecera (px). */
export const ALTO_HORIZONTAL = 72;

/** El horizontal es 3:1, como el original. */
export const ANCHO_HORIZONTAL = ALTO_HORIZONTAL * 3;

/** Aire que se deja entre la marca y las estaciones de trabajo. */
export const HOLGURA_HORIZONTAL = 24;

/**
 * ¿Cabe el horizontal en el espacio libre de la cabecera?
 *
 * Si no cabe, la cabecera muestra el sello circular junto al nombre de la
 * empresa escrito como texto.
 */
export function cabeHorizontal(espacioLibre: number): boolean {
  return espacioLibre >= ANCHO_HORIZONTAL + HOLGURA_HORIZONTAL;
}

/** Recurso horizontal para el tema indicado. */
export function recursoHorizontal(tema: Tema, ancho: 360 | 640 = 640): string {
  return RECURSOS.horizontal[tema][ancho];
}

/** Recurso del sello circular para el tema indicado. */
export function recursoSello(tema: Tema): string {
  return RECURSOS.sello[tema];
}

/** Recurso del horizontal grande del inicio de sesión. */
export function recursoAcceso(tema: Tema): string {
  return RECURSOS.acceso[tema];
}
