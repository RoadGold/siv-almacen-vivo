import { useMemo, useState } from 'react';
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import {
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
  TableHeader,
  TableHead,
  TableRow,
  useToast,
} from '@/design-system';
import { claves } from '@/shared/api/clavesConsulta';
import { abastecimientosApi, catalogoApi, proveedoresApi } from '@/shared/api/endpoints';
import { Decimal } from '@/shared/format/decimal';
import { parsearEntradaNumerica } from '@/shared/format/entrada';
import { reglaDe } from '@/shared/contrato/reglas';
import {
  formatearCantidad,
  formatearEnUnidadLegible,
  formatearFecha,
  formatearMoneda,
  hoyISO,
} from '@/shared/format/formato';
import { useRetraso } from '@/shared/hooks/useRetraso';
import { esSinPermisos, mensajeDeError } from '@/shared/hooks/errores';
import { registrarOperacion } from '@/shared/estado/operaciones';
import { FilaIngreso, type DatosLineaIngreso } from './FilaIngreso';
import type {
  Abastecimiento,
  DetalleAbastecimiento,
  PrevisualizacionAbastecimiento,
  Proveedor,
} from '@/shared/types/api';

/**
 * Detalle de una línea de abastecimiento con el lote que generó.
 * El backend añade `lote_id` y `lote_codigo` a cada detalle del ingreso.
 */
interface DetalleAbastecimientoConLote extends DetalleAbastecimiento {
  lote_id?: number | null;
  lote_codigo?: string | null;
}

type AbastecimientoConLote = Omit<Abastecimiento, 'detalles'> & {
  detalles: DetalleAbastecimientoConLote[];
};

const PASOS = [
  { numero: 1, titulo: 'Proveedor' },
  { numero: 2, titulo: 'Productos' },
  { numero: 3, titulo: 'Revisar y confirmar' },
];

