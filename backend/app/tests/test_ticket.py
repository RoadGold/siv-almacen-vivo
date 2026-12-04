"""Pruebas del ticket impreso: la plantilla, el logotipo y el importe en letras.

El ticket se revisa por su versión en texto (`contenido_texto_ticket`), que es
la misma maquetación que sale por la impresora.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.domain.importe_letras import entero_en_letras, importe_en_letras
from app.services.impresora import PUNTOS_POR_CARACTER, bytes_logo, comando_imagen


def _producto(cliente: TestClient, cabeceras: dict, unidades: dict) -> dict:
    respuesta = cliente.post(
        "/api/v1/catalogo/productos",
        json={
            "codigo": "TKT-001",
            "nombre": "Alimento pollo",
            "unidad_base_id": unidades["UND"].id,
            "presentaciones": [
                {"nombre": "saco 40 kg", "factor_base": "1", "precio_venta": "115.00"}
            ],
        },
        headers=cabeceras,
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def _ingresar(
    cliente: TestClient, cabeceras: dict, producto: dict, almacen_id: int, cantidad: str = "10"
) -> None:
    """Entra mercadería para que el producto tenga con qué vender."""
    proveedor = cliente.post(
        "/api/v1/proveedores",
        json={"codigo": "PRV-TKT", "razon_social": "Mayorista Central SAC"},
        headers=cabeceras,
    ).json()
    respuesta = cliente.post(
        "/api/v1/abastecimientos",
        json={
            "proveedor_id": proveedor["id"],
            "almacen_id": almacen_id,
            "documento": "F001-TKT",
            "lineas": [
                {
                    "producto_id": producto["id"],
                    "presentacion_id": producto["presentaciones"][0]["id"],
                    "cantidad": cantidad,
                    "costo_unitario": "80.00",
                }
            ],
        },
        headers=cabeceras,
    )
    assert respuesta.status_code == 201, respuesta.text


def _vender(
    cliente: TestClient,
    cabeceras: dict,
    producto: dict,
    almacen_id: int,
    *,
    cantidad: str = "1",
    precio: str = "115.00",
    recibido: str = "310.00",
) -> dict:
    respuesta = cliente.post(
        "/api/v1/ventas",
        json={
            "almacen_id": almacen_id,
            "lineas": [
                {
                    "producto_id": producto["id"],
                    "presentacion_id": producto["presentaciones"][0]["id"],
                    "cantidad": cantidad,
                    "precio_total": precio,
                }
            ],
            "forma_pago": "efectivo",
            "monto_recibido": recibido,
            "cliente": "CLIENTES VARIOS",
        },
        headers=cabeceras,
    )
    assert respuesta.status_code == 201, respuesta.text
    return respuesta.json()


def _configurar(cliente: TestClient, cabeceras: dict, **valores) -> None:
    respuesta = cliente.put("/api/v1/configuracion", json=valores, headers=cabeceras)
    assert respuesta.status_code == 200, respuesta.text


# --- La plantilla --------------------------------------------------------------
def test_el_ticket_sale_con_los_datos_del_negocio(cliente, cabeceras_admin, unidades, almacen):
    _configurar(
        cliente,
        cabeceras_admin,
        negocio_nombre="Molinera Sequeiros",
        negocio_razon_social="INV. HICAMIDS E.I.R.L.",
        negocio_ruc="20601234567",
        negocio_direccion="Jr. Ollanta 256, La Convencion - Cusco",
        negocio_telefono="995 259 381 / 943 160 110",
    )
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)

    texto = cliente.get(
        f"/api/v1/impresora/ticket/{venta['id']}", headers=cabeceras_admin
    ).json()["texto"]

    assert "MOLINERA SEQUEIROS" in texto
    assert "INV. HICAMIDS E.I.R.L." in texto
    assert "RUC: 20601234567" in texto
    assert "Jr. Ollanta 256, La Convencion - Cusco" in texto
    assert "Cel: 995 259 381 / 943 160 110" in texto


def test_el_ticket_tiene_la_tabla_de_items(cliente, cabeceras_admin, unidades, almacen):
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)

    texto = cliente.get(
        f"/api/v1/impresora/ticket/{venta['id']}", headers=cabeceras_admin
    ).json()["texto"]

    assert "CANT" in texto and "UND" in texto
    assert "DESCRIPCIÓN" in texto
    assert "P.UNIT" in texto
    assert "TOTAL" in texto
    # El nombre es largo: se parte en dos líneas, no se corta.
    assert "Alimento pollo" in texto
    assert "saco 40 kg" in texto
    assert "115,00" in texto


def test_el_ticket_muestra_el_total_el_pago_y_las_letras(cliente, cabeceras_admin, unidades, almacen):
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)

    texto = cliente.get(
        f"/api/v1/impresora/ticket/{venta['id']}", headers=cabeceras_admin
    ).json()["texto"]

    assert "IMPORTE TOTAL:" in texto
    assert "S/ 115,00" in texto
    assert "SON: CIENTO QUINCE CON 00/100 SOLES" in texto
    assert "Forma de Pago: Efectivo" in texto
    assert "Recibido: S/ 310,00" in texto
    assert "Vuelto: S/ 195,00" in texto


def test_las_lineas_del_ticket_caben_en_el_papel(cliente, cabeceras_admin, unidades, almacen):
    """Con 48 columnas ninguna línea puede pasar del ancho."""
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)

    texto = cliente.get(
        f"/api/v1/impresora/ticket/{venta['id']}", headers=cabeceras_admin
    ).json()["texto"]

    for linea in texto.splitlines():
        assert len(linea) <= 48, linea


def test_el_igv_no_sale_hasta_que_se_pida(cliente, cabeceras_admin, unidades, almacen):
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)
    url = f"/api/v1/impresora/ticket/{venta['id']}"

    texto = cliente.get(url, headers=cabeceras_admin).json()["texto"]
    assert "OP. GRAVADA" not in texto
    assert "IGV" not in texto

    _configurar(cliente, cabeceras_admin, venta_incluye_igv="si", venta_igv_porcentaje="18")
    texto = cliente.get(url, headers=cabeceras_admin).json()["texto"]
    assert "OP. GRAVADA:" in texto
    assert "IGV (18%):" in texto
    # 115.00 con IGV: 97.46 de base y 17.54 de IGV.
    assert "97,46" in texto
    assert "17,54" in texto


def test_el_bloque_de_representacion_es_opcional(cliente, cabeceras_admin, unidades, almacen):
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)
    url = f"/api/v1/impresora/ticket/{venta['id']}"

    texto = cliente.get(url, headers=cabeceras_admin).json()["texto"]
    assert "sunat.gob.pe" not in texto

    _configurar(cliente, cabeceras_admin, ticket_representacion_impresa="si")
    texto = cliente.get(url, headers=cabeceras_admin).json()["texto"]
    assert "sunat.gob.pe" in texto


# --- El logotipo ---------------------------------------------------------------
def test_el_logotipo_se_manda_como_mapa_de_bits():
    """El comando GS v 0 lleva la cabecera y el ancho del papel."""
    mapa = bytes_logo("sello")
    assert mapa, "el logo del sello no se generó"

    comando = comando_imagen(mapa, 48 * PUNTOS_POR_CARACTER)
    assert comando[:4] == b"\x1d\x76\x30\x00"  # GS v 0, modo normal

    bytes_por_linea = comando[4] | (comando[5] << 8)
    alto = comando[6] | (comando[7] << 8)
    assert bytes_por_linea * 8 >= 224  # el sello más el centrado
    assert alto == 224
    assert len(comando) == 8 + bytes_por_linea * alto


def test_el_logotipo_se_centra_en_el_papel():
    mapa = bytes_logo("sello")
    ancho_puntos = 48 * PUNTOS_POR_CARACTER
    comando = comando_imagen(mapa, ancho_puntos)

    bytes_por_linea = comando[4] | (comando[5] << 8)
    # El sello mide 224 puntos y queda centrado en los 576 del papel:
    # 22 bytes de margen a cada lado.
    assert bytes_por_linea == 28 + 22


def test_el_ticket_lleva_el_logotipo(cliente, cabeceras_admin, unidades, almacen, db):
    _configurar(cliente, cabeceras_admin, ticket_logo="sello")
    producto = _producto(cliente, cabeceras_admin, unidades)
    _ingresar(cliente, cabeceras_admin, producto, almacen.id)
    venta = _vender(cliente, cabeceras_admin, producto, almacen.id)

    from app.db.models import DetalleVenta, Venta
    from app.services import tickets

    respuesta = cliente.get(
        f"/api/v1/impresora/ticket/{venta['id']}", headers=cabeceras_admin
    )
    assert respuesta.status_code == 200
    assert "[ LOGOTIPO ]" in respuesta.json()["texto"]

    # Y los bytes ESC/POS llevan el comando de imagen.
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload

    from app.db.models import DetalleVenta as Detalle, Venta as VentaBD
    from app.services import tickets

    venta_bd = db.execute(
        select(VentaBD)
        .options(
            selectinload(VentaBD.detalles).selectinload(Detalle.producto),
            selectinload(VentaBD.detalles).selectinload(Detalle.presentacion),
            selectinload(VentaBD.usuario),
        )
        .where(VentaBD.id == venta["id"])
    ).scalar_one()
    bytes_ticket = tickets.construir_ticket(db, venta_bd)
    assert b"\x1d\x76\x30\x00" in bytes_ticket


# --- El importe en letras ------------------------------------------------------
@pytest.mark.parametrize(
    ("numero", "esperado"),
    [
        (0, "CERO"),
        (1, "UNO"),
        (15, "QUINCE"),
        (21, "VEINTIUNO"),
        (30, "TREINTA"),
        (31, "TREINTA Y UNO"),
        (100, "CIENTO"),
        (101, "CIENTO UNO"),
        (305, "TRESCIENTOS CINCO"),
        (1000, "MIL"),
        (1500, "MIL QUINIENTOS"),
        (20000, "VEINTE MIL"),
        (1000000, "UNO MILLÓN"),
    ],
)
def test_el_entero_en_letras(numero: int, esperado: str) -> None:
    assert entero_en_letras(numero) == esperado


def test_el_importe_en_letras_dice_los_centimos() -> None:
    assert importe_en_letras(Decimal("305.00")) == "TRESCIENTOS CINCO CON 00/100 SOLES"
    assert importe_en_letras(Decimal("258.47")) == "DOSCIENTOS CINCUENTA Y OCHO CON 47/100 SOLES"
    assert importe_en_letras("46.53") == "CUARENTA Y SEIS CON 53/100 SOLES"
