import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AvisoErrores,
  Badge,
  Button,
  Card,
  CardBody,
  EmptyState,
  Field,
  Input,
  LoadingBlock,
  Modal,
  Notice,
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHeader,
  TableHead,
  TableRow,
  useToast,
} from '@/design-system';
import { claves } from '@/shared/api/clavesConsulta';
import { catalogoApi, importacionApi } from '@/shared/api/endpoints';
import { Decimal } from '@/shared/format/decimal';
import { errorDeLongitud, reglaDe } from '@/shared/contrato/reglas';
import { formatearCantidad } from '@/shared/format/formato';
import { useRetraso } from '@/shared/hooks/useRetraso';
import { esSinPermisos, mensajeDeError } from '@/shared/hooks/errores';
import { registrarOperacion } from '@/shared/estado/operaciones';
import { guardarArchivo } from '@/shared/utils/descargas';
import { useAutenticacion } from '@/shared/auth/ProveedorAutenticacion';
import { FormularioProducto, type DatosProductoFormulario } from './FormularioProducto';
import { ImportarCatalogo } from './ImportarCatalogo';
import type { Presentacion, Producto } from '@/shared/types/api';

/** Gestión de productos: catálogo paginado con búsqueda y alta/edición. */
export function Productos() {
  const { puede } = useAutenticacion();
  const [busqueda, setBusqueda] = useState('');
  const busquedaRetrasada = useRetraso(busqueda, 250);
  const [pagina, setPagina] = useState(1);
  const [modalAlta, setModalAlta] = useState(false);
  const [modalImportar, setModalImportar] = useState(false);
  const [productoEdicion, setProductoEdicion] = useState<Producto | null>(null);

  const cliente = useQueryClient();
  const { notificar } = useToast();

  const listado = useQuery({
    queryKey: claves.productos.listado({ q: busquedaRetrasada, pagina }),
    queryFn: () =>
      catalogoApi.listarProductos({
        q: busquedaRetrasada || undefined,
        pagina,
        tamano: 20,
      }),
  });

  const unidades = useQuery({
    queryKey: claves.productos.unidades,
    queryFn: () => catalogoApi.unidades(),
  });

  const categorias = useQuery({
    queryKey: claves.productos.categorias,
    queryFn: () => catalogoApi.categorias(),
  });

  const crear = useMutation({
    mutationFn: (datos: DatosProductoFormulario) =>
      catalogoApi.crearProducto({
        codigo: datos.codigo,
        nombre: datos.nombre,
        descripcion: datos.descripcion,
        categoria_id: datos.categoria_id,
        unidad_base_id: datos.unidad_base_id,
        stock_minimo_base: datos.stock_minimo_base,
        permite_fraccion: datos.permite_fraccion,
        activo: datos.activo,
        presentaciones: datos.presentaciones.map((item) => ({
          nombre: item.nombre,
          factor_base: item.factor_base,
          precio_venta: item.precio_venta,
          costo_referencia: item.costo_referencia,
          es_compra: item.es_compra,
          es_venta: item.es_venta,
          permite_fraccion: item.permite_fraccion,
        })),
      }),
    onSuccess: (producto) => {
      setModalAlta(false);
      registrarOperacion(`Alta de producto ${producto.codigo}`);
      notificar(`Producto «${producto.nombre}» creado.`, 'exito');
      cliente.invalidateQueries({ queryKey: ['catalogo'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  const actualizar = useMutation({
    mutationFn: (datos: {
      id: number;
      codigo: string;
      nombre: string;
      descripcion: string | null;
      stock_minimo_base: string;
      activo: boolean;
    }) =>
      catalogoApi.actualizarProducto(datos.id, {
        codigo: datos.codigo,
        nombre: datos.nombre,
        descripcion: datos.descripcion,
        stock_minimo_base: datos.stock_minimo_base,
        activo: datos.activo,
      }),
    onSuccess: (producto) => {
      setProductoEdicion(null);
      registrarOperacion(`Edición de producto ${producto.codigo}`);
      notificar(`Producto «${producto.nombre}» actualizado.`, 'exito');
      cliente.invalidateQueries({ queryKey: ['catalogo'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  const actualizarPresentacion = useMutation({
    mutationFn: (datos: {
      id: number;
      cambios: {
        nombre?: string;
        factor_base?: string;
        precio_venta?: string;
        costo_referencia?: string;
        permite_fraccion?: boolean;
        activo?: boolean;
      };
    }) => catalogoApi.actualizarPresentacion(datos.id, datos.cambios),
    onSuccess: (presentacion) => {
      registrarOperacion(`Edición de la presentación ${presentacion.nombre}`);
      notificar(`Presentación «${presentacion.nombre}» actualizada.`, 'exito');
      cliente.invalidateQueries({ queryKey: ['catalogo'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  const agregarPresentacion = useMutation({
    mutationFn: (datos: {
      productoId: number;
      cuerpo: {
        nombre: string;
        factor_base: string;
        precio_venta: string;
        costo_referencia: string;
        es_compra: boolean;
        es_venta: boolean;
        permite_fraccion: boolean;
      };
    }) => catalogoApi.agregarPresentacion(datos.productoId, datos.cuerpo),
    onSuccess: (presentacion) => {
      registrarOperacion(`Alta de la presentación ${presentacion.nombre}`);
      notificar(`Presentación «${presentacion.nombre}» añadida.`, 'exito');
      cliente.invalidateQueries({ queryKey: ['catalogo'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  const desactivarPresentacion = useMutation({
    mutationFn: (datos: { id: number; nombre: string }) =>
      catalogoApi.desactivarPresentacion(datos.id).then(() => datos),
    onSuccess: (datos) => {
      registrarOperacion(`Desactivación de la presentación ${datos.nombre}`);
      notificar(`Presentación «${datos.nombre}» desactivada.`, 'exito');
      cliente.invalidateQueries({ queryKey: ['catalogo'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  const [exportando, setExportando] = useState(false);

  /** Descarga el catálogo actual en un Excel que se puede volver a importar. */
  async function exportar() {
    setExportando(true);
    try {
      const archivo = await importacionApi.exportarCatalogo();
      guardarArchivo(archivo, 'catalogo-siv.xlsx');
      notificar('Se descargó el catálogo. Edítelo y vuelva a importarlo.', 'exito');
    } catch (error) {
      notificar(mensajeDeError(error), 'error');
    } finally {
      setExportando(false);
    }
  }

  const datos = listado.data;

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="etiqueta">Gestionar</p>
          <h1 className="mt-1 text-xl font-bold text-ink sm:text-2xl">Catálogo de productos</h1>
          <p className="mt-1 text-sm text-muted">
            Cada producto tiene una unidad base y presentaciones con equivalencias exactas.
          </p>
        </div>
        {puede('catalogo.gestionar') ? (
          <div className="flex flex-wrap gap-2">
            <Button
              variante="secundario"
              onClick={() => void exportar()}
              disabled={exportando}
              cargando={exportando}
              textoCargando="Exportando…"
            >
              Exportar catálogo
            </Button>
            <Button variante="secundario" onClick={() => setModalImportar(true)}>
              Importar desde Excel
            </Button>
            <Button variante="primario" onClick={() => setModalAlta(true)}>
              Nuevo producto
            </Button>
          </div>
        ) : null}
      </header>

      <Card titulo="Productos" subtitulo={`${datos?.total ?? 0} registros`}>
        <CardBody className="pb-2">
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-[260px] flex-1">
              <Field
                htmlFor="buscador-productos"
                etiqueta="Buscar producto"
                ejemplo="Nombre, código o descripción…"
              >
                <Input
                  id="buscador-productos"
                  value={busqueda}
                  onChange={(evento) => {
                    setBusqueda(evento.target.value);
                    setPagina(1);
                  }}
                  autoComplete="off"
                />
              </Field>
            </div>
          </div>
        </CardBody>

        {listado.isError ? (
          <div className="p-4">
            <Notice tono="error" titulo="No se pudo cargar el catálogo">
              {esSinPermisos(listado.error)
                ? 'No tienes permiso para consultar el catálogo.'
                : mensajeDeError(listado.error)}
            </Notice>
          </div>
        ) : listado.isLoading ? (
          <LoadingBlock etiqueta="Cargando productos…" />
        ) : (datos?.items.length ?? 0) === 0 ? (
          <EmptyState
            titulo="No hay productos que coincidan"
            descripcion="Ajusta la búsqueda o crea el primer producto del catálogo."
          />
        ) : (
          <Table descripcion="Catálogo de productos" minimoAncho={720}>
            <TableHead>
              <TableHeader>Código</TableHeader>
              <TableHeader>Producto</TableHeader>
              <TableHeader>Unidad base</TableHeader>
              <TableHeader className="text-right">Mínimo</TableHeader>
              <TableHeader className="text-right">Presentaciones</TableHeader>
              <TableHeader>Estado</TableHeader>
              <TableHeader>Acciones</TableHeader>
            </TableHead>
            <TableBody>
              {datos?.items.map((producto) => {
                const presentacionesActivas = producto.presentaciones.filter(
                  (item) => item.activo,
                ).length;
                return (
                  <TableRow key={producto.id}>
                    <TableCell className="numero text-xs text-muted">{producto.codigo}</TableCell>
                    <TableCell>
                      <span className="whitespace-nowrap font-semibold text-ink">
                        {producto.nombre}
                      </span>
                      {producto.categoria ? (
                        <span className="ml-2 text-xs text-muted">{producto.categoria}</span>
                      ) : null}
                    </TableCell>
                    <TableCell className="text-xs">{producto.unidad_base ?? '—'}</TableCell>
                    <TableCell numerica className="text-xs">
                      {formatearCantidad(producto.stock_minimo_base)}
                    </TableCell>
                    <TableCell numerica className="text-xs">
                      {presentacionesActivas > 0 ? (
                        presentacionesActivas
                      ) : (
                        <Badge tono="aviso">Sin presentación</Badge>
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge tono={producto.activo ? 'marca' : 'neutro'}>
                        {producto.activo ? 'Activo' : 'Inactivo'}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {puede('catalogo.gestionar') ? (
                        <Button
                          variante="secundario"
                          tamano="sm"
                          onClick={() => setProductoEdicion(producto)}
                        >
                          Editar
                        </Button>
                      ) : null}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
            <TableFooter>
              <td className="px-3 py-2 text-xs text-muted" colSpan={6}>
                Página {datos?.pagina} de {datos?.paginas || 1} · {datos?.total ?? 0} productos
              </td>
              <td className="px-3 py-2">
                <div className="flex justify-end gap-2">
                  <Button
                    variante="secundario"
                    tamano="sm"
                    disabled={pagina <= 1}
                    onClick={() => setPagina((actual) => Math.max(1, actual - 1))}
                  >
                    Anterior
                  </Button>
                  <Button
                    variante="secundario"
                    tamano="sm"
                    disabled={pagina >= (datos?.paginas ?? 1)}
                    onClick={() => setPagina((actual) => actual + 1)}
                  >
                    Siguiente
                  </Button>
                </div>
              </td>
            </TableFooter>
          </Table>
        )}
      </Card>

      {/* --- Importación desde Excel --- */}
      {modalImportar ? (
        <ImportarCatalogo abierto onCerrar={() => setModalImportar(false)} />
      ) : null}

      {/* --- Alta de producto --- */}
      <Modal
        abierto={modalAlta}
        titulo="Nuevo producto"
        descripcion="Define la unidad base y las presentaciones con su equivalencia exacta."
        ancho="xl"
        onCerrar={() => setModalAlta(false)}
      >
        {unidades.isLoading || categorias.isLoading ? (
          <LoadingBlock etiqueta="Cargando catálogos base…" />
        ) : (
          <FormularioProducto
            unidades={unidades.data ?? []}
            categorias={categorias.data ?? []}
            guardando={crear.isPending}
            error={crear.isError ? crear.error : null}
            onCancelar={() => setModalAlta(false)}
            onEnviar={(datos) => crear.mutate(datos)}
          />
        )}
      </Modal>

      {/* --- Edición de producto --- */}
      <Modal
        abierto={productoEdicion !== null}
        titulo={`Editar ${productoEdicion?.nombre ?? ''}`}
        descripcion="Los cambios de precio y factor no alteran las operaciones ya confirmadas."
        onCerrar={() => setProductoEdicion(null)}
      >
        {productoEdicion ? (
          <FormularioEdicion
            producto={productoEdicion}
            guardando={actualizar.isPending}
            error={actualizar.isError ? actualizar.error : null}
            onCancelar={() => setProductoEdicion(null)}
            onEnviar={(datos) => actualizar.mutate({ id: productoEdicion.id, ...datos })}
            onGuardarPresentacion={(datos) => actualizarPresentacion.mutate(datos)}
            onAgregarPresentacion={(datos) => agregarPresentacion.mutate(datos)}
            onDesactivarPresentacion={(datos) => desactivarPresentacion.mutate(datos)}
            guardandoPresentacion={
              actualizarPresentacion.isPending ||
              agregarPresentacion.isPending ||
              desactivarPresentacion.isPending
            }
          />
        ) : null}
      </Modal>
    </div>
  );
}

interface DatosPresentacion {
  nombre: string;
  factor_base: string;
  precio_venta: string;
  costo_referencia: string;
  permite_fraccion: boolean;
  activo: boolean;
}

function FormularioEdicion({
  producto,
  onCancelar,
  onEnviar,
  guardando,
  error,
  onGuardarPresentacion,
  onAgregarPresentacion,
  onDesactivarPresentacion,
  guardandoPresentacion,
}: {
  producto: Producto;
  onCancelar: () => void;
  onEnviar: (datos: {
    codigo: string;
    nombre: string;
    descripcion: string | null;
    stock_minimo_base: string;
    activo: boolean;
  }) => void;
  guardando: boolean;
  error: unknown;
  onGuardarPresentacion: (datos: {
    id: number;
    cambios: Partial<DatosPresentacion>;
  }) => void;
  onAgregarPresentacion: (datos: {
    productoId: number;
    cuerpo: DatosPresentacion & { es_compra: boolean; es_venta: boolean };
  }) => void;
  onDesactivarPresentacion: (datos: { id: number; nombre: string }) => void;
  guardandoPresentacion: boolean;
}) {
  const [codigo, setCodigo] = useState(producto.codigo);
  const [nombre, setNombre] = useState(producto.nombre);
  const [descripcion, setDescripcion] = useState(producto.descripcion ?? '');
  const [stockMinimo, setStockMinimo] = useState(producto.stock_minimo_base);
  const [activo, setActivo] = useState(producto.activo);

  // Las mismas reglas que aplica el backend (ver `ProductoUpdate`).
  const errores: string[] = [];
  if (!codigo.trim()) errores.push('El código es obligatorio.');
  else {
    const error = errorDeLongitud(codigo, reglaDe('productos_edicion', 'codigo'), 'El código');
    if (error) errores.push(error);
  }
  if (!nombre.trim()) errores.push('El nombre es obligatorio.');
  else {
    const error = errorDeLongitud(nombre, reglaDe('productos_edicion', 'nombre'), 'El nombre');
    if (error) errores.push(error);
  }
  const stockNumero = Decimal.intentarDesde(stockMinimo);
  if (stockNumero === null) {
    errores.push('El stock mínimo debe ser un número.');
  } else if (stockNumero.comparar(0) < 0) {
    errores.push('El stock mínimo no puede ser negativo.');
  }

  return (
    <div className="flex flex-col gap-4">
      {error ? (
        <AvisoErrores error={error} titulo="No se pudo guardar el producto" />
      ) : null}

      {errores.length > 0 ? (
        <Notice tono="error" titulo="Revise los datos antes de guardar">
          <ul className="list-disc pl-5">
            {errores.map((mensaje) => (
              <li key={mensaje}>{mensaje}</li>
            ))}
          </ul>
        </Notice>
      ) : null}

      <Field
        htmlFor="edicion-codigo"
        etiqueta="Código"
        ejemplo="VMP-POLLOS-CRECIMIENTO-X-40-KG"
        ayuda="Debe relacionarse con el nombre del producto."
        obligatorio
        error={!codigo.trim() ? 'El código es obligatorio.' : undefined}
      >
        <Input
          id="edicion-codigo"
          className="numero"
          invalido={!codigo.trim()}
          value={codigo}
          onChange={(e) => setCodigo(e.target.value)}
        />
      </Field>

      <Field
        htmlFor="edicion-nombre"
        etiqueta="Nombre"
        ejemplo="Arroz a granel"
        obligatorio
        error={!nombre.trim() ? 'El nombre es obligatorio.' : undefined}
      >
        <Input
          id="edicion-nombre"
          invalido={!nombre.trim()}
          value={nombre}
          onChange={(e) => setNombre(e.target.value)}
        />
      </Field>

      <Field
        htmlFor="edicion-descripcion"
        etiqueta="Descripción"
        ejemplo="Arroz pilado de la marca Genérica"
      >
        <Input
          id="edicion-descripcion"
          value={descripcion}
          onChange={(e) => setDescripcion(e.target.value)}
        />
      </Field>

      <Field
        htmlFor="edicion-stock-minimo"
        etiqueta="Stock mínimo"
        ejemplo="10000"
        ayuda={`Expresado en ${(producto.unidad_base ?? 'unidad base').toLowerCase()}.`}
        error={
          stockNumero === null
            ? 'El stock mínimo debe ser un número.'
            : stockNumero.comparar(0) < 0
              ? 'El stock mínimo no puede ser negativo.'
              : undefined
        }
      >
        <Input
          id="edicion-stock-minimo"
          className="numero"
          inputMode="decimal"
          invalido={stockNumero === null || stockNumero.comparar(0) < 0}
          value={stockMinimo}
          onChange={(e) => setStockMinimo(e.target.value)}
        />
      </Field>

      <label className="flex items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={activo} onChange={(e) => setActivo(e.target.checked)} />
        Producto activo (disponible en el punto de venta)
      </label>

      <section>
        <h3 className="etiqueta mb-1">Presentaciones de venta</h3>
        <p className="mb-2 text-xs text-muted">
          El empaque por el que se vende el producto, su equivalencia y su precio.
          Los cambios no alteran las operaciones ya confirmadas.
        </p>
        {producto.presentaciones.length === 0 ? (
          <p className="text-sm text-muted">
            Este producto no tiene presentaciones registradas: sin empaque no se puede vender.
          </p>
        ) : (
          <ul className="flex flex-col gap-3">
            {producto.presentaciones.map((item) => (
              <li key={item.id}>
                <EditorPresentacion
                  presentacion={item}
                  unidadBase={producto.unidad_base ?? 'und'}
                  guardando={guardandoPresentacion}
                  onGuardar={(cambios) =>
                    onGuardarPresentacion({ id: item.id, cambios })
                  }
                  onDesactivar={() =>
                    onDesactivarPresentacion({ id: item.id, nombre: item.nombre })
                  }
                />
              </li>
            ))}
          </ul>
        )}

        <div className="mt-4 border-t border-linea pt-3">
          <h4 className="etiqueta mb-2">Añadir una presentación</h4>
          <FormularioNuevaPresentacion
            productoId={producto.id}
            unidadBase={producto.unidad_base ?? 'und'}
            guardando={guardandoPresentacion}
            onAgregar={(cuerpo) => onAgregarPresentacion({ productoId: producto.id, cuerpo })}
          />
        </div>
      </section>

      <div className="flex flex-wrap justify-end gap-2 border-t border-linea pt-3">
        <Button variante="secundario" onClick={onCancelar}>
          Cancelar
        </Button>
        <Button
          variante="primario"
          cargando={guardando}
          textoCargando="Guardando…"
          disabled={errores.length > 0}
          onClick={() =>
            onEnviar({
              codigo: codigo.trim(),
              nombre: nombre.trim(),
              descripcion: descripcion.trim() || null,
              stock_minimo_base: (Decimal.intentarDesde(stockMinimo)?.aTexto() ?? '0'),
              activo,
            })
          }
        >
          Guardar cambios
        </Button>
      </div>
    </div>
  );
}

/** Campos de una presentación de venta, con su botón de guardar. */
function EditorPresentacion({
  presentacion,
  unidadBase,
  guardando,
  onGuardar,
  onDesactivar,
}: {
  presentacion: Presentacion;
  unidadBase: string;
  guardando: boolean;
  onGuardar: (cambios: Partial<DatosPresentacion>) => void;
  onDesactivar: () => void;
}) {
  const [nombre, setNombre] = useState(presentacion.nombre);
  const [factor, setFactor] = useState(presentacion.factor_base);
  const [precio, setPrecio] = useState(presentacion.precio_venta);
  const [costo, setCosto] = useState(presentacion.costo_referencia ?? '0');
  const [fraccion, setFraccion] = useState(presentacion.permite_fraccion);
  const [activo, setActivo] = useState(presentacion.activo);

  const factorNumero = Decimal.intentarDesde(factor);
  const factorValido = factorNumero !== null && factorNumero.comparar(0) > 0;
  const precioNumero = Decimal.intentarDesde(precio);
  const costoNumero = Decimal.intentarDesde(costo);
  const preciosValidos =
    precioNumero !== null &&
    precioNumero.comparar(0) >= 0 &&
    costoNumero !== null &&
    costoNumero.comparar(0) >= 0;
  const nombreValido = nombre.trim().length > 0;

  return (
    <div
      className={[
        'rounded-[8px] border px-3 py-3',
        presentacion.activo ? 'border-linea bg-surface' : 'border-linea bg-surface-tenue',
      ].join(' ')}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          htmlFor={`presentacion-nombre-${presentacion.id}`}
          etiqueta="Presentación de venta"
          ejemplo="saco 40 kg"
          error={!nombreValido ? 'El nombre es obligatorio.' : undefined}
        >
          <Input
            id={`presentacion-nombre-${presentacion.id}`}
            invalido={!nombreValido}
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
          />
        </Field>
        <Field
          htmlFor={`presentacion-factor-${presentacion.id}`}
          etiqueta="Equivalencia"
          ejemplo="1"
          ayuda={`Cuántas ${unidadBase.toLowerCase()} tiene una presentación.`}
          error={!factorValido ? 'La equivalencia debe ser mayor que cero.' : undefined}
        >
          <Input
            id={`presentacion-factor-${presentacion.id}`}
            className="numero"
            inputMode="decimal"
            invalido={!factorValido}
            value={factor}
            onChange={(e) => setFactor(e.target.value)}
          />
        </Field>
        <Field
          htmlFor={`presentacion-precio-${presentacion.id}`}
          etiqueta="Precio de venta"
          ejemplo="150.00"
          error={
            precioNumero === null || precioNumero.comparar(0) < 0
              ? 'El precio debe ser un número no negativo.'
              : undefined
          }
        >
          <Input
            id={`presentacion-precio-${presentacion.id}`}
            className="numero"
            inputMode="decimal"
            invalido={precioNumero === null || precioNumero.comparar(0) < 0}
            value={precio}
            onChange={(e) => setPrecio(e.target.value)}
          />
        </Field>
        <Field
          htmlFor={`presentacion-costo-${presentacion.id}`}
          etiqueta="Costo de referencia"
          ejemplo="120.00"
          ayuda="Costo aproximado de compra."
          error={
            costoNumero === null || costoNumero.comparar(0) < 0
              ? 'El costo debe ser un número no negativo.'
              : undefined
          }
        >
          <Input
            id={`presentacion-costo-${presentacion.id}`}
            className="numero"
            inputMode="decimal"
            invalido={costoNumero === null || costoNumero.comparar(0) < 0}
            value={costo}
            onChange={(e) => setCosto(e.target.value)}
          />
        </Field>
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-4">
        <label className="flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            checked={fraccion}
            onChange={(e) => setFraccion(e.target.checked)}
          />
          Admite media unidad (½ saco)
        </label>
        <label className="flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            checked={activo}
            onChange={(e) => setActivo(e.target.checked)}
          />
          Disponible para la venta
        </label>
      </div>

      <div className="mt-3 flex flex-wrap justify-end gap-2">
        {presentacion.activo ? (
          <Button variante="secundario" tamano="sm" onClick={onDesactivar} disabled={guardando}>
            Desactivar
          </Button>
        ) : null}
        <Button
          variante="primario"
          tamano="sm"
          disabled={guardando || !nombreValido || !factorValido || !preciosValidos}
          onClick={() =>
            onGuardar({
              nombre: nombre.trim(),
              factor_base: (factorNumero?.aTexto() ?? '1'),
              precio_venta: (precioNumero?.aTexto() ?? '0'),
              costo_referencia: (costoNumero?.aTexto() ?? '0'),
              permite_fraccion: fraccion,
              activo,
            })
          }
        >
          Guardar presentación
        </Button>
      </div>
    </div>
  );
}

/** Alta de una presentación nueva para un producto. */
function FormularioNuevaPresentacion({
  productoId,
  unidadBase,
  guardando,
  onAgregar,
}: {
  productoId: number;
  unidadBase: string;
  guardando: boolean;
  onAgregar: (cuerpo: DatosPresentacion & { es_compra: boolean; es_venta: boolean }) => void;
}) {
  const [nombre, setNombre] = useState('');
  const [factor, setFactor] = useState('1');
  const [precio, setPrecio] = useState('0');
  const [costo, setCosto] = useState('0');
  const [fraccion, setFraccion] = useState(false);

  const factorNumero = Decimal.intentarDesde(factor);
  const factorValido = factorNumero !== null && factorNumero.comparar(0) > 0;
  const precioNumero = Decimal.intentarDesde(precio);
  const costoNumero = Decimal.intentarDesde(costo);
  const preciosValidos =
    precioNumero !== null &&
    precioNumero.comparar(0) >= 0 &&
    costoNumero !== null &&
    costoNumero.comparar(0) >= 0;
  const nombreValido = nombre.trim().length > 0;

  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          htmlFor={`nueva-presentacion-nombre-${productoId}`}
          etiqueta="Presentación"
          ejemplo="saco 20 kg"
          error={!nombreValido ? 'El nombre es obligatorio.' : undefined}
        >
          <Input
            id={`nueva-presentacion-nombre-${productoId}`}
            invalido={!nombreValido}
            value={nombre}
            onChange={(e) => setNombre(e.target.value)}
          />
        </Field>
        <Field
          htmlFor={`nueva-presentacion-factor-${productoId}`}
          etiqueta="Equivalencia"
          ejemplo="1"
          ayuda={`Cuántas ${unidadBase.toLowerCase()} tiene una presentación.`}
          error={!factorValido ? 'La equivalencia debe ser mayor que cero.' : undefined}
        >
          <Input
            id={`nueva-presentacion-factor-${productoId}`}
            className="numero"
            inputMode="decimal"
            invalido={!factorValido}
            value={factor}
            onChange={(e) => setFactor(e.target.value)}
          />
        </Field>
        <Field
          htmlFor={`nueva-presentacion-precio-${productoId}`}
          etiqueta="Precio de venta"
          ejemplo="150.00"
        >
          <Input
            id={`nueva-presentacion-precio-${productoId}`}
            className="numero"
            inputMode="decimal"
            value={precio}
            onChange={(e) => setPrecio(e.target.value)}
          />
        </Field>
        <Field
          htmlFor={`nueva-presentacion-costo-${productoId}`}
          etiqueta="Costo de referencia"
          ejemplo="120.00"
        >
          <Input
            id={`nueva-presentacion-costo-${productoId}`}
            className="numero"
            inputMode="decimal"
            value={costo}
            onChange={(e) => setCosto(e.target.value)}
          />
        </Field>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            checked={fraccion}
            onChange={(e) => setFraccion(e.target.checked)}
          />
          Admite media unidad (½ saco)
        </label>
        <Button
          variante="secundario"
          tamano="sm"
          disabled={guardando || !nombreValido || !factorValido || !preciosValidos}
          onClick={() => {
            onAgregar({
              nombre: nombre.trim(),
              factor_base: factorNumero?.aTexto() ?? '1',
              precio_venta: precioNumero?.aTexto() ?? '0',
              costo_referencia: costoNumero?.aTexto() ?? '0',
              permite_fraccion: fraccion,
              activo: true,
              es_compra: true,
              es_venta: true,
            });
            setNombre('');
            setFactor('1');
            setPrecio('0');
            setCosto('0');
            setFraccion(false);
          }}
        >
          Añadir presentación
        </Button>
      </div>
    </div>
  );
}
