"""Configuración del negocio y de la caja (tabla `configuracion`).

Guarda los datos que aparecen en el ticket (nombre comercial, RUC, dirección,
teléfono, mensaje final) y las reglas de la caja (límite de descuento,
formato del ticket).

El contenido se guarda como texto en la tabla `configuracion` (clave/valor),
de modo que el administrador pueda cambiarlo sin tocar la base a mano.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Configuracion
from app.domain.unidades import dec

# --- Claves y valores por defecto ------------------------------------------
CLAVES = {
    "negocio_nombre": "",
    "negocio_razon_social": "",
    "negocio_ruc": "",
    "negocio_direccion": "",
    "negocio_telefono": "",
    "ticket_pie": "¡Gracias por su compra!",
    "ticket_mostrar_precio_original": "si",
    "ticket_mostrar_qr": "si",
    "ticket_ancho": "80",
    # Cómo se ve el comprobante impreso.
    "ticket_titulo_documento": "TICKET INTERNO DE VENTA",
    "ticket_logo": "sello",
    "ticket_representacion_impresa": "no",
    "venta_descuento_maximo_porcentaje": "20",
    "venta_descuento_maximo_monto": "0",
    # Desglose del IGV en el ticket (el precio de venta ya lo incluye).
    "venta_incluye_igv": "no",
    "venta_igv_porcentaje": "18",
    # Especificaciones declaradas de la impresora. La impresora ESC/POS por red
    # no devuelve su modelo ni su resolución: se anotan aquí para tenerlas a la
    # vista sin tocar el equipo.
    "impresora_modelo": "",
    "impresora_ancho_mm": "80",
    "impresora_resolucion": "203",
}

# Los valores que solo pueden ser de una lista cerrada (si/no, 58/80) los
# valida el schema `ConfiguracionIn`, en `app/schemas/configuracion.py`.

DESCRIPCIONES = {
    "negocio_nombre": "Nombre comercial que aparece en el ticket",
    "negocio_razon_social": "Razón social que aparece en el ticket",
    "negocio_ruc": "RUC del negocio",
    "negocio_direccion": "Dirección del negocio",
    "negocio_telefono": "Teléfono de contacto",
    "ticket_pie": "Mensaje final del ticket",
    "ticket_mostrar_precio_original": "Mostrar el precio de lista cuando cambió (si/no)",
    "ticket_mostrar_qr": "Incluir código QR en el ticket (si/no)",
    "ticket_ancho": "Ancho del papel: 58 o 80 mm",
    "ticket_titulo_documento": "Título del comprobante impreso",
    "ticket_logo": "Logotipo del ticket: sello, horizontal o ninguno",
    "ticket_representacion_impresa": "Imprimir el bloque de representación (si/no)",
    "venta_descuento_maximo_porcentaje": "Descuento máximo que puede aplicar el vendedor (%)",
    "venta_descuento_maximo_monto": "Descuento máximo en soles (0 = sin tope)",
    "venta_incluye_igv": "Desglosar el IGV en el ticket (si/no)",
    "venta_igv_porcentaje": "Porcentaje del IGV: 18",
    "impresora_modelo": "Modelo de la impresora de tickets (la impresora no lo informa)",
    "impresora_ancho_mm": "Ancho del papel de la impresora: 58 o 80 mm",
    "impresora_resolucion": "Resolución de impresión en dpi: 180 o 203",
}


def obtener_todo(db: Session) -> dict[str, str]:
    """Devuelve la configuración completa con los valores por defecto."""
    valores = dict(CLAVES)
    for fila in db.execute(select(Configuracion)).scalars().all():
        if fila.clave in valores:
            valores[fila.clave] = fila.valor or ""
    if not valores["negocio_nombre"]:
        valores["negocio_nombre"] = settings.nombre_negocio
    return valores


def valor(db: Session, clave: str, defecto: str = "") -> str:
    fila = db.get(Configuracion, clave)
    if fila is None or fila.valor is None:
        return CLAVES.get(clave, defecto) or defecto
    return fila.valor


def boolean(db: Session, clave: str) -> bool:
    return valor(db, clave).strip().lower() in {"si", "sí", "true", "1", "x"}


def decimal(db: Session, clave: str, defecto: str = "0") -> Decimal:
    bruto = valor(db, clave) or defecto
    try:
        return dec(bruto)
    except Exception:
        return dec(defecto)


def guardar(db: Session, datos: dict[str, Any], usuario_id: int | None = None) -> dict[str, str]:
    """Guarda la configuración y deja constancia en la auditoría.

    Las reglas de cada clave las aplica el schema (`ConfiguracionIn`); aquí solo
    se ignoran las claves desconocidas y se registra lo que cambió.
    """
    from app.services import auditoria

    cambios: dict[str, str] = {}
    for clave, valor_nuevo in (datos or {}).items():
        if clave not in CLAVES:
            continue
        texto = str(valor_nuevo).strip() if valor_nuevo is not None else ""
        actual = db.get(Configuracion, clave)
        if actual is None:
            db.add(Configuracion(clave=clave, valor=texto))
        else:
            actual.valor = texto
        cambios[clave] = texto
    db.flush()

    if cambios:
        auditoria.registrar(
            db,
            accion="configuracion.actualizar",
            entidad="configuracion",
            entidad_id=None,
            actor_id=usuario_id,
            detalle={"claves": sorted(cambios.keys())},
        )
    return obtener_todo(db)


def descripciones() -> dict[str, str]:
    return dict(DESCRIPCIONES)


__all__ = [
    "CLAVES",
    "DESCRIPCIONES",
    "boolean",
    "decimal",
    "descripciones",
    "guardar",
    "obtener_todo",
    "valor",
]
