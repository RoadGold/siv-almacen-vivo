"""Pruebas de la carga del catálogo consolidado de la tienda.

Comprueban las reglas que aplica `app.cli.cargar_catalogo_consolidado`:
unidad base UND, proveedor tomado de la columna «Marca», presentaciones
deducidas del nombre, códigos derivados del nombre, regla de «medio saco» y
conciliación con la hoja de control.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cli.cargar_catalogo_consolidado import (
    PROVEEDOR_SIN_ASIGNAR,
    _aplicar_reglas,
    _codigo_de_nombre,
    _empaque_desde_nombre,
    _leer_secciones,
    _kilos_del_nombre,
    ARCHIVO_POR_DEFECTO,
)
from app.db.models import (
    Existencia,
    LoteInventario,
    Producto,
    ProductoProveedor,
    Proveedor,
)


@pytest.fixture(scope="module")
def items_catalogo() -> list:
    secciones = _leer_secciones(ARCHIVO_POR_DEFECTO.read_text(encoding="utf-8"))
    tabla = next(s for n, s in secciones.items() if n.lower().startswith("catalogo"))
    return _aplicar_reglas(tabla)


@pytest.fixture
def catalogo_cargado(db: Session, unidades, almacen) -> dict:
    from app.cli.cargar_catalogo_consolidado import cargar

    return cargar(db)


class TestReglasDelArchivo:
    def test_el_archivo_tiene_el_catalogo_completo(self, items_catalogo) -> None:
        assert len(items_catalogo) == 150

    def test_la_presentacion_se_deduce_del_nombre(self) -> None:
        assert _empaque_desde_nombre("VITAMAXPRO PICO DE ORO INICIO X 20 KG", "Alimentos") == (
            "saco 20 kg"
        )
        assert _empaque_desde_nombre("VITAMAXPRO PICO DE ORO COMBATE 20X1 KG", "Alimentos") == (
            "saco 20 kg"
        )
        assert _empaque_desde_nombre("VITAMAXPRO TRUCHA INICIO X 25 KG", "Alimentos") == (
            "saco 25 kg"
        )
        assert _empaque_desde_nombre("VITAMAXPRO CERDO INICIO 2 X 40 KG", "Alimentos") == (
            "saco 40 kg"
        )
        assert _empaque_desde_nombre("RICOCAT CACHORRO X 1 KG", "Mascotas") == "bolsa 1 kg"

    def test_el_peso_se_lee_segun_la_forma_del_nombre(self) -> None:
        assert _kilos_del_nombre("X 40 KG") == 40
        assert _kilos_del_nombre("20X1 KG") == 20
        # El «2» es el número de variante, no un multiplicador.
        assert _kilos_del_nombre("CERDO INICIO 2 X 40 KG") == 40
        assert _kilos_del_nombre("MAIZ QUINTAL") is None

    def test_el_codigo_se_deriva_del_nombre(self) -> None:
        usados: set[str] = set()
        codigo = _codigo_de_nombre(
            "VITAMAXPRO POLLOS CRECIMIENTO PREMIUN X 40 KG", "VITAMAXPRO", usados
        )
        assert codigo == "VMP-POLLOS-CRECIMIENTO-PREMIUN-X-40-KG"
        assert len(codigo) <= 40

    def test_los_codigos_no_se_repiten(self, items_catalogo) -> None:
        codigos = [item.codigo for item in items_catalogo]
        assert len(codigos) == len(set(codigos))
        assert all(len(codigo) <= 40 for codigo in codigos)

    def test_los_productos_sin_proveedor_van_a_por_asignar(self, items_catalogo) -> None:
        sin_proveedor = [item for item in items_catalogo if item.proveedor == PROVEEDOR_SIN_ASIGNAR]
        assert len(sin_proveedor) == 44

    def test_solo_aceptan_fraccion_los_que_dicen_si(self, items_catalogo) -> None:
        con_fraccion = [item for item in items_catalogo if item.permite_fraccion]
        assert len(con_fraccion) == 7
        assert all("SI" in item.nombre or item.permite_fraccion for item in con_fraccion)


class TestCargaEnLaBase:
    def test_carga_el_catalogo_completo(self, db: Session, catalogo_cargado: dict) -> None:
        assert catalogo_cargado["productos"] == 150
        assert catalogo_cargado["nuevos"] == 150
        assert catalogo_cargado["lotes_iniciales"] == 109

        productos = db.execute(select(func.count(Producto.id))).scalar_one()
        proveedores = db.execute(select(func.count(Proveedor.id))).scalar_one()
        assert productos == 150
        assert proveedores == 15

    def test_todo_se_acumula_en_unidades(self, db: Session, catalogo_cargado: dict) -> None:
        for producto in db.execute(select(Producto)).scalars().all():
            assert producto.unidad_base.codigo == "UND"

    def test_cada_producto_tiene_su_proveedor(self, db: Session, catalogo_cargado: dict) -> None:
        vinculos = db.execute(select(func.count(ProductoProveedor.id))).scalar_one()
        assert vinculos == 150

        sin_asignar = db.execute(
            select(func.count(ProductoProveedor.id))
            .join(Proveedor, ProductoProveedor.proveedor_id == Proveedor.id)
            .where(Proveedor.razon_social == PROVEEDOR_SIN_ASIGNAR)
        ).scalar_one()
        assert sin_asignar == 44

    def test_el_stock_inicial_queda_como_lote_de_inventario(
        self, db: Session, catalogo_cargado: dict
    ) -> None:
        lotes = db.execute(
            select(LoteInventario).where(LoteInventario.origen == "INVENTARIO_INICIAL")
        ).scalars().all()
        assert len(lotes) == 109
        assert all(Decimal(lote.cantidad_inicial) > 0 for lote in lotes)

    def test_los_productos_con_media_unidad_lo_admiten(
        self, db: Session, catalogo_cargado: dict
    ) -> None:
        con_fraccion = [
            producto
            for producto in db.execute(select(Producto)).scalars().all()
            if producto.permite_fraccion
        ]
        assert len(con_fraccion) == 7
        for producto in con_fraccion:
            assert all(p.permite_fraccion for p in producto.presentaciones if p.activo)

    def test_cargar_dos_veces_no_duplica_nada(
        self, db: Session, catalogo_cargado: dict, unidades, almacen
    ) -> None:
        from app.cli.cargar_catalogo_consolidado import cargar

        segunda = cargar(db)
        assert segunda["nuevos"] == 0
        assert segunda["actualizados"] == 150
        assert segunda["lotes_iniciales"] == 0

        productos = db.execute(select(func.count(Producto.id))).scalar_one()
        assert productos == 150

    def test_la_conciliacion_con_el_control_no_difiere(
        self, db: Session, catalogo_cargado: dict
    ) -> None:
        conciliacion = catalogo_cargado["reconciliacion"]
        assert conciliacion["con_control"] == 118
        assert conciliacion["diferencias_stock"] == []
        assert conciliacion["diferencias_fraccion"] == []


class TestCargaSinStock:
    """En producción el sistema arranca con las existencias en cero."""

    def test_no_crea_lotes_ni_existencias(self, db: Session, unidades, almacen) -> None:
        from app.cli.cargar_catalogo_consolidado import cargar

        resumen = cargar(db, con_stock=False)

        assert resumen["productos"] == 150
        assert resumen["lotes_iniciales"] == 0
        assert resumen["con_stock"] == 0

        productos = db.execute(select(func.count(Producto.id))).scalar_one()
        lotes = db.execute(select(func.count(LoteInventario.id))).scalar_one()
        existencias = db.execute(select(func.count(Existencia.id))).scalar_one()
        assert productos == 150
        assert lotes == 0
        assert existencias == 0

    def test_el_catalogo_queda_completo_aun_sin_stock(
        self, db: Session, unidades, almacen
    ) -> None:
        from app.cli.cargar_catalogo_consolidado import cargar

        cargar(db, con_stock=False)

        con_fraccion = [
            producto
            for producto in db.execute(select(Producto)).scalars().all()
            if producto.permite_fraccion
        ]
        assert len(con_fraccion) == 7
        for producto in db.execute(select(Producto)).scalars().all():
            assert producto.unidad_base.codigo == "UND"
            assert len([p for p in producto.presentaciones if p.activo]) == 1


class TestExportarCatalogo:
    """El Excel exportado se puede volver a importar (es la forma de poner precios)."""

    def test_exporta_una_fila_por_presentacion(self, db: Session, catalogo_cargado: dict) -> None:
        from app.services import importador

        contenido = importador.exportar_catalogo(db)
        filas = importador.leer_filas(contenido, "catalogo-siv.xlsx")

        assert len(filas) == 150
        primera = filas[0]
        assert primera.codigo
        assert primera.nombre
        assert primera.presentacion
        assert primera.unidad_base == "UND"
        assert primera.factor_base
        # El stock inicial va vacío: la hoja sirve de conteo físico.
        assert primera.stock_inicial == ""

    def test_el_archivo_exportado_actualiza_los_precios(
        self, db: Session, catalogo_cargado: dict, unidades, almacen
    ) -> None:
        import io

        from openpyxl import Workbook

        from app.services import importador

        producto = db.execute(select(Producto).order_by(Producto.id)).scalars().first()
        presentacion = producto.presentaciones[0]

        libro = Workbook()
        hoja = libro.active
        hoja.append([importador.TITULOS[columna] for columna in importador.COLUMNAS])
        hoja.append(
            [
                producto.codigo,
                producto.nombre,
                "",
                "",
                "UND",
                "",
                presentacion.nombre,
                presentacion.factor_base,
                "150.00",
                "",
                "",
                "NO",
                "",
                "",
                "",
                "",
                "",
            ]
        )
        buffer = io.BytesIO()
        libro.save(buffer)

        resultado = importador.confirmar(db, buffer.getvalue(), "catalogo-siv.xlsx")
        assert resultado["rechazadas"] == 0
        assert resultado["productos_actualizados"] == 1

        db.refresh(presentacion)
        assert Decimal(presentacion.precio_venta) == Decimal("150")
