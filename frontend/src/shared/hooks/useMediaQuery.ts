import { useEffect, useState } from 'react';

/**
 * ¿Se cumple una consulta de medios?
 *
 * Sirve para adaptar la interfaz al ancho real de la ventana (y no solo a
 * los puntos de ruptura de Tailwind), por ejemplo para decidir si la
 * cabecera puede mostrar el logotipo horizontal.
 */
export function useMediaQuery(consulta: string): boolean {
  const [coincide, setCoincide] = useState(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
    return window.matchMedia(consulta).matches;
  });

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const medio = window.matchMedia(consulta);
    const alCambiar = (evento: MediaQueryListEvent) => setCoincide(evento.matches);
    medio.addEventListener('change', alCambiar);
    setCoincide(medio.matches);
    return () => medio.removeEventListener('change', alCambiar);
  }, [consulta]);

  return coincide;
}