/** Pantalla RECIBIR: ingreso de mercadería en tres pasos visibles. */
export function Recibir() {
  const [paso, setPaso] = useState(1);
  const [proveedor, setProveedor] = useState<Proveedor | null>(null);
  const [busquedaProveedor, setBusquedaProveedor] = useState('');
  const busquedaProveedorRetrasada = useRetraso(busquedaProveedor, 250);

  const [documento, setDocumento] = useState('');
  const [fecha, setFecha] = useState(hoyISO());
  const [observaciones, setObservaciones] = useState('');

  const [lineas, setLineas] = useState<DatosLineaIngreso[]>([]);
  const [busquedaProducto, setBusquedaProducto] = useState('');
  const busquedaProductoRetrasada = useRetraso(busquedaProducto, 250);

  const [previa, setPrevia] = useState<PrevisualizacionAbastecimiento | null>(null);
  const [modalImpacto, setModalImpacto] = useState(false);
  const [ingresoRegistrado, setIngresoRegistrado] = useState<AbastecimientoConLote | null>(null);

  const cliente = useQueryClient();
  const { notificar } = useToast();

  const consultaProveedores = useQuery({
    queryKey: claves.proveedores.listado({ q: busquedaProveedorRetrasada }),
    queryFn: () =>
      proveedoresApi.listar({
        q: busquedaProveedorRetrasada || undefined,
        pagina: 1,
        tamano: 20,
      }),
  });

  const consultaProductosProveedor = useQuery({
    queryKey: claves.proveedores.productos(proveedor?.id ?? 0),
    queryFn: () => proveedoresApi.productos(proveedor!.id),
    enabled: Boolean(proveedor),
  });

  // Se necesitan las presentaciones de compra de cada producto habitual.
  const habituales = useMemo(
    () => (consultaProductosProveedor.data ?? []).slice(0, 30),
    [consultaProductosProveedor.data],
  );

  const detalleHabituales = useQueries({
    queries: habituales.map((item) => ({
      queryKey: claves.productos.detalle(item.producto_id),
      queryFn: () => catalogoApi.obtenerProducto(item.producto_id),
      staleTime: 5 * 60_000,
    })),
  });

  const consultaCatalogo = useQuery({
    queryKey: claves.productos.listado({ q: busquedaProductoRetrasada, extra: 'ingreso' }),
    queryFn: () =>
      catalogoApi.listarProductos({
        q: busquedaProductoRetrasada || undefined,
        pagina: 1,
        tamano: 12,
      }),
    enabled: paso === 2 && busquedaProductoRetrasada.trim().length > 0,
  });

  /**
   * Añade una línea al ingreso.
   *
   * **Cada línea es un lote distinto**: si el mismo producto y la misma
   * presentación ya están en el ingreso, se crea una línea nueva (otro lote)
   * en vez de pisar la anterior. Así se puede registrar, por ejemplo, dos
   * entregas del mismo saco con precios distintos, y los lotes quedan
   * separados con su propio costo y su propio precio de venta.
   *
   * Para corregir una errata se edita el campo directamente en el resumen.
   */
  function agregarLinea(datos: DatosLineaIngreso) {
    setLineas((actuales) => [...actuales, datos]);
  }

  /** Producto y presentación que se repiten en el ingreso (cada uno, un lote). */
  const productosRepetidos = useMemo(() => {
    const conteo = new Map<string, { nombre: string; veces: number }>();
    for (const linea of lineas) {
      const clave = `${linea.producto_id}-${linea.presentacion_id}`;
      const actual = conteo.get(clave);
      if (actual) {
        actual.veces += 1;
      } else {
        conteo.set(clave, { nombre: linea.producto_nombre, veces: 1 });
      }
    }
    return [...conteo.values()].filter((item) => item.veces > 1);
  }, [lineas]);

  function quitarLinea(indice: number) {
    setLineas((actuales) => actuales.filter((_, posicion) => posicion !== indice));
  }

  function cambiarCampoLinea(
    indice: number,
    campo: 'cantidad' | 'costo_unitario' | 'costo_transporte' | 'precio_venta',
    valor: string,
  ) {
    setLineas((actuales) =>
      actuales.map((item, posicion) => (posicion === indice ? { ...item, [campo]: valor } : item)),
    );
  }

  /**
   * Revisa cada línea del ingreso: la cantidad debe ser un número mayor que
   * cero y el costo, transporte y precio un número no negativo.
   */
  const erroresLinea = useMemo(() => {
    const errores: Record<number, string> = {};
    lineas.forEach((linea, indice) => {
      const cantidad = parsearEntradaNumerica(linea.cantidad);
      const costo = parsearEntradaNumerica(linea.costo_unitario);
      const transporte =
        (linea.costo_transporte ?? '').trim() === ''
          ? '0'
          : parsearEntradaNumerica(linea.costo_transporte);
      const precio = parsearEntradaNumerica(linea.precio_venta);
      if (cantidad === '') {
        errores[indice] = 'La cantidad no tiene un valor numérico.';
      } else if (Decimal.desde(cantidad).comparar(0) <= 0) {
        errores[indice] = 'La cantidad debe ser mayor que cero.';
      } else if (costo === '') {
        errores[indice] = 'El costo unitario no tiene un valor numérico.';
      } else if (Decimal.desde(costo).comparar(0) < 0) {
        errores[indice] = 'El costo unitario no puede ser negativo.';
      } else if (transporte === '') {
        errores[indice] = 'El transporte no tiene un valor numérico.';
      } else if (Decimal.desde(transporte).comparar(0) < 0) {
        errores[indice] = 'El transporte no puede ser negativo.';
      } else if (precio === '') {
        errores[indice] = 'El precio de venta no tiene un valor numérico.';
      } else if (Decimal.desde(precio).comparar(0) < 0) {
        errores[indice] = 'El precio de venta no puede ser negativo.';
      }
    });
    return errores;
  }, [lineas]);

  const lineasInvalidas = Object.keys(erroresLinea).length;
  const puedeConfirmar = lineas.length > 0 && lineasInvalidas === 0;

  const total = useMemo(
    () =>
      lineas.reduce(
        (acumulado, linea) =>
          acumulado.suma(
            Decimal.desde(parsearEntradaNumerica(linea.cantidad))
              .multiplica(parsearEntradaNumerica(linea.costo_unitario))
              .suma(parsearEntradaNumerica(linea.costo_transporte || '0') || '0'),
          ),
        Decimal.cero(),
      ),
    [lineas],
  );

  /** Desglose de una línea: mercadería, transporte y total. */
  const desglose = useMemo(
    () =>
      lineas.map((linea) => {
        const cantidad = Decimal.desde(parsearEntradaNumerica(linea.cantidad) || '0');
        const costo = Decimal.desde(parsearEntradaNumerica(linea.costo_unitario) || '0');
        const transporteUnitario = Decimal.desde(
          parsearEntradaNumerica(linea.costo_transporte || '0') || '0',
        );
        const transporte = cantidad.multiplica(transporteUnitario);
        return {
          id: linea.id,
          mercaderia: cantidad.multiplica(costo),
          transporte,
          total: cantidad.multiplica(costo).suma(transporte),
        };
      }),
    [lineas],
  );

  const totalTransporte = useMemo(
    () =>
      desglose.reduce(
        (acumulado, item) => acumulado.suma(item.transporte),
        Decimal.cero(),
      ),
    [desglose],
  );

  const totalMercaderia = useMemo(
    () =>
      desglose.reduce(
        (acumulado, item) => acumulado.suma(item.mercaderia),
        Decimal.cero(),
      ),
    [desglose],
  );

  const impacto = useMemo(
    () =>
      lineas.map((linea) => ({
        id: linea.id,
        texto: `${linea.producto_nombre} +${formatearCantidad(
          Decimal.desde(parsearEntradaNumerica(linea.cantidad)).multiplica(linea.factor_base),
        )} ${linea.unidad_base?.toLowerCase() ?? 'und'}`,
      })),
    [lineas],
  );

  function cuerpoIngreso() {
    return {
      proveedor_id: proveedor!.id,
      fecha,
      documento: documento.trim() || null,
      observaciones: observaciones.trim() || null,
      lineas: lineas.map((linea) => ({
        producto_id: linea.producto_id,
        presentacion_id: linea.presentacion_id,
        cantidad: parsearEntradaNumerica(linea.cantidad),
        costo_unitario: parsearEntradaNumerica(linea.costo_unitario),
        costo_transporte_unitario: parsearEntradaNumerica(linea.costo_transporte || '0') || '0',
        precio_venta: parsearEntradaNumerica(linea.precio_venta),
      })),
    };
  }

  const previsualizar = useMutation({
    mutationFn: () => abastecimientosApi.previsualizar(cuerpoIngreso()),
    onSuccess: (respuesta) => {
      setPrevia(respuesta);
      setModalImpacto(true);
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  const confirmar = useMutation({
    mutationFn: () => abastecimientosApi.confirmar(cuerpoIngreso()),
    onSuccess: (ingreso) => {
      setIngresoRegistrado(ingreso as AbastecimientoConLote);
      setModalImpacto(false);
      setPrevia(null);
      setLineas([]);
      setPaso(1);
      registrarOperacion(`Ingreso ${ingreso.numero}`);
      notificar(`Ingreso ${ingreso.numero} registrado correctamente.`, 'exito');
      cliente.invalidateQueries({ queryKey: ['inventario'] });
      cliente.invalidateQueries({ queryKey: ['abastecimientos'] });
      cliente.invalidateQueries({ queryKey: ['dashboard'] });
      cliente.invalidateQueries({ queryKey: ['reportes'] });
      cliente.invalidateQueries({ queryKey: ['lotes'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  function reiniciar() {
    setIngresoRegistrado(null);
    setProveedor(null);
    setLineas([]);
    setDocumento('');
    setObservaciones('');
    setPaso(1);
  }

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="etiqueta">Estación · Recibir</p>
          <h1 className="mt-1 text-xl font-bold text-ink sm:text-2xl">Recibir mercadería</h1>
          <p className="mt-1 text-sm text-muted">
            Elige el proveedor, registra los productos y revisa el impacto antes de confirmar.
          </p>
        </div>
        {ingresoRegistrado ? (
          <div className="flex flex-wrap gap-2">
            <Badge tono="marca">Ingreso {ingresoRegistrado.numero} confirmado</Badge>
            <Button variante="acento" onClick={reiniciar}>
              Nuevo ingreso
            </Button>
          </div>
        ) : null}
      </header>

      {/* --- Detalle del ingreso confirmado (con el lote de cada línea) --- */}
      {ingresoRegistrado ? (
        <Card
          titulo={`Detalle del ingreso ${ingresoRegistrado.numero}`}
          subtitulo="Cada línea quedó registrada en su propio lote, con su precio y su costo"
        >
          <Table descripcion="Líneas del ingreso confirmado con su lote" minimoAncho={720}>
            <TableHead>
              <TableHeader>Producto</TableHeader>
              <TableHeader>Presentación</TableHeader>
              <TableHeader className="text-right">Cantidad</TableHeader>
              <TableHeader className="text-right">Costo unitario</TableHeader>
              <TableHeader className="text-right">Transporte</TableHeader>
              <TableHeader className="text-right">Subtotal</TableHeader>
              <TableHeader>Lote</TableHeader>
            </TableHead>
            <TableBody>
              {ingresoRegistrado.detalles.map((detalle) => (
                <TableRow key={detalle.id}>
                  <TableCell>
                    <span className="whitespace-nowrap font-semibold text-ink">{detalle.producto_nombre}</span>
                    {detalle.producto_codigo ? (
                      <span className="ml-2 text-xs text-muted">{detalle.producto_codigo}</span>
                    ) : null}
                  </TableCell>
                  <TableCell>{detalle.presentacion_nombre ?? '—'}</TableCell>
                  <TableCell numerica>{formatearCantidad(detalle.cantidad)}</TableCell>
                  <TableCell numerica>{formatearMoneda(detalle.costo_unitario)}</TableCell>
                  <TableCell numerica>
                    {formatearMoneda(detalle.costo_transporte ?? '0')}
                  </TableCell>
                  <TableCell numerica>{formatearMoneda(detalle.subtotal)}</TableCell>
                  <TableCell>
                    {detalle.lote_codigo ? (
                      <span className="numero text-xs font-semibold text-ink">
                        {detalle.lote_codigo}
                      </span>
                    ) : (
                      <span className="text-xs text-muted">—</span>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      ) : null}

      {/* --- Pasos visibles --- */}
      <ol className="flex flex-wrap items-center gap-2" aria-label="Pasos del ingreso">
        {PASOS.map((item, indice) => {
          const activo = paso === item.numero;
          const completado = paso > item.numero;
          return (
            <li key={item.numero} className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  if (item.numero === 1) setPaso(1);
                  if (item.numero === 2 && proveedor) setPaso(2);
                  if (item.numero === 3 && lineas.length > 0) setPaso(3);
                }}
                className={[
                  'flex items-center gap-2 rounded-[6px] border px-3 py-1.5 text-sm transition-colors',
                  activo
                    ? 'border-brand bg-brand text-sobre-brand'
                    : completado
                      ? 'border-brand bg-brand-tenue text-brand'
                      : 'border-linea bg-surface text-muted',
                ].join(' ')}
                aria-current={activo ? 'step' : undefined}
              >
                <span className="font-bold numero">{item.numero}.</span>
                <span>{item.titulo}</span>
                {completado ? <span aria-hidden="true">✓</span> : null}
              </button>
              {indice < PASOS.length - 1 ? (
                <span aria-hidden="true" className="text-muted">
                  →
                </span>
              ) : null}
            </li>
          );
        })}
      </ol>

      {/* --- Paso 1: proveedor --- */}
      {paso === 1 ? (
        <Card titulo="Paso 1 · Proveedor" subtitulo="Selecciona quién suministró la mercadería">
          <CardBody>
            <div className="mb-4 flex flex-wrap items-end gap-2">
              <div className="min-w-[260px] flex-1">
                <Field
                  htmlFor="buscador-proveedor"
                  etiqueta="Buscar proveedor"
                  ejemplo="Razón social, código o RUC…"
                  compacto
                >
                  <Input
                    id="buscador-proveedor"
                    value={busquedaProveedor}
                    onChange={(evento) => setBusquedaProveedor(evento.target.value)}
                    autoComplete="off"
                  />
                </Field>
              </div>
            </div>

            {consultaProveedores.isError ? (
              <Notice tono="error" titulo="No se pudieron cargar los proveedores">
                {esSinPermisos(consultaProveedores.error)
                  ? 'No tienes permiso para consultar los proveedores.'
                  : mensajeDeError(consultaProveedores.error)}
              </Notice>
            ) : consultaProveedores.isLoading ? (
              <LoadingBlock etiqueta="Cargando proveedores…" />
            ) : (consultaProveedores.data?.items.length ?? 0) === 0 ? (
              <EmptyState
                titulo="No hay proveedores que coincidan"
                descripcion="Crea el proveedor en Gestionar → Proveedores si todavía no existe."
              />
            ) : (
              <ul className="divide-y divide-linea">
                {consultaProveedores.data?.items.map((item) => (
                  <li key={item.id} className="flex items-center justify-between gap-3 py-2">
                    <div>
                      <p className="text-sm font-semibold text-ink">
                        {item.razon_social}
                        {item.nombre_comercial ? (
                          <span className="ml-2 text-xs font-normal text-muted">
                            {item.nombre_comercial}
                          </span>
                        ) : null}
                      </p>
                      <p className="text-xs text-muted">
                        Código {item.codigo}
                        {item.ruc ? ` · RUC ${item.ruc}` : ''}
                        {item.telefono ? ` · ${item.telefono}` : ''}
                      </p>
                    </div>
                    <Button
                      variante="primario"
                      tamano="sm"
                      onClick={() => {
                        setProveedor(item);
                        setPaso(2);
                      }}
                    >
                      Elegir
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      ) : null}

      {/* --- Paso 2: productos --- */}
      {paso === 2 && proveedor ? (
        <div className="flex flex-col gap-4">
          <Card
            titulo="Paso 2 · Productos"
            subtitulo={`Proveedor: ${proveedor.razon_social}`}
            acciones={
              <Button variante="secundario" tamano="sm" onClick={() => setPaso(1)}>
                Cambiar proveedor
              </Button>
            }
          >
            <CardBody className="grid gap-4 md:grid-cols-3">
              <Field
                htmlFor="documento-ingreso"
                etiqueta="Documento de referencia"
                ejemplo="F001-00123"
                error={
                  // La misma regla que aplica el backend (ver `AbastecimientoIn`).
                  documento.trim().length > (reglaDe('abastecimientos_documento', 'documento').max ?? 60)
                    ? 'El documento no puede pasar de 60 caracteres.'
                    : undefined
                }
              >
                <Input
                  id="documento-ingreso"
                  invalido={documento.trim().length > 60}
                  value={documento}
                  onChange={(evento) => setDocumento(evento.target.value)}
                />
              </Field>
              <Field htmlFor="fecha-ingreso" etiqueta="Fecha">
                <Input
                  id="fecha-ingreso"
                  type="date"
                  className="numero"
                  value={fecha}
                  onChange={(evento) => setFecha(evento.target.value)}
                />
              </Field>
              <Field
                htmlFor="observaciones-ingreso"
                etiqueta="Observaciones"
                ejemplo="Mercadería completa, sin roturas"
              >
                <Input
                  id="observaciones-ingreso"
                  value={observaciones}
                  onChange={(evento) => setObservaciones(evento.target.value)}
                />
              </Field>
            </CardBody>
          </Card>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
            <div className="flex flex-col gap-4">
              <Card
                titulo="Sus productos habituales"
                subtitulo="Productos que este proveedor suele suministrar"
              >
                {consultaProductosProveedor.isLoading ? (
                  <LoadingBlock etiqueta="Cargando productos del proveedor…" />
                ) : consultaProductosProveedor.isError ? (
                  <div className="p-4">
                    <Notice tono="error" titulo="No se pudieron cargar los productos habituales">
                      {mensajeDeError(consultaProductosProveedor.error)}
                    </Notice>
                  </div>
                ) : habituales.length === 0 ? (
                  <EmptyState
                    titulo="Este proveedor no tiene productos habituales"
                    descripcion="Busca un producto del catálogo para añadirlo al ingreso."
                  />
                ) : (
                  <div>
                    {habituales.map((item, indice) => {
                      const detalle = detalleHabituales[indice]?.data;
                      const presentaciones =
                        detalle?.presentaciones ??
                        (item.presentacion_id
                          ? [
                              {
                                id: item.presentacion_id,
                                nombre: item.presentacion_nombre ?? 'Presentación',
                                factor_base: item.factor_base ?? '1',
                                precio_venta: '0',
                                costo_referencia: item.ultimo_costo ?? '0',
                                es_compra: true,
                                es_venta: true,
                                permite_fraccion: false,
                                activo: true,
                              },
                            ]
                          : []);
                      return (
                        <FilaIngreso
                          key={item.producto_id}
                          productoId={item.producto_id}
                          codigo={item.codigo}
                          nombre={item.nombre}
                          unidadBase={item.unidad_base}
                          presentaciones={presentaciones}
                          presentacionHabitualId={item.presentacion_id}
                          ultimoCosto={item.ultimo_costo}
                          yaAgregado={lineas.some((linea) => linea.producto_id === item.producto_id)}
                          onAgregar={agregarLinea}
                        />
                      );
                    })}
                  </div>
                )}
              </Card>

              <Card titulo="Buscar otro producto del catálogo" subtitulo="Agrega productos que no son habituales del proveedor">
                <CardBody>
                  <Field
                    htmlFor="buscador-producto-ingreso"
                    etiqueta="Buscar producto del catálogo"
                    ejemplo="Nombre o código del producto…"
                    compacto
                  >
                    <Input
                      id="buscador-producto-ingreso"
                      value={busquedaProducto}
                      onChange={(evento) => setBusquedaProducto(evento.target.value)}
                      autoComplete="off"
                    />
                  </Field>

                  {consultaCatalogo.isLoading ? (
                    <div className="mt-3">
                      <LoadingBlock etiqueta="Buscando en el catálogo…" />
                    </div>
                  ) : consultaCatalogo.isError ? (
                    <div className="mt-3">
                      <Notice tono="error" titulo="No se pudo buscar en el catálogo">
                        {mensajeDeError(consultaCatalogo.error)}
                      </Notice>
                    </div>
                  ) : (consultaCatalogo.data?.items.length ?? 0) === 0 ? (
                    <p className="mt-3 text-sm text-muted">Sin resultados para esa búsqueda.</p>
                  ) : (
                    <ul className="mt-3 divide-y divide-linea border-t border-linea">
                      {consultaCatalogo.data?.items.map((producto) => (
                        <li key={producto.id} className="py-3">
                          <FilaIngreso
                            productoId={producto.id}
                            codigo={producto.codigo}
                            nombre={producto.nombre}
                            unidadBase={producto.unidad_base}
                            presentaciones={producto.presentaciones}
                            yaAgregado={lineas.some((linea) => linea.producto_id === producto.id)}
                            onAgregar={agregarLinea}
                          />
                        </li>
                      ))}
                    </ul>
                  )}
                </CardBody>
              </Card>
            </div>

            <Card titulo="Resumen del ingreso" subtitulo={`${lineas.length} línea(s)`}>
              {lineas.length === 0 ? (
                <EmptyState
                  titulo="Sin líneas todavía"
                  descripcion="Añade productos desde la lista habitual o desde el catálogo."
                />
              ) : (
                <ul className="divide-y divide-linea">
                  {lineas.map((linea, indice) => (
                    <li key={linea.id} className="px-4 py-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-ink">
                            {linea.producto_nombre}
                          </p>
                          <p className="text-xs text-muted">{linea.presentacion_nombre}</p>
                        </div>
                        <Button
                          variante="fantasma"
                          tamano="sm"
                          onClick={() => quitarLinea(indice)}
                          aria-label={`Quitar ${linea.producto_nombre}`}
                        >
                          Quitar
                        </Button>
                      </div>
                      <div className="mt-2 flex flex-wrap items-end gap-2">
                        <div className="w-[104px]">
                          <Field
                            htmlFor={`cantidad-linea-${indice}`}
                            etiqueta="Cantidad"
                            ejemplo="10"
                            compacto
                            error={erroresLinea[indice]}
                          >
                            <Input
                              id={`cantidad-linea-${indice}`}
                              className="numero"
                              inputMode="decimal"
                              invalido={Boolean(erroresLinea[indice])}
                              value={linea.cantidad}
                              onChange={(evento) =>
                                cambiarCampoLinea(indice, 'cantidad', evento.target.value)
                              }
                            />
                          </Field>
                        </div>
                        <div className="w-[124px]">
                          <Field
                            htmlFor={`costo-linea-${indice}`}
                            etiqueta="Costo unitario"
                            ejemplo="150.00"
                            compacto
                          >
                            <Input
                              id={`costo-linea-${indice}`}
                              className="numero"
                              inputMode="decimal"
                              prefijo="S/"
                              value={linea.costo_unitario}
                              onChange={(evento) =>
                                cambiarCampoLinea(indice, 'costo_unitario', evento.target.value)
                              }
                            />
                          </Field>
                        </div>
                        <span className="ml-auto pb-1 text-sm font-semibold numero text-ink">
                          {formatearMoneda(
                            Decimal.desde(parsearEntradaNumerica(linea.cantidad))
                              .multiplica(parsearEntradaNumerica(linea.costo_unitario))
                              .suma(parsearEntradaNumerica(linea.costo_transporte || '0') || '0'),
                          )}
                        </span>
                      </div>
                      <div className="mt-2 flex flex-wrap items-end gap-2">
                        <div className="w-[124px]">
                          <Field
                            htmlFor={`transporte-linea-${indice}`}
                            etiqueta="Transporte por saco"
                            ejemplo="5.00"
                            compacto
                          >
                            <Input
                              id={`transporte-linea-${indice}`}
                              className="numero"
                              inputMode="decimal"
                              prefijo="S/"
                              value={linea.costo_transporte}
                              onChange={(evento) =>
                                cambiarCampoLinea(indice, 'costo_transporte', evento.target.value)
                              }
                            />
                          </Field>
                        </div>
                        <div className="w-[124px]">
                          <Field
                            htmlFor={`precio-venta-linea-${indice}`}
                            etiqueta="Precio de venta del lote"
                            ejemplo="170.00"
                            compacto
                          >
                            <Input
                              id={`precio-venta-linea-${indice}`}
                              className="numero"
                              inputMode="decimal"
                              prefijo="S/"
                              value={linea.precio_venta}
                              onChange={(evento) =>
                                cambiarCampoLinea(indice, 'precio_venta', evento.target.value)
                              }
                            />
                          </Field>
                        </div>
                      </div>
                      <p className="mt-2 text-xs text-muted">
                        {formatearCantidad(linea.cantidad)}{' '}
                        {linea.presentacion_nombre} × (S/{' '}
                        {formatearMoneda(linea.costo_unitario)}
                        {parsearEntradaNumerica(linea.costo_transporte || '0') &&
                        Decimal.desde(linea.costo_transporte || '0').comparar(0) > 0
                          ? ` + S/ ${formatearMoneda(linea.costo_transporte)} de transporte`
                          : ''}
                        ) ={' '}
                        <span className="whitespace-nowrap font-semibold text-ink">
                          {formatearMoneda(desglose[indice]?.total.aTexto() ?? '0')}
                        </span>
                      </p>
                    </li>
                  ))}
                </ul>
              )}

              <div className="border-t border-linea px-4 py-3">
                <div className="flex items-center justify-between">
                  <span className="etiqueta">Costo total</span>
                  <span className="text-2xl font-bold numero text-ink">{formatearMoneda(total)}</span>
                </div>
                {lineas.length > 0 ? (
                  <p className="mt-1 text-xs text-muted">
                    Mercadería {formatearMoneda(totalMercaderia.aTexto())} · Transporte{' '}
                    {formatearMoneda(totalTransporte.aTexto())} · Total{' '}
                    {formatearMoneda(total.aTexto())}
                  </p>
                ) : null}
                <p className="mt-2 text-xs text-muted">
                  Impacto: {impacto.length > 0 ? impacto.map((item) => item.texto).join(' · ') : '—'}
                </p>
                <p className="mt-1 text-xs text-muted">
                  Cada línea de ingreso crea un lote con su propio precio y costo; los lotes
                  anteriores no cambian.
                </p>
                {productosRepetidos.length > 0 ? (
                  <Notice
                    tono="info"
                    titulo="Hay líneas repetidas del mismo producto"
                    className="mt-2"
                  >
                    {productosRepetidos
                      .map((item) => `${item.nombre} (${item.veces} líneas)`)
                      .join(', ')}{' '}
                    Cada una creará <strong>su propio lote</strong>. Si solo quiere corregir una
                    cantidad, edite el campo en la línea; si se equivocó al añadirla, pulse
                    «Quitar».
                  </Notice>
                ) : null}
                {lineasInvalidas > 0 ? (
                  <Notice
                    tono="error"
                    titulo={`Hay ${lineasInvalidas} línea(s) con datos que corregir`}
                  >
                    <ul className="list-disc pl-5">
                      {Object.entries(erroresLinea).map(([indice, mensaje]) => (
                        <li key={indice}>
                          {lineas[Number(indice)]?.producto_nombre}: {mensaje}
                        </li>
                      ))}
                    </ul>
                  </Notice>
                ) : null}
                <Button
                  variante="primario"
                  tamano="lg"
                  anchoCompleto
                  className="mt-3"
                  disabled={!puedeConfirmar}
                  onClick={() => setPaso(3)}
                >
                  Revisar y confirmar
                </Button>
              </div>
            </Card>
          </div>
        </div>
      ) : null}

      {/* --- Paso 3: revisar y confirmar --- */}
      {paso === 3 && proveedor ? (
        <Card titulo="Paso 3 · Revisar y confirmar" subtitulo="Comprueba los datos antes de registrar el ingreso">
          <CardBody className="flex flex-col gap-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <p className="etiqueta">Proveedor</p>
                <p className="text-sm font-semibold text-ink">{proveedor.razon_social}</p>
              </div>
              <div>
                <p className="etiqueta">Documento</p>
                <p className="text-sm text-ink">{documento || 'Sin documento'}</p>
              </div>
              <div>
                <p className="etiqueta">Fecha</p>
                <p className="text-sm numero text-ink">{formatearFecha(fecha)}</p>
              </div>
            </div>

            <Notice tono="info" titulo="Cada línea crea su propio lote">
              Cada línea de ingreso crea un lote con su propio precio y costo; los lotes anteriores
              no cambian.
            </Notice>

            <Table descripcion="Líneas del ingreso en revisión" minimoAncho={720}>
              <TableHead>
                <TableHeader>Producto</TableHeader>
                <TableHeader>Presentación</TableHeader>
                <TableHeader className="text-right">Cantidad</TableHeader>
                <TableHeader className="text-right">Costo unitario</TableHeader>
                <TableHeader className="text-right">Transporte/saco</TableHeader>
                <TableHeader className="text-right">Precio de venta</TableHeader>
                <TableHeader className="text-right">Subtotal</TableHeader>
              </TableHead>
              <TableBody>
                {lineas.map((linea, indice) => (
                  <TableRow key={linea.id}>
                    <TableCell>{linea.producto_nombre}</TableCell>
                    <TableCell>{linea.presentacion_nombre}</TableCell>
                    <TableCell numerica>
                      {formatearCantidad(linea.cantidad)}{' '}
                      <span className="text-xs text-muted">
                        = {formatearCantidad(
                          Decimal.desde(linea.cantidad).multiplica(linea.factor_base),
                        )}{' '}
                        {linea.unidad_base?.toLowerCase() ?? 'und'}
                      </span>
                    </TableCell>
                    <TableCell numerica>{formatearMoneda(linea.costo_unitario)}</TableCell>
                    <TableCell numerica>{formatearMoneda(linea.costo_transporte || '0')}</TableCell>
                    <TableCell numerica>{formatearMoneda(linea.precio_venta)}</TableCell>
                    <TableCell numerica>
                      {formatearMoneda(desglose[indice]?.total.aTexto() ?? '0')}
                      <span className="block text-2xs text-muted">
                        mercadería {formatearMoneda(
                          desglose[indice]?.mercaderia.aTexto() ?? '0',
                        )}{' '}
                        + transp. {formatearMoneda(desglose[indice]?.transporte.aTexto() ?? '0')}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-linea pt-4">
              <div>
                <p className="etiqueta">Costo total del ingreso</p>
                <p className="text-2xl font-bold numero text-ink">{formatearMoneda(total)}</p>
                <p className="mt-1 text-xs text-muted">
                  Mercadería {formatearMoneda(totalMercaderia.aTexto())} · Transporte{' '}
                  {formatearMoneda(totalTransporte.aTexto())}
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variante="secundario" onClick={() => setPaso(2)}>
                  Volver a productos
                </Button>
                <Button
                  variante="primario"
                  tamano="lg"
                  cargando={previsualizar.isPending}
                  textoCargando="Validando impacto…"
                  onClick={() => previsualizar.mutate()}
                >
                  Confirmar ingreso
                </Button>
              </div>
            </div>
          </CardBody>
        </Card>
      ) : null}

      {/* --- Modal de impacto previo --- */}
      <Modal
        abierto={modalImpacto}
        titulo="Impacto del ingreso"
        descripcion="Así quedará el stock después de registrar este abastecimiento."
        ancho="lg"
        onCerrar={() => {
          setModalImpacto(false);
          setPrevia(null);
        }}
        pie={
          <>
            <Button
              variante="secundario"
              onClick={() => {
                setModalImpacto(false);
                setPrevia(null);
              }}
            >
              Volver
            </Button>
            <Button
              variante="primario"
              cargando={confirmar.isPending}
              textoCargando="Registrando ingreso…"
              onClick={() => confirmar.mutate()}
            >
              Registrar ingreso
            </Button>
          </>
        }
      >
        {previa ? (
          <div className="flex flex-col gap-4">
            {previa.alertas_stock_minimo > 0 ? (
              <Notice tono="aviso" titulo="Algunos productos quedarán por debajo del mínimo">
                {previa.alertas_stock_minimo} producto(s) seguirán bajo el stock mínimo después de
                este ingreso.
              </Notice>
            ) : (
              <Notice tono="exito" titulo="Sin alertas de stock mínimo">
                Ningún producto quedará por debajo de su mínimo configurado.
              </Notice>
            )}

            <div>
              <p className="etiqueta">Costo total</p>
              <p className="text-2xl font-bold numero text-ink">{formatearMoneda(previa.total)}</p>
            </div>

            <Table descripcion="Impacto del ingreso sobre las existencias" minimoAncho={640}>
              <TableHead>
                <TableHeader>Producto</TableHeader>
                <TableHeader className="text-right">Stock actual</TableHeader>
                <TableHeader className="text-right">Stock resultante</TableHeader>
              </TableHead>
              <TableBody>
                {previa.lineas.map((linea, indice) => (
                  <TableRow key={`${linea.producto_id}-${linea.presentacion_id}-${indice}`}>
                    <TableCell>
                      <span className="font-semibold">{linea.producto_nombre}</span>
                      <span className="ml-2 text-xs text-muted">{linea.presentacion_nombre}</span>
                    </TableCell>
                    <TableCell numerica>
                      {formatearEnUnidadLegible(linea.stock_actual_base, linea.unidad_base)}
                    </TableCell>
                    <TableCell numerica>
                      <span className="font-semibold text-brand">
                        {formatearEnUnidadLegible(linea.stock_resultante_base, linea.unidad_base)}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
