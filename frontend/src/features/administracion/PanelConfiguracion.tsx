/**
 * Configuración del negocio y de la caja.
 *
 * Datos que aparecen en el ticket (nombre, RUC, dirección, teléfono, mensaje
 * final) y reglas de la caja (límite de descuento, formato del ticket).
 */

import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Button,
  Card,
  CardBody,
  Field,
  Input,
  LoadingBlock,
  Notice,
  Select,
  useToast,
} from '@/design-system';
import { configuracionApi } from '@/shared/api/endpoints';
import { mensajeDeError } from '@/shared/hooks/errores';
import { registrarOperacion } from '@/shared/estado/operaciones';

/**
 * Nombre visible del dato y ejemplo de lo que se debe escribir en cada ajuste.
 * Las claves son las que usa el backend en `configuracion`.
 *
 * `ejemplo` es el placeholder del cuadro de texto; `pista` es el ejemplo que se
 * muestra en las listas desplegables (un `Select` no admite placeholder).
 */
const CAMPOS: Record<string, { etiqueta: string; ejemplo?: string; pista?: string }> = {
  negocio_nombre: { etiqueta: 'Nombre del negocio', ejemplo: 'Molinera Sequeiros' },
  negocio_razon_social: { etiqueta: 'Razón social', ejemplo: 'INV. HICAMIDS E.I.R.L.' },
  negocio_ruc: { etiqueta: 'RUC', ejemplo: '20601234567' },
  negocio_direccion: {
    etiqueta: 'Dirección',
    ejemplo: 'Jr. Ollanta 256, La Convención - Cusco',
  },
  negocio_telefono: { etiqueta: 'Teléfonos', ejemplo: '995 259 381 / 943 160 110' },
  ticket_pie: { etiqueta: 'Mensaje del pie', ejemplo: '¡Gracias por su compra!' },
  ticket_ancho: {
    etiqueta: 'Ancho del ticket',
    pista: 'Ejemplo: 80 mm para un ticket de 48 columnas.',
  },
  ticket_mostrar_precio_original: {
    etiqueta: 'Mostrar precio original',
    pista: 'Ejemplo: Sí, para tachar el precio original junto al precio final.',
  },
  ticket_mostrar_qr: {
    etiqueta: 'Mostrar QR',
    pista: 'Ejemplo: Sí, para imprimir el código QR de la venta.',
  },
  ticket_titulo_documento: {
    etiqueta: 'Título del comprobante',
    ejemplo: 'TICKET INTERNO DE VENTA',
    pista: 'Ejemplo: TICKET INTERNO DE VENTA. Es lo que sale en grande.',
  },
  ticket_logo: {
    etiqueta: 'Logotipo del ticket',
    pista: 'Ejemplo: sello (el circular).',
  },
  ticket_representacion_impresa: {
    etiqueta: 'Bloque de representación',
    pista:
      'Ejemplo: No. Solo si de verdad emiten comprobantes electrónicos: es una ' +
      'afirmación legal.',
  },
  venta_descuento_maximo_porcentaje: {
    etiqueta: 'Límite de descuento (%)',
    ejemplo: '20',
  },
  venta_descuento_maximo_monto: {
    etiqueta: 'Límite de descuento (S/)',
    ejemplo: '50',
  },
  venta_incluye_igv: {
    etiqueta: 'Desglosar el IGV',
    pista: 'Ejemplo: No. El precio de venta ya incluye el IGV.',
  },
  venta_igv_porcentaje: {
    etiqueta: 'Porcentaje del IGV',
    ejemplo: '18',
  },
  impresora_modelo: {
    etiqueta: 'Modelo de la impresora',
    ejemplo: 'CBX POS-89E',
    pista: 'Ejemplo: CBX POS-89E. La impresora no informa de su modelo: se anota aquí.',
  },
  impresora_ancho_mm: {
    etiqueta: 'Ancho del papel de la impresora',
    pista: 'Ejemplo: 80 mm para un ticket de 48 columnas.',
  },
  impresora_resolucion: {
    etiqueta: 'Resolución de la impresora',
    pista: 'Ejemplo: 203 dpi.',
  },
};

