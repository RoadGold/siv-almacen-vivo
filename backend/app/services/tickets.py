"""Armado del ticket de venta (texto listo para la impresora ESC/POS).

El ticket es **interno**: sirve para el control del día y para el cliente, pero
no sustituye a los comprobantes tributarios exigibles.

La plantilla sigue la de una boleta comercial: logotipo, datos del negocio,
identificación del comprobante, tabla de items, totales, importe en letras,
forma de pago y código QR.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select

from app.db.models import Dimension
from app.domain.importe_letras import importe_en_letras
from app.domain.pagos import ETIQUETAS_FORMA_PAGO
from app.domain.unidades import dec, q2
from app.services import configuracion
from app.services.impresora import (
    PUNTOS_POR_CARACTER,
    ConstructorTicket,
    bytes_logo,
    comando_imagen,
    enviar,
)

#: Logotipos disponibles para el ticket (mapas de bits de 1 bit por punto).
LOGOS = {"sello", "horizontal"}


def _dinero(valor: Decimal | str | None) -> str:
    if valor is None:
        return ""
    return f"S/ {q2(dec(valor)):,.2f}".replace(",", " ").replace(".", ",")


def _numero(valor: Decimal | str | None, decimales: int = 2) -> str:
    """Número sin el símbolo de la moneda: 115.00."""
    if valor is None:
        return ""
    return f"{q2(dec(valor)):,.{decimales}f}".replace(",", " ").replace(".", ",")


def _cantidad(valor: Decimal | str | None) -> str:
    """Cantidad sin ceros sobrantes: 4.0000 -> 4 · 0.7500 -> 0.75."""
    if valor is None:
        return ""
    texto = f"{dec(valor):f}"
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto or "0"


def _linea_en_legible(
    detalle: Any, cantidad_presentacion: str
) -> tuple[str, str, str]:
    """Expresa una línea en la unidad que entiende el cliente.

    Los balanceados se venden por kilo, no por saco: es más claro «15 kg x
    S/ 2,86» que «0.375 x S/ 114,40». Cuando el producto no es a granel por
    peso, se muestra la cantidad de la presentación como siempre.

    Devuelve la cantidad, el precio y la unidad que se imprimen.
    """
    producto = getattr(detalle, "producto", None)
    unidad = getattr(producto, "unidad_base", None) if producto else None
    codigo_unidad = getattr(unidad, "codigo", "") or ""
    if unidad is None or getattr(unidad, "dimension", None) != Dimension.PESO:
        return cantidad_presentacion, _numero(detalle.precio_unitario), codigo_unidad

    # Se pasa a kilos cuando la cantidad alcanza un kilo.
    cantidad_base = dec(detalle.cantidad_base)
    if cantidad_base < 1000:
        return cantidad_presentacion, _numero(detalle.precio_unitario), codigo_unidad

    kilos = (cantidad_base / 1000).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    precio_por_kilo = (
        (dec(detalle.subtotal) / kilos).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if kilos > 0
        else Decimal("0")
    )
    return f"{_cantidad(kilos)} kg", _numero(precio_por_kilo), "KG"


def _truncar(texto: str, largo: int) -> str:
    if len(texto) <= largo:
        return texto
    return texto[: max(1, largo - 1)] + "…"


def _fecha_hora(fecha: Any) -> str:
    if isinstance(fecha, datetime):
        return fecha.strftime("%d/%m/%Y %H:%M")
    if hasattr(fecha, "strftime"):
        return fecha.strftime("%d/%m/%Y")
    return str(fecha)


def _fecha(fecha: Any) -> str:
    if isinstance(fecha, (date, datetime)):
        return fecha.strftime("%d/%m/%Y")
    return str(fecha)


def _hora(momento: Any) -> str:
    if isinstance(momento, datetime):
        return momento.strftime("%H:%M:%S")
    return ""


# --- La tabla de items --------------------------------------------------------
def _anchos_columnas(total: int) -> dict[str, int]:
    """Los anchos de las columnas de la tabla, según el ancho del papel.

    Con 48 columnas (papel de 80 mm) queda: 7 + 3 + 18 + 8 + 8 y cuatro
    espacios de separación = 48. La columna de cantidad es ancha porque
    ahí cabe «15 kg».
    """
    if total >= 48:
        base = {"cant": 7, "und": 3, "desc": 18, "precio": 8}
    elif total >= 40:
        base = {"cant": 6, "und": 3, "desc": 12, "precio": 8}
    else:
        base = {"cant": 5, "und": 2, "desc": 8, "precio": 6}
    base["total"] = max(6, total - sum(base.values()) - 4)
    return base


def _columna(texto: str, ancho: int, *, derecha: bool = False) -> str:
    """Ajusta un texto a una columna de ancho fijo."""
    if len(texto) > ancho:
        texto = texto[: max(1, ancho - 1)] + "…"
    return texto.rjust(ancho) if derecha else texto.ljust(ancho)


def _envolver(texto: str, ancho: int) -> list[str]:
    """Parte un texto en líneas que no pasan del ancho."""
    palabras = texto.split()
    lineas: list[str] = []
    actual = ""
    for palabra in palabras:
        if not actual:
            actual = palabra
        elif len(actual) + 1 + len(palabra) <= ancho:
            actual = f"{actual} {palabra}"
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas or [""]


def _fila_item(
    cantidad: str,
    unidad: str,
    descripcion: str,
    precio: str,
    total: str,
    anchos: dict[str, int],
) -> str:
    """Una fila de la tabla de items, con las columnas alineadas."""
    return (
        _columna(cantidad, anchos["cant"], derecha=True)
        + " "
        + _columna(unidad, anchos["und"])
        + " "
        + _columna(descripcion, anchos["desc"])
        + " "
        + _columna(precio, anchos["precio"], derecha=True)
        + " "
        + _columna(total, anchos["total"], derecha=True)
    )


def _encabezado_items(anchos: dict[str, int]) -> str:
    """El rótulo de las columnas de la tabla de items."""
    return (
        _columna("CANT", anchos["cant"])
        + " "
        + _columna("UND", anchos["und"])
        + " "
        + _columna("DESCRIPCIÓN", anchos["desc"])
        + " "
        + _columna("P.UNIT", anchos["precio"], derecha=True)
        + " "
        + _columna("TOTAL", anchos["total"], derecha=True)
    )


def _pares_texto(izquierda: str, derecha: str, ancho: int) -> str:
    """«izquierda ......... derecha» con la derecha al borde del papel."""
    espacio = ancho - len(izquierda) - len(derecha)
    if espacio < 1:
        return f"{izquierda} {derecha}"
    return f"{izquierda}{' ' * espacio}{derecha}"


def _desglose_igv(total: Decimal, porcentaje: Decimal) -> tuple[Decimal, Decimal]:
    """Separa el total en base gravada e IGV (el precio de venta ya lo incluye)."""
    factor = Decimal("1") + (porcentaje / Decimal("100"))
    if factor <= 0:
        return total, Decimal("0")
    base = (total / factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return base, total - base


def construir_ticket(
    db,
    venta: Any,
    *,
    configuracion_impresora=None,
    base_url: str = "",
) -> bytes:
    """Construye los bytes ESC/POS del ticket de una venta."""
    from app.services.impresora import ConfigImpresora

    config = configuracion_impresora or ConfigImpresora.desde_configuracion()
    datos = configuracion.obtener_todo(db)
    mostrar_original = configuracion.boolean(db, "ticket_mostrar_precio_original")
    mostrar_qr = configuracion.boolean(db, "ticket_mostrar_qr")
    con_igv = configuracion.boolean(db, "venta_incluye_igv")
    porcentaje_igv = configuracion.decimal(db, "venta_igv_porcentaje", "18")
    titulo = datos.get("ticket_titulo_documento") or "TICKET INTERNO DE VENTA"
    logo = datos.get("ticket_logo") or "sello"
    if logo not in LOGOS:
        logo = ""

    t = ConstructorTicket(config).reiniciar().tabla_caracteres()

    # --- Logotipo -----------------------------------------------------------
    if logo:
        mapa = bytes_logo(logo)
        if mapa:
            ancho_puntos = config.columnas * PUNTOS_POR_CARACTER
            t.imagen(comando_imagen(mapa, ancho_puntos))

    # --- Encabezado del negocio ---------------------------------------------
    nombre = datos.get("negocio_nombre") or "Molinera Sequeiros"
    t.doble_linea(nombre.upper())
    if datos.get("negocio_razon_social"):
        t.centro(datos["negocio_razon_social"].upper())
    if datos.get("negocio_ruc"):
        t.centro(f"RUC: {datos['negocio_ruc']}")
    if datos.get("negocio_direccion"):
        t.centro(datos["negocio_direccion"])
    if datos.get("negocio_telefono"):
        t.centro(f"Cel: {datos['negocio_telefono']}")
    t.separador()

    # --- Identificación del comprobante --------------------------------------
    t.doble_linea(titulo)
    t.centro(venta.numero)
    t.separador()

    t.pares(f"Fecha: {_fecha(venta.fecha)}", f"Hora: {_hora(getattr(venta, 'created_at', None))}")
    t.pares("Moneda:", "SOLES (S/)")
    t.pares("Cliente:", (venta.cliente or "CLIENTES VARIOS").upper())
    if venta.usuario:
        t.pares("Cajero:", venta.usuario.nombre)
    t.separador()

    # --- Detalle (tabla de items) --------------------------------------------
    anchos = _anchos_columnas(config.columnas)
    t.linea(_encabezado_items(anchos))
    t.separador()

    for detalle in venta.detalles:
        producto = detalle.producto
        presentacion = detalle.presentacion
        nombre_producto = producto.nombre if producto else "Producto"
        nombre_presentacion = presentacion.nombre if presentacion else ""
        descripcion = (
            f"{nombre_producto} ({nombre_presentacion})" if nombre_presentacion else nombre_producto
        )

        unidad = ""
        if producto is not None and producto.unidad_base is not None:
            unidad = producto.unidad_base.codigo

        precio = dec(detalle.precio_unitario)
        subtotal = dec(detalle.subtotal)

        cantidad_legible, precio_legible, unidad_legible = _linea_en_legible(
            detalle, _cantidad(detalle.cantidad)
        )

        lineas_descripcion = _envolver(descripcion, anchos["desc"])
        t.linea(
            _fila_item(
                cantidad_legible,
                unidad_legible or unidad,
                lineas_descripcion[0],
                precio_legible,
                _numero(subtotal),
                anchos,
            )
        )
        # El resto de la descripción sigue debajo, alineada con la columna.
        sangria = " " * (anchos["cant"] + 1 + anchos["und"] + 1)
        for extra in lineas_descripcion[1:]:
            t.linea(f"{sangria}{extra}")

        original = (
            dec(detalle.precio_original) if detalle.precio_original is not None else None
        )
        if mostrar_original and original is not None and original != precio:
            t.derecha(f"(precio de lista {_dinero(original)})")
            if detalle.motivo_precio:
                t.derecha(f"motivo: {detalle.motivo_precio}")

    t.separador()

    # --- Totales --------------------------------------------------------------
    if con_igv:
        base, igv = _desglose_igv(dec(venta.total), porcentaje_igv)
        t.pares("OP. GRAVADA:", _dinero(base))
        t.pares(f"IGV ({porcentaje_igv:g}%):", _dinero(igv))
    t.pares("IMPORTE TOTAL:", _dinero(venta.total))
    t.separador()

    # --- Importe en letras -----------------------------------------------------
    t.linea(f"SON: {importe_en_letras(venta.total)}")
    t.separador()

    # --- Forma de pago ----------------------------------------------------------
    if venta.forma_pago:
        t.pares(
            "Forma de Pago:",
            ETIQUETAS_FORMA_PAGO.get(str(venta.forma_pago), str(venta.forma_pago).capitalize()),
        )
    if venta.monto_recibido is not None:
        t.pares("Recibido:", _dinero(venta.monto_recibido))
    if venta.vuelto is not None:
        t.pares("Vuelto:", _dinero(venta.vuelto))
    if venta.deuda is not None:
        t.pares("DEUDA:", _dinero(venta.deuda))
    t.separador()

    # --- Código QR, representación y pie -----------------------------------------
    if mostrar_qr:
        contenido = venta.numero
        if base_url:
            contenido = f"{base_url}/ventas/{venta.id}"
        t.centro("[ QR ]")
        t.codigo_qr(contenido)
        t.separador()

    if configuracion.boolean(db, "ticket_representacion_impresa"):
        t.centro("Representación impresa de la Boleta")
        t.centro("de Venta Electrónica. Consulte en:")
        t.centro("www.sunat.gob.pe")
        t.separador()

    pie = datos.get("ticket_pie") or "¡Gracias por su compra!"
    for linea in pie.splitlines() or [pie]:
        t.centro(linea.strip())
    t.avanzar(2).cortar()

    return t.bytes()


def contenido_texto_ticket(db, venta: Any) -> str:
    """Versión en texto del ticket (para pruebas y para ver el resultado sin imprimir)."""
    from app.services.impresora import ConfigImpresora

    config = ConfigImpresora.desde_configuracion()
    datos = configuracion.obtener_todo(db)
    mostrar_original = configuracion.boolean(db, "ticket_mostrar_precio_original")
    mostrar_qr = configuracion.boolean(db, "ticket_mostrar_qr")
    con_igv = configuracion.boolean(db, "venta_incluye_igv")
    porcentaje_igv = configuracion.decimal(db, "venta_igv_porcentaje", "18")
    titulo = datos.get("ticket_titulo_documento") or "TICKET INTERNO DE VENTA"

    ancho = config.columnas
    anchos = _anchos_columnas(ancho)
    lineas: list[str] = []

    logo = datos.get("ticket_logo") or "sello"
    if logo in LOGOS and bytes_logo(logo):
        lineas.append("[ LOGOTIPO ]")

    lineas.append(datos.get("negocio_nombre", "").upper())
    if datos.get("negocio_razon_social"):
        lineas.append(datos["negocio_razon_social"].upper())
    if datos.get("negocio_ruc"):
        lineas.append(f"RUC: {datos['negocio_ruc']}")
    if datos.get("negocio_direccion"):
        lineas.append(datos["negocio_direccion"])
    if datos.get("negocio_telefono"):
        lineas.append(f"Cel: {datos['negocio_telefono']}")
    lineas.append("-" * ancho)

    lineas.append(titulo)
    lineas.append(venta.numero)
    lineas.append("-" * ancho)
    lineas.append(
        f"Fecha: {_fecha(venta.fecha)}          Hora: {_hora(getattr(venta, 'created_at', None))}"
    )
    lineas.append("Moneda: SOLES (S/)")
    lineas.append(f"Cliente: {(venta.cliente or 'CLIENTES VARIOS').upper()}")
    if venta.usuario:
        lineas.append(f"Cajero: {venta.usuario.nombre}")
    lineas.append("-" * ancho)

    lineas.append(_encabezado_items(anchos))
    lineas.append("-" * ancho)
    for detalle in venta.detalles:
        producto = detalle.producto
        presentacion = detalle.presentacion
        nombre = producto.nombre if producto else "Producto"
        nombre_p = presentacion.nombre if presentacion else ""
        descripcion = f"{nombre} ({nombre_p})" if nombre_p else nombre
        unidad = ""
        if producto is not None and producto.unidad_base is not None:
            unidad = producto.unidad_base.codigo
        partes = _envolver(descripcion, anchos["desc"])
        cantidad_legible, precio_legible, unidad_legible = _linea_en_legible(
            detalle, _cantidad(detalle.cantidad)
        )
        lineas.append(
            _fila_item(
                cantidad_legible,
                unidad_legible or unidad,
                partes[0],
                precio_legible,
                _numero(detalle.subtotal),
                anchos,
            )
        )
        sangria = " " * (anchos["cant"] + 1 + anchos["und"] + 1)
        for extra in partes[1:]:
            lineas.append(f"{sangria}{extra}")
        original = (
            dec(detalle.precio_original) if detalle.precio_original is not None else None
        )
        if mostrar_original and original is not None and original != dec(detalle.precio_unitario):
            lineas.append(f"{sangria}(precio de lista {_dinero(original)})")
            if detalle.motivo_precio:
                lineas.append(f"{sangria}motivo: {detalle.motivo_precio}")
    lineas.append("-" * ancho)

    if con_igv:
        base, igv = _desglose_igv(dec(venta.total), porcentaje_igv)
        lineas.append(_pares_texto("OP. GRAVADA:", _dinero(base), ancho))
        lineas.append(_pares_texto(f"IGV ({porcentaje_igv:g}%):", _dinero(igv), ancho))
    lineas.append(_pares_texto("IMPORTE TOTAL:", _dinero(venta.total), ancho))
    lineas.append("-" * ancho)
    lineas.append(f"SON: {importe_en_letras(venta.total)}")
    lineas.append("-" * ancho)

    if venta.forma_pago:
        lineas.append(
            "Forma de Pago: "
            + ETIQUETAS_FORMA_PAGO.get(str(venta.forma_pago), str(venta.forma_pago).capitalize())
        )
    if venta.monto_recibido is not None:
        lineas.append(f"Recibido: {_dinero(venta.monto_recibido)}")
    if venta.vuelto is not None:
        lineas.append(f"Vuelto: {_dinero(venta.vuelto)}")
    if venta.deuda is not None:
        lineas.append(f"DEUDA: {_dinero(venta.deuda)}")
    lineas.append("-" * ancho)

    if mostrar_qr:
        lineas.append("[ QR ]")
        lineas.append("-" * ancho)
    if configuracion.boolean(db, "ticket_representacion_impresa"):
        lineas.append("Representación impresa de la Boleta")
        lineas.append("de Venta Electrónica. Consulte en:")
        lineas.append("www.sunat.gob.pe")
        lineas.append("-" * ancho)
    lineas.append(datos.get("ticket_pie", "¡Gracias por su compra!"))
    return "\n".join(lineas)


def imprimir_venta(
    db,
    venta_id: int,
    usuario_id: int | None = None,
    *,
    reimpresion: bool = False,
) -> dict:
    """Imprime (o reimprime) el ticket de una venta y deja constancia del intento.

    La venta nunca se pierde si la impresión falla: queda registrada con el
    error para poder reintentarla desde el historial de ventas.
    """
    import time

    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.db.models import DetalleVenta, ImpresionVenta, Venta
    from app.domain.unidades import ErrorNegocio
    from app.services import auditoria
    from app.services.impresora import ConfigImpresora, ErrorImpresora

    venta = db.execute(
        select(Venta)
        .options(
            selectinload(Venta.detalles).selectinload(DetalleVenta.producto),
            selectinload(Venta.detalles).selectinload(DetalleVenta.presentacion),
            selectinload(Venta.usuario),
        )
        .where(Venta.id == venta_id)
    ).scalar_one_or_none()
    if venta is None:
        raise ErrorNegocio("La venta no existe.", detalle={"venta_id": venta_id})
    if venta.estado != "CONFIRMADO":
        raise ErrorNegocio(
            "Solo se puede imprimir el ticket de una venta confirmada.",
            detalle={"estado": venta.estado.value},
        )

    config = ConfigImpresora.desde_configuracion()
    inicio = time.perf_counter()
    try:
        datos = construir_ticket(db, venta, configuracion_impresora=config)
        enviar(datos, config)
    except ErrorImpresora as error:
        duracion = int((time.perf_counter() - inicio) * 1000)
        venta.ticket_impreso = False
        venta.impresion_error = error.mensaje
        db.add(
            ImpresionVenta(
                venta_id=venta.id,
                resultado="ERROR",
                mensaje=error.mensaje,
                reimpresion=reimpresion,
                usuario_id=usuario_id,
                duracion_ms=duracion,
            )
        )
        db.flush()
        raise

    duracion = int((time.perf_counter() - inicio) * 1000)
    venta.ticket_impreso = True
    venta.impreso_at = datetime.now().astimezone()
    venta.impresion_error = None
    db.add(
        ImpresionVenta(
            venta_id=venta.id,
            resultado="OK",
            mensaje="Ticket impreso.",
            reimpresion=reimpresion,
            usuario_id=usuario_id,
            duracion_ms=duracion,
        )
    )
    auditoria.registrar(
        db,
        accion="venta.ticket_imprimir",
        entidad="venta",
        entidad_id=venta.id,
        actor_id=usuario_id,
        detalle={"numero": venta.numero, "reimpresion": reimpresion},
    )
    db.flush()
    return {
        "ok": True,
        "mensaje": "Ticket impreso.",
        "numero": venta.numero,
        "duracion_ms": duracion,
        "reimpresion": reimpresion,
    }


__all__ = ["construir_ticket", "contenido_texto_ticket", "imprimir_venta"]
