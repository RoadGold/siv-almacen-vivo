import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { BarraPulso } from './BarraPulso';
import { NavegacionEstaciones, NavegacionSecundaria } from './Navegacion';
import { Button } from '@/design-system';
import { MarcaCabecera } from '@/shared/marca/Marca';
import { useAutenticacion } from '@/shared/auth/ProveedorAutenticacion';

/**
 * Estructura general de la aplicación: barra de pulso, cabecera con las tres
 * estaciones, banda secundaria y el área de trabajo de la pantalla actual.
 *
 * En pantallas estrechas las estaciones y las herramientas pasan a un menú
 * desplegable y la marca se queda con el sello circular y el nombre.
 */
export function Layout() {
  const { usuario, cerrar } = useAutenticacion();
  const navegar = useNavigate();
  const ubicacion = useLocation();
  const [menuAbierto, setMenuAbierto] = useState(false);

  // El menú móvil se cierra al cambiar de pantalla.
  useEffect(() => {
    setMenuAbierto(false);
  }, [ubicacion.pathname]);

  function salir() {
    cerrar();
    navegar('/login', { replace: true });
  }

  const roles = usuario?.roles.length ? usuario.roles.join(' · ') : 'sin rol asignado';

  return (
    <div className="flex min-h-screen flex-col bg-canvas">
      <a
        href="#contenido-principal"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-[6px] focus:bg-ink focus:px-3 focus:py-2 focus:text-sm focus:text-sobre-ink"
      >
        Saltar al contenido principal
      </a>

      <BarraPulso />

      <header className="border-b border-linea bg-surface">
        {/* Altura fija: el logo horizontal y el sello compacto no deforman la cabecera. */}
        <div className="mx-auto flex h-[88px] max-w-contenido items-center gap-3 px-4 py-3 sm:gap-4 sm:px-6">
          <MarcaCabecera />

          <div className="hidden flex-none md:block">
            <NavegacionEstaciones />
          </div>

          <div className="hidden flex-none items-center gap-3 lg:flex">
            {usuario ? (
              <div className="text-right leading-tight">
                <p className="text-sm font-semibold text-ink">{usuario.nombre}</p>
                <p className="text-2xs uppercase tracking-[0.1em] text-muted">{roles}</p>
              </div>
            ) : null}
            <Button variante="secundario" tamano="sm" onClick={salir}>
              Cerrar sesión
            </Button>
          </div>

          <button
            type="button"
            onClick={() => setMenuAbierto((abierto) => !abierto)}
            aria-expanded={menuAbierto}
            aria-controls="menu-movil"
            className="flex-none rounded-[6px] border border-linea-fuerte px-3 py-2 text-sm font-semibold text-ink md:hidden"
          >
            {menuAbierto ? 'Cerrar' : 'Menú'}
          </button>
        </div>

        {menuAbierto ? (
          <div id="menu-movil" className="border-t border-linea bg-surface md:hidden">
            <div className="mx-auto flex max-w-contenido flex-col gap-3 px-4 py-3 sm:px-6">
              <NavegacionEstaciones compacta />

              <div className="border-t border-linea pt-3">
                <p className="etiqueta mb-2">Inicio y herramientas</p>
                <NavegacionSecundaria compacta />
                <NavLink
                  to="/"
                  className={({ isActive }) =>
                    [
                      'mt-1 block rounded-[6px] px-3 py-1.5 text-xs font-semibold transition-colors',
                      isActive ? 'bg-brand-tenue text-brand' : 'text-muted',
                    ].join(' ')
                  }
                >
                  Inicio
                </NavLink>
              </div>

              <div className="flex items-center justify-between gap-3 border-t border-linea pt-3">
                <div className="leading-tight">
                  <p className="text-sm font-semibold text-ink">{usuario?.nombre}</p>
                  <p className="text-2xs uppercase tracking-[0.1em] text-muted">{roles}</p>
                </div>
                <Button variante="secundario" tamano="sm" onClick={salir}>
                  Cerrar sesión
                </Button>
              </div>
            </div>
          </div>
        ) : null}

        <div className="hidden border-t border-linea bg-surface-tenue md:block">
          <div className="mx-auto flex max-w-contenido items-center gap-3 px-4 sm:px-6">
            <div className="min-w-0 flex-1 overflow-x-auto py-1.5">
              <NavegacionSecundaria />
            </div>
            <NavLink
              to="/"
              className={({ isActive }) =>
                [
                  'flex-none rounded-[6px] px-3 py-1.5 text-xs font-semibold transition-colors',
                  isActive ? 'bg-brand-tenue text-brand' : 'text-muted hover:text-brand',
                ].join(' ')
              }
            >
              Inicio
            </NavLink>
          </div>
        </div>
      </header>

      <main
        id="contenido-principal"
        className="mx-auto w-full max-w-contenido flex-1 px-4 py-4 sm:px-6 sm:py-6"
      >
        <Outlet />
      </main>

      <footer className="border-t border-linea bg-surface">
        <div className="mx-auto max-w-contenido px-4 py-3 text-2xs uppercase tracking-[0.12em] text-muted sm:px-6">
          Molinera Sequeiros · Sistema local de inventario
        </div>
      </footer>
    </div>
  );
}