export function PanelConfiguracion() {
  const [valores, setValores] = useState<Record<string, string>>({});
  const cliente = useQueryClient();
  const { notificar } = useToast();

  const consulta = useQuery({
    queryKey: ['configuracion'],
    queryFn: () => configuracionApi.leer(),
  });

  useEffect(() => {
    if (consulta.data) setValores(consulta.data.valores);
  }, [consulta.data]);

  const guardar = useMutation({
    mutationFn: (cambios: Record<string, string>) =>
      configuracionApi.guardar(cambios),
    onSuccess: (respuesta) => {
      setValores(respuesta.valores);
      notificar('Configuración guardada.', 'exito');
      registrarOperacion('Configuración del negocio');
      cliente.invalidateQueries({ queryKey: ['configuracion'] });
    },
    onError: (error) => notificar(mensajeDeError(error), 'error'),
  });

  if (consulta.isLoading) {
    return <LoadingBlock etiqueta="Cargando configuración…" />;
  }

  if (consulta.isError) {
    return (
      <div className="p-4">
        <Notice tono="error" titulo="No se pudo cargar la configuración">
          {mensajeDeError(consulta.error)}
        </Notice>
      </div>
    );
  }

  const descripciones = consulta.data?.descripciones ?? {};

  function campo(clave: string) {
    const definicion = CAMPOS[clave] ?? { etiqueta: clave.replace(/_/g, ' ') };
    const id = `config-${clave}`;
    // La descripción del backend y la pista de ejemplo se muestran juntas.
    const ayuda = [descripciones[clave], definicion.pista].filter(Boolean).join(' ');

    // Cada control va dentro de su propio `Field` para que el ejemplo se
    // aplique como placeholder del cuadro de texto.
    if (
      clave === 'ticket_mostrar_precio_original' ||
      clave === 'ticket_mostrar_qr' ||
      clave === 'ticket_representacion_impresa' ||
      clave === 'venta_incluye_igv'
    ) {
      return (
        <Field key={clave} htmlFor={id} etiqueta={definicion.etiqueta} ayuda={ayuda}>
          <Select
            id={id}
            value={valores[clave] ?? 'no'}
            onChange={(evento) =>
              setValores((actuales) => ({ ...actuales, [clave]: evento.target.value }))
            }
          >
            <option value="si">Sí</option>
            <option value="no">No</option>
          </Select>
        </Field>
      );
    }

    if (clave === 'ticket_logo') {
      return (
        <Field key={clave} htmlFor={id} etiqueta={definicion.etiqueta} ayuda={ayuda}>
          <Select
            id={id}
            value={valores[clave] ?? 'sello'}
            onChange={(evento) =>
              setValores((actuales) => ({ ...actuales, [clave]: evento.target.value }))
            }
          >
            <option value="sello">Sello circular</option>
            <option value="horizontal">Horizontal</option>
            <option value="ninguno">Sin logotipo</option>
          </Select>
        </Field>
      );
    }

    if (clave === 'ticket_ancho' || clave === 'impresora_ancho_mm') {
      return (
        <Field key={clave} htmlFor={id} etiqueta={definicion.etiqueta} ayuda={ayuda}>
          <Select
            id={id}
            value={valores[clave] ?? '80'}
            onChange={(evento) =>
              setValores((actuales) => ({ ...actuales, [clave]: evento.target.value }))
            }
          >
            <option value="80">80 mm (48 columnas)</option>
            <option value="58">58 mm (32 columnas)</option>
          </Select>
        </Field>
      );
    }

    if (clave === 'impresora_resolucion') {
      return (
        <Field key={clave} htmlFor={id} etiqueta={definicion.etiqueta} ayuda={ayuda}>
          <Select
            id={id}
            value={valores[clave] ?? '203'}
            onChange={(evento) =>
              setValores((actuales) => ({ ...actuales, [clave]: evento.target.value }))
            }
          >
            <option value="203">203 dpi</option>
            <option value="180">180 dpi</option>
          </Select>
        </Field>
      );
    }

    return (
      <Field
        key={clave}
        htmlFor={id}
        etiqueta={definicion.etiqueta}
        ejemplo={definicion.ejemplo}
        ayuda={ayuda}
      >
        <Input
          id={id}
          value={valores[clave] ?? ''}
          onChange={(evento) =>
            setValores((actuales) => ({ ...actuales, [clave]: evento.target.value }))
          }
        />
      </Field>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Card titulo="Datos del negocio" subtitulo="Aparecen en el encabezado del ticket">
        <CardBody className="grid gap-3 md:grid-cols-2">
          {campo('negocio_nombre')}
          {campo('negocio_razon_social')}
          {campo('negocio_ruc')}
          {campo('negocio_direccion')}
          {campo('negocio_telefono')}
          {campo('ticket_pie')}
        </CardBody>
      </Card>

      <Card titulo="Formato del ticket">
        <CardBody className="grid gap-3 md:grid-cols-3">
          {campo('ticket_ancho')}
          {campo('ticket_logo')}
          {campo('ticket_titulo_documento')}
          {campo('ticket_mostrar_precio_original')}
          {campo('ticket_mostrar_qr')}
          {campo('ticket_representacion_impresa')}
          {campo('venta_incluye_igv')}
          {campo('venta_igv_porcentaje')}
        </CardBody>
      </Card>

      <Card
        titulo="Reglas de la caja"
        subtitulo="Controlan hasta dónde puede llegar el descuento del vendedor"
      >
        <CardBody className="grid gap-3 md:grid-cols-2">
          {campo('venta_descuento_maximo_porcentaje')}
          {campo('venta_descuento_maximo_monto')}
        </CardBody>
      </Card>

      <Card
        titulo="Impresora de tickets"
        subtitulo="Especificaciones declaradas: el equipo no informa de su modelo por la red"
      >
        <CardBody className="grid gap-3 md:grid-cols-3">
          {campo('impresora_modelo')}
          {campo('impresora_ancho_mm')}
          {campo('impresora_resolucion')}
        </CardBody>
      </Card>

      <div className="flex justify-end">
        <Button
          variante="primario"
          cargando={guardar.isPending}
          textoCargando="Guardando…"
          onClick={() => guardar.mutate(valores)}
        >
          Guardar configuración
        </Button>
      </div>
    </div>
  );
}
