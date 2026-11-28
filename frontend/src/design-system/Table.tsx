import type { ReactNode } from 'react';

export interface TableProps {
  children: ReactNode;
  /** Texto alternativo para lectores de pantalla cuando no hay encabezado. */
  descripcion?: string;
  className?: string;
  /**
   * Ancho mínimo de la tabla en píxeles. En pantallas estrechas la tabla
   * se desplaza en horizontal en vez de apretar sus columnas.
   */
  minimoAncho?: number;
}

/** Envoltorio de tabla con desplazamiento horizontal controlado. */
export function Table({ children, descripcion, className = '', minimoAncho }: TableProps) {
  return (
    <div className={`w-full overflow-x-auto ${className}`}>
      <table
        className="w-full border-collapse text-sm"
        style={minimoAncho ? { minWidth: minimoAncho } : undefined}
        aria-label={descripcion}
      >
        {children}
      </table>
    </div>
  );
}

export function TableHead({ children }: { children: ReactNode }) {
  return (
    <thead className="border-b border-linea bg-surface-tenue">
      <tr>{children}</tr>
    </thead>
  );
}

export function TableBody({ children }: { children: ReactNode }) {
  return <tbody className="divide-y divide-linea">{children}</tbody>;
}

export function TableRow({
  children,
  onClick,
  activa = false,
}: {
  children: ReactNode;
  onClick?: () => void;
  activa?: boolean;
}) {
  return (
    <tr
      onClick={onClick}
      // Las filas accionables también se pueden abrir con el teclado.
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={(evento) => {
        if (!onClick) return;
        if (evento.key === 'Enter' || evento.key === ' ') {
          evento.preventDefault();
          onClick();
        }
      }}
      className={[
        'align-middle',
        onClick ? 'cursor-pointer hover:bg-surface-tenue' : '',
        activa ? 'bg-brand-tenue' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {children}
    </tr>
  );
}

export function TableHeader({
  children,
  className = '',
  scope = 'col',
}: {
  children: ReactNode;
  className?: string;
  scope?: 'col' | 'row';
}) {
  return (
    <th
      scope={scope}
      className={[
        'px-3 py-2 text-left text-2xs font-semibold uppercase tracking-[0.1em] text-muted',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {children}
    </th>
  );
}

export function TableCell({
  children,
  className = '',
  numerica = false,
}: {
  children: ReactNode;
  className?: string;
  numerica?: boolean;
}) {
  return (
    <td
      className={[
        'px-3 py-2 text-sm text-ink',
        numerica ? 'text-right numero whitespace-nowrap' : '',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {children}
    </td>
  );
}

/** Pie de tabla para paginación y resúmenes. */
export function TableFooter({ children }: { children: ReactNode }) {
  return (
    <tfoot className="border-t border-linea bg-surface-tenue text-sm">
      <tr>{children}</tr>
    </tfoot>
  );
}
