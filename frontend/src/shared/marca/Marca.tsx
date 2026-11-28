/**
 * Marca de Molinera Sequeiros en la interfaz.
 *
 * · `MarcaCabecera`: la cabecera compacta. Muestra el sello circular junto al
 *   nombre de la empresa escrito como texto; si hay espacio de sobra en la
 *   fila, cambia al horizontal y solo entonces (nunca empuja a Vender,
 *   Recibir ni Explorar).
 * · `MarcaAcceso`: el horizontal grande del inicio de sesión.
 */

import { useEffect, useRef, useState } from 'react';
import { useTema } from '@/shared/tema/ProveedorTema';
import { useMediaQuery } from '@/shared/hooks/useMediaQuery';
import {
  ALTO_HORIZONTAL,
  ANCHO_HORIZONTAL,
  cabeHorizontal,
  recursoAcceso,
  recursoHorizontal,
  recursoSello,
} from './recursos';

/** Altura del sello circular en la cabecera compacta (px). */
const ALTO_SELLO = 36;

/** Por debajo de este ancho la cabecera va con el sello y el nombre. */
const ANCHO_MINIMO_HORIZONTAL = 768;

/**
 * Marca de la cabecera.
 *
 * El ancho disponible se mide con un `ResizeObserver`: si la ventana se
 * estrecha, el horizontal se retira y aparece el sello con el nombre al
 * lado. La fila de la cabecera mantiene su altura en los dos casos, así que
 * el cambio no mueve nada.
 */
export function MarcaCabecera() {
  const { tema } = useTema();
  const contenedor = useRef<HTMLSpanElement>(null);
  const [ancho, setAncho] = useState(0);
  const anchoSuficiente = useMediaQuery(`(min-width: ${ANCHO_MINIMO_HORIZONTAL}px)`);

  useEffect(() => {
    const nodo = contenedor.current;
    if (!nodo) return;

    const medir = () => setAncho(Math.round(nodo.getBoundingClientRect().width));
    medir();

    if (typeof ResizeObserver === 'undefined') return;
    const observador = new ResizeObserver(medir);
    observador.observe(nodo);
    return () => observador.disconnect();
  }, []);

  const horizontal = anchoSuficiente && cabeHorizontal(ancho);

  return (
    <span ref={contenedor} className="flex min-w-0 flex-1 items-center gap-3">
      {horizontal ? (
        <img
          src={recursoHorizontal(tema, 360)}
          srcSet={`${recursoHorizontal(tema, 360)} 360w, ${recursoHorizontal(tema, 640)} 640w`}
          sizes={`${ANCHO_HORIZONTAL}px`}
          width={ANCHO_HORIZONTAL}
          height={ALTO_HORIZONTAL}
          alt="Molinera Sequeiros"
          style={{ height: ALTO_HORIZONTAL }}
          className="w-auto max-w-full rounded-[8px] object-contain"
        />
      ) : (
        <>
          <img
            src={recursoSello(tema)}
            width={ALTO_SELLO}
            height={ALTO_SELLO}
            alt=""
            aria-hidden="true"
            className="h-9 w-9 shrink-0 rounded-full"
          />
          <span className="flex min-w-0 flex-col leading-tight">
            <span className="truncate text-sm font-bold uppercase tracking-[0.14em] text-ink">
              Molinera Sequeiros
            </span>
            <span className="truncate text-2xs uppercase tracking-[0.12em] text-muted">
              Alimentos balanceados
            </span>
          </span>
        </>
      )}
    </span>
  );
}

/** Horizontal grande del inicio de sesión. */
export function MarcaAcceso() {
  const { tema } = useTema();

  return (
    <div className="flex flex-col items-center">
      <img
        src={recursoAcceso(tema)}
        width={1200}
        height={400}
        alt="Molinera Sequeiros · Alimentos balanceados"
        className="w-full max-w-[420px] rounded-[12px] border border-linea object-contain"
      />
      <p className="mt-3 text-center text-sm text-muted">
        Sistema local de inventario, proveedores y ventas
      </p>
    </div>
  );
}
