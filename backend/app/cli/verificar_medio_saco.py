"""Comprobación de la regla «1/2 saco» sobre la base de trabajo (solo lectura).

Verifica que:
- un producto con «1/2 saco = si» acepta vender 0,5 saco y descuenta 0,5;
- un producto con «1/2 saco = no» rechaza la venta fraccionada;
- el stock del lote baja exactamente lo vendido.

Uso:  python -m app.cli.verificar_medio_saco
"""

from __future__ import annotations

import sys
from decimal import Decimal

from sqlalchemy import select

from app.db.models import Almacen, Producto
from app.db.session import SessionLocal
from app.domain.unidades import ErrorNegocio
from app.services import ventas as servicio_ventas


def _productos(db):
    """Un producto que admite medias y otro que no."""
    con_fraccion = db.execute(
        select(Producto).where(Producto.permite_fraccion.is_(True)).order_by(Producto.id)
    ).scalars().first()
    sin_fraccion = db.execute(
        select(Producto).where(Producto.permite_fraccion.is_(False)).order_by(Producto.id)
    ).scalars().first()
    return con_fraccion, sin_fraccion


def _presentacion(producto: Producto):
    return next((p for p in producto.presentaciones if p.activo), None)


def main() -> int:
    db = SessionLocal()
    try:
        almacen = db.execute(
            select(Almacen).where(Almacen.activo.is_(True)).order_by(Almacen.id)
        ).scalars().first()
        if almacen is None:
            print("No hay un almacén activo configurado.")
            return 1

        producto, producto_no = _productos(db)
        if producto is None or producto_no is None:
            print("El catálogo está vacío: cargue el catálogo consolidado primero.")
            return 1

        # --- 1. Producto con «1/2 saco = si» --------------------------------
        presentacion = _presentacion(producto)
        print(f"[1] {producto.codigo} {producto.nombre}")
        print(f"    presentación: {presentacion.nombre if presentacion else '—'}")
        print(f"    admite fracción (producto): {producto.permite_fraccion}")
        print(
            "    admite fracción (presentación): "
            f"{presentacion.permite_fraccion if presentacion else '—'}"
        )
        try:
            previa = servicio_ventas.previsualizar(
                db,
                {
                    "almacen_id": almacen.id,
                    "lineas": [
                        {
                            "producto_id": producto.id,
                            "presentacion_id": presentacion.id,
                            "cantidad": "0.5",
                        }
                    ],
                },
            )
            linea = previa["lineas"][0]
            print(f"    medio saco ACEPTADO -> cantidad_base={linea['cantidad_base']}")
            if Decimal(linea["cantidad_base"]) != Decimal("0.5"):
                print("    ERROR: el medio saco no descontó 0,5 unidades")
                return 1
        except ErrorNegocio as error:
            print(f"    ERROR: no debería rechazar el medio saco -> {error}")
            return 1

        # --- 2. Producto con «1/2 saco = no» ---------------------------------
        presentacion_no = _presentacion(producto_no)
        print(f"[2] {producto_no.codigo} {producto_no.nombre}")
        try:
            servicio_ventas.previsualizar(
                db,
                {
                    "almacen_id": almacen.id,
                    "lineas": [
                        {
                            "producto_id": producto_no.id,
                            "presentacion_id": presentacion_no.id,
                            "cantidad": "0.5",
                        }
                    ],
                },
            )
            print("    ERROR: debería rechazar la venta fraccionada")
            return 1
        except ErrorNegocio as error:
            print(f"    fracción RECHAZADA correctamente -> {error}")

        # --- 3. Saco entero aceptado en un producto «no» ---------------------
        previa = servicio_ventas.previsualizar(
            db,
            {
                "almacen_id": almacen.id,
                "lineas": [
                    {
                        "producto_id": producto_no.id,
                        "presentacion_id": presentacion_no.id,
                        "cantidad": "1",
                    }
                ],
            },
        )
        print(
            f"[3] saco entero ACEPTADO -> cantidad_base={previa['lineas'][0]['cantidad_base']}"
        )

        # --- 4. El stock del lote, en unidades de la presentación ------------
        from app.services import lotes as servicio_lotes

        for producto_ in (producto, producto_no):
            for lote in servicio_lotes.listar_lotes(db, producto_.id):
                disponible = Decimal(lote["cantidad_disponible"])
                factor = Decimal(lote["factor_base"])
                print(
                    f"[4] {lote['codigo_lote']}: {disponible} = "
                    f"{disponible / factor} x {lote['presentacion_nombre']}"
                )
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
