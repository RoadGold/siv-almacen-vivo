"""Carga el catálogo consolidado de Molinera Sequeiros.

Lee `datos/catalogo/Catalogo_SIV_consolidado.md` (el catálogo que mantiene la
tienda) y crea todo lo que hace falta para trabajar:

- Los proveedores (la columna «Marca» del archivo son los proveedores que
  suministran cada producto; los que no tienen ninguno se asignan al
  proveedor «Por asignar»).
- Las categorías.
- Los productos, con **una** presentación de venta cada uno, derivada de la
  columna «Presentación de venta» o, si viene en blanco, del propio nombre
  del producto («X 40 KG» → «saco 40 kg»).
- El stock inicial, como lotes de `INVENTARIO_INICIAL`.

Reglas que aplica (las del archivo, explicadas):

| Columna del archivo | Qué hace |
|---|---|
| Código | Se **regenera** a partir del nombre del producto |
| Marca | Proveedor del producto (habitual) y marca |
| Unidad base | Siempre `UND`: todo se vende por unidad |
| Presentación de venta | Una presentación con factor 1; si está vacía se deduce del nombre |
| Precio de venta | El del archivo (aún vacío en el catálogo) |
| ¿Admite fracción? | `SI` → producto y presentación admiten medias; `NO` o vacío → no |
| Stock inicial | Un lote de inventario inicial por producto |

Uso:
    python -m app.cli.cargar_catalogo_consolidado --simular
    python -m app.cli.cargar_catalogo_consolidado

Es idempotente: se puede volver a ejecutar sin duplicar nada.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any


def _preparar_consola() -> None:
    """Evita errores de codificación en la consola de Windows (cp1252)."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover
            pass


_preparar_consola()

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    Almacen,
    Categoria,
    Existencia,
    LoteInventario,
    Marca,
    PresentacionProducto,
    Producto,
    ProductoProveedor,
    Proveedor,
    TipoMovimiento,
    UnidadMedida,
    Usuario,
)
from app.db.session import SessionLocal
from app.domain.unidades import dec, q4, q6
from app.services import catalogo, inventario
from app.services import lotes as servicio_lotes

#: Raíz del repositorio (tres niveles arriba de `app/cli`).
RAIZ = Path(__file__).resolve().parents[3]

#: Catálogo consolidado que se carga por defecto.
ARCHIVO_POR_DEFECTO = RAIZ / "datos" / "catalogo" / "Catalogo_SIV_consolidado.md"

#: Donde se deja la tabla de equivalencia entre el código del archivo y el
#: código nuevo (que se deriva del nombre del producto).
ARCHIVO_CODIGOS = RAIZ / "datos" / "catalogo" / "codigos.csv"

#: Proveedor al que se asignan los productos que no traen proveedor.
PROVEEDOR_SIN_ASIGNAR = "Por asignar"

#: Prefijo corto de cada proveedor, para construir el código del producto.
PREFIJOS_PROVEEDOR = {
    "vitamaxpro": "VMP",
    "tomasino": "TOM",
    "vetex": "VET",
    "sequeiros": "SEQ",
    "ricocan": "RIC",
    "ricocat": "RIC",
    "bosko": "BOS",
    "michicat": "MIC",
    "mimascot": "MIM",
    "thor": "THR",
    "super": "SUP",
    "supercat": "SUC",
    "zeus": "ZEU",
    "ktito": "KTI",
}

#: Longitud máxima del código del producto (la acepta `ProductoIn`).
LARGO_CODIGO = 40

#: Palabras que delatan que el empaque es una bolsa y no un saco.
CATEGORIAS_DE_BOLSA = {"mascotas"}


# --------------------------------------------------------------------------
# Lectura del archivo
# --------------------------------------------------------------------------


def _normalizar(texto: str) -> str:
    """Sin acentos, sin signos y en minúsculas: 'Alimentos balanceados' -> 'alimentos balanceados'."""
    limpio = "".join(
        c for c in unicodedata.normalize("NFD", texto.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", limpio).strip()


def _clave_columna(titulo: str) -> str:
    """Clave de búsqueda de una columna: solo letras y números."""
    return re.sub(r"[^a-z0-9]+", "", _normalizar(titulo))


@dataclass
class Seccion:
    """Una tabla del archivo, con su encabezado y sus filas."""

    encabezado: list[str]
    filas: list[list[str]]

    def columna(self, titulo: str) -> int:
        clave = _clave_columna(titulo)
        for indice, nombre in enumerate(self.encabezado):
            if _clave_columna(nombre) == clave:
                return indice
        raise KeyError(f"La columna «{titulo}» no está en la tabla.")

    def valor(self, fila: list[str], titulo: str) -> str:
        indice = self.columna(titulo)
        if indice >= len(fila):
            return ""
        return fila[indice].strip()


def _leer_secciones(texto: str) -> dict[str, Seccion]:
    """Parte el markdown en sus tablas `## Título`."""
    secciones: dict[str, list[str]] = {}
    actual: str | None = None
    for linea in texto.splitlines():
        if linea.startswith("## "):
            actual = linea[3:].strip()
            secciones[actual] = []
        elif actual is not None:
            secciones[actual].append(linea)

    resultado: dict[str, Seccion] = {}
    for titulo, lineas in secciones.items():
        filas = [
            [celda.strip() for celda in linea.strip().strip("|").split("|")]
            for linea in lineas
            if linea.startswith("|") and not re.match(r"^\|[\s\-:|]+\|$", linea)
        ]
        if len(filas) < 2:
            continue
        resultado[titulo] = Seccion(encabezado=filas[0], filas=filas[1:])
    return resultado


# --------------------------------------------------------------------------
# Reglas del catálogo
# --------------------------------------------------------------------------


@dataclass
class ProductoConsolidado:
    """Un producto del catálogo, ya con todas las reglas aplicadas."""

    codigo_archivo: str
    codigo: str
    nombre: str
    categoria: str
    proveedor: str
    presentacion: str
    factor_base: str
    precio_venta: str
    costo_referencia: str
    permite_fraccion: bool
    stock_inicial: str
    costo_inicial: str
    presentacion_compra: str
    avisos: list[str] = field(default_factory=list)


def _kilos_del_nombre(nombre: str) -> int | None:
    """Saca el peso del empaque del nombre del producto.

    «X 40 KG» -> 40 · «20X1 KG» -> 20 (20 bolsas de 1 kg) · «CERDO INICIO 2
    X 40 KG» -> 40 (el 2 es el número de variante, no un multiplicador).
    """
    texto = nombre.upper()
    # Multiplicador pegado: «20X1 KG».
    coincidencia = re.search(r"(\d+)X(\d+)\s*KG", texto)
    if coincidencia:
        return int(coincidencia.group(1)) * int(coincidencia.group(2))
    # «X 40 KG» (con el peso detrás de la X).
    coincidencia = re.search(r"X\s*(\d+)\s*KG", texto)
    if coincidencia:
        return int(coincidencia.group(1))
    # «40 KG» sueltos.
    coincidencia = re.search(r"(\d+)\s*KG", texto)
    if coincidencia:
        return int(coincidencia.group(1))
    return None


def _empaque_desde_nombre(nombre: str, categoria: str) -> str:
    """Deduce el empaque de venta a partir del nombre del producto.

    «VITAMAXPRO PICO DE ORO INICIO X 20 KG» -> «saco 20 kg»
    «VITAMAXPRO PICO DE ORO COMBATE 20X1 KG» -> «saco 20 kg»
    «RICOCAT CACHORRO ... X 1 KG» -> «bolsa 1 kg»
    """
    kilos = _kilos_del_nombre(nombre)
    if kilos is None:
        return "saco"
    empaque = "bolsa" if _normalizar(categoria) in CATEGORIAS_DE_BOLSA and kilos == 1 else "saco"
    return f"{empaque} {kilos} kg"


def _codigo_de_nombre(nombre: str, proveedor: str, usados: set[str]) -> str:
    """Construye el código del producto a partir de su nombre.

    «VITAMAXPRO POLLOS CRECIMIENTO PREMIUN X 40 KG» con el proveedor
    VITAMAXPRO -> «VMP-POLLOS-CRECIMIENTO-PREMIUN-X-40-KG».

    El código no se corta a mitad de palabra: si no cabe entero, se añaden
    palabras mientras quepa y se para ahí.
    """
    prefijo = PREFIJOS_PROVEEDOR.get(_normalizar(proveedor), "SIN")
    cuerpo = nombre
    marca = proveedor.strip()
    if marca and _normalizar(marca) != _normalizar(PROVEEDOR_SIN_ASIGNAR):
        if cuerpo.upper().startswith(marca.upper()):
            cuerpo = cuerpo[len(marca) :].strip()

    partes = [
        parte
        for parte in re.split(r"[^A-Z0-9]+", unicodedata.normalize("NFD", cuerpo.upper()))
        if parte
    ]
    if not partes:
        partes = ["PRODUCTO"]

    codigo = prefijo
    for parte in partes:
        candidato = f"{codigo}-{parte}"
        if len(candidato) > LARGO_CODIGO:
            break
        codigo = candidato

    if codigo in usados:
        numero = 2
        while True:
            sufijo = f"-{numero}"
            candidato = f"{codigo[: LARGO_CODIGO - len(sufijo)]}{sufijo}"
            if candidato not in usados:
                codigo = candidato
                break
            numero += 1
    usados.add(codigo)
    return codigo


def _es_verdadero(texto: str) -> bool:
    return texto.strip().upper() in {"SI", "SÍ", "X", "1", "TRUE", "VERDADERO"}


def _aplicar_reglas(catalogo: Seccion) -> list[ProductoConsolidado]:
    """Aplica todas las reglas del archivo y devuelve los productos."""
    usados: set[str] = set()
    productos: list[ProductoConsolidado] = []

    for fila in catalogo.filas:
        nombre = re.sub(r"\s+", " ", catalogo.valor(fila, "Nombre del producto")).strip()
        if not nombre:
            continue

        avisos: list[str] = []
        proveedor = catalogo.valor(fila, "Marca") or PROVEEDOR_SIN_ASIGNAR
        categoria = catalogo.valor(fila, "Categoría") or "Sin categoría"

        presentacion = _normalizar_presentacion(catalogo.valor(fila, "Presentación de venta"))
        if not presentacion:
            presentacion = _empaque_desde_nombre(nombre, categoria)
            avisos.append("presentación deducida del nombre")

        factor = catalogo.valor(fila, "Factor de conversión") or "1"
        precio = catalogo.valor(fila, "Precio de venta") or "0"
        costo_ref = catalogo.valor(fila, "Costo de referencia") or "0"
        stock = catalogo.valor(fila, "Stock inicial (opcional)") or "0"
        costo_inicial = catalogo.valor(fila, "Costo unitario inicial (opcional)") or "0"

        codigo_archivo = catalogo.valor(fila, "Código")
        codigo = _codigo_de_nombre(nombre, proveedor, usados)

        if dec(stock) < 0:
            avisos.append("stock inicial negativo: se toma 0")
            stock = "0"

        productos.append(
            ProductoConsolidado(
                codigo_archivo=codigo_archivo,
                codigo=codigo,
                nombre=nombre,
                categoria=categoria,
                proveedor=proveedor,
                presentacion=presentacion,
                factor_base=factor,
                precio_venta=precio,
                costo_referencia=costo_ref,
                permite_fraccion=_es_verdadero(catalogo.valor(fila, "¿Admite fracción? (SI/NO)")),
                stock_inicial=stock,
                costo_inicial=costo_inicial,
                presentacion_compra=_normalizar_presentacion(
                    catalogo.valor(fila, "Presentación de compra (opcional)")
                ),
                avisos=avisos,
            )
        )

    return productos


def _normalizar_presentacion(texto: str) -> str:
    """'Saco 20 kg ' -> 'saco 20 kg' (sin mayúsculas ni espacios de sobra)."""
    limpio = re.sub(r"\s+", " ", texto.strip().lower())
    return limpio


# --------------------------------------------------------------------------
# Carga en la base de datos
# --------------------------------------------------------------------------


def _obtener_crear_categoria(db: Session, nombre: str) -> Categoria:
    categoria = db.execute(
        select(Categoria).where(func.lower(Categoria.nombre) == nombre.strip().lower())
    ).scalar_one_or_none()
    if categoria is None:
        categoria = Categoria(nombre=nombre.strip())
        db.add(categoria)
        db.flush()
    return categoria


def _obtener_crear_marca(db: Session, nombre: str) -> Marca:
    marca = db.execute(
        select(Marca).where(func.lower(Marca.nombre) == nombre.strip().lower())
    ).scalar_one_or_none()
    if marca is None:
        marca = Marca(nombre=nombre.strip())
        db.add(marca)
        db.flush()
    return marca


def _obtener_crear_proveedor(db: Session, nombre: str) -> Proveedor:
    proveedor = db.execute(
        select(Proveedor).where(func.lower(Proveedor.razon_social) == nombre.strip().lower())
    ).scalar_one_or_none()
    if proveedor is None:
        codigo = f"PRV-{PREFIJOS_PROVEEDOR.get(_normalizar(nombre), 'SIN')}"
        existente = db.execute(
            select(Proveedor).where(func.lower(Proveedor.codigo) == codigo.lower())
        ).scalar_one_or_none()
        if existente is not None:
            codigo = f"{codigo}-{len(list(db.execute(select(Proveedor)).scalars().all())) + 1}"
        proveedor = Proveedor(
            codigo=codigo,
            razon_social=nombre.strip(),
            nombre_comercial=nombre.strip(),
            activo=True,
        )
        db.add(proveedor)
        db.flush()
    return proveedor


def _presentacion_de(producto: Producto, nombre: str) -> PresentacionProducto | None:
    return next(
        (p for p in producto.presentaciones if p.nombre.lower() == nombre.lower()),
        None,
    )


def _cargar_producto(
    db: Session,
    item: ProductoConsolidado,
    categoria: Categoria,
    marca: Marca,
    unidad: UnidadMedida,
    proveedor: Proveedor,
) -> tuple[Producto, str]:
    """Crea o actualiza un producto con su presentación de venta."""
    existente = db.execute(
        select(Producto).where(func.lower(Producto.codigo) == item.codigo.lower())
    ).scalar_one_or_none()

    if existente is not None:
        producto = existente
        catalogo.actualizar_producto(
            db,
            producto.id,
            {
                "nombre": item.nombre,
                "categoria_id": categoria.id,
                "marca_id": marca.id,
                "activo": True,
            },
        )
        producto.activo = True
        producto.unidad_base_id = unidad.id
        producto.permite_fraccion = item.permite_fraccion
        estado = "actualizado"
    else:
        producto = catalogo.crear_producto(
            db,
            {
                "codigo": item.codigo,
                "nombre": item.nombre,
                "descripcion": None,
                "categoria_id": categoria.id,
                "marca_id": marca.id,
                "unidad_base_id": unidad.id,
                "stock_minimo_base": "0",
                "permite_fraccion": item.permite_fraccion,
                "activo": True,
                "presentaciones": [],
            },
        )
        estado = "nuevo"

    # --- La presentación de venta (una por producto) ---------------------
    presentacion = _presentacion_de(producto, item.presentacion)
    if presentacion is None:
        # Se agrega a la colección del producto para que quede disponible
        # en el resto de la carga (el stock inicial la necesita).
        presentacion = PresentacionProducto(
            nombre=item.presentacion,
            factor_base=dec(item.factor_base),
            precio_venta=dec(item.precio_venta),
            costo_referencia=dec(item.costo_referencia),
            codigo_barras=None,
            es_compra=True,
            es_venta=True,
            permite_fraccion=item.permite_fraccion,
            activo=True,
        )
        producto.presentaciones.append(presentacion)
        db.flush()
    else:
        presentacion.factor_base = dec(item.factor_base)
        presentacion.precio_venta = dec(item.precio_venta)
        presentacion.costo_referencia = dec(item.costo_referencia)
        presentacion.es_compra = True
        presentacion.es_venta = True
        presentacion.permite_fraccion = item.permite_fraccion
        presentacion.activo = True

    # Las presentaciones que sobren (de una carga anterior) se desactivan.
    for otra in producto.presentaciones:
        if otra.id != presentacion.id:
            otra.activo = False

    # --- El proveedor --------------------------------------------------------
    vinculo = db.execute(
        select(ProductoProveedor).where(
            ProductoProveedor.producto_id == producto.id,
            ProductoProveedor.proveedor_id == proveedor.id,
        )
    ).scalar_one_or_none()
    presentacion_compra = _presentacion_de(producto, item.presentacion_compra)
    if vinculo is None:
        db.add(
            ProductoProveedor(
                producto_id=producto.id,
                proveedor_id=proveedor.id,
                habitual=True,
                presentacion_id=presentacion_compra.id if presentacion_compra else None,
            )
        )
        db.flush()
    else:
        vinculo.habitual = True
        vinculo.presentacion_id = presentacion_compra.id if presentacion_compra else None

    return producto, estado


def _cargar_stock_inicial(
    db: Session,
    producto: Producto,
    item: ProductoConsolidado,
    almacen_id: int,
    usuario_id: int | None,
) -> bool:
    """Registra el stock inicial del conteo como lote de inventario."""
    cantidad_pres = dec(item.stock_inicial)
    if cantidad_pres <= 0:
        return False

    presentacion = _presentacion_de(producto, item.presentacion)
    if presentacion is None:
        return False

    factor = dec(presentacion.factor_base)
    cantidad_base = q4(cantidad_pres * factor)
    costo_unitario = dec(item.costo_inicial)
    costo_base = q6(costo_unitario * factor)

    # Idempotencia por (producto, presentación, origen INVENTARIO_INICIAL).
    lote_existente = db.execute(
        select(LoteInventario).where(
            LoteInventario.producto_id == producto.id,
            LoteInventario.almacen_id == almacen_id,
            LoteInventario.presentacion_principal_id == presentacion.id,
            LoteInventario.origen == "INVENTARIO_INICIAL",
        )
    ).scalar_one_or_none()
    if lote_existente is not None:
        return False

    lote = servicio_lotes.crear_lote(
        db,
        producto_id=producto.id,
        almacen_id=almacen_id,
        cantidad_base=cantidad_base,
        cantidad_inicial=cantidad_base,
        costo_base=costo_base,
        costo_unitario=costo_unitario,
        costo_transporte=Decimal("0"),
        precio_venta=dec(presentacion.precio_venta),
        presentacion_id=presentacion.id,
        fecha_ingreso=date.today(),
        usuario_id=usuario_id,
        origen="INVENTARIO_INICIAL",
    )
    inventario.aplicar_entrada(
        db,
        almacen_id=almacen_id,
        producto_id=producto.id,
        cantidad_base=cantidad_base,
        costo_unitario_base=costo_base,
        tipo=TipoMovimiento.SALDO_INICIAL,
        origen_tipo="INVENTARIO_INICIAL",
        origen_id=0,
        usuario_id=usuario_id,
        referencia="Inventario inicial",
        lote_id=lote.id,
    )
    return True


def _desactivar_sobrantes(db: Session, codigos: set[str]) -> int:
    """Desactiva los productos que no están en el catálogo (no se borran)."""
    productos = db.execute(select(Producto)).scalars().all()
    desactivados = 0
    for producto in productos:
        if producto.codigo.lower() in codigos:
            continue
        if producto.activo:
            producto.activo = False
            for presentacion in producto.presentaciones:
                presentacion.activo = False
            desactivados += 1
    db.flush()
    return desactivados


def _reconciliar(catalogo: Seccion, control: Seccion | None) -> dict[str, Any]:
    """Compara el catálogo con la hoja de control (cantidad y regla de fracción)."""
    if control is None:
        return {}

    def codigo_de(fila: list[str]) -> str:
        return control.valor(fila, "Código SIV")

    por_codigo: dict[str, list[str]] = {}
    for fila in control.filas:
        codigo = codigo_de(fila)
        if codigo:
            por_codigo.setdefault(codigo, []).append(fila)

    diferencias_stock: list[str] = []
    diferencias_fraccion: list[str] = []
    con_control = 0

    for fila in catalogo.filas:
        codigo = catalogo.valor(fila, "Código")
        if not codigo or codigo not in por_codigo:
            continue
        con_control += 1
        control_fila = por_codigo[codigo][0]
        stock_catalogo = catalogo.valor(fila, "Stock inicial (opcional)")
        stock_control = control.valor(control_fila, "Cantidad original")
        if stock_catalogo != stock_control:
            diferencias_stock.append(
                f"{codigo}: catálogo {stock_catalogo or '—'} vs control {stock_control or '—'}"
            )
        fraccion_catalogo = _es_verdadero(catalogo.valor(fila, "¿Admite fracción? (SI/NO)"))
        fraccion_control = control.valor(control_fila, "1/2 saco (original)").lower() == "si"
        if fraccion_catalogo != fraccion_control:
            diferencias_fraccion.append(f"{codigo}")

    return {
        "con_control": con_control,
        "diferencias_stock": diferencias_stock,
        "diferencias_fraccion": diferencias_fraccion,
    }


def _escribir_mapa_codigos(productos: list[ProductoConsolidado]) -> None:
    """Guarda la equivalencia entre el código del archivo y el código nuevo."""
    ARCHIVO_CODIGOS.parent.mkdir(parents=True, exist_ok=True)
    with ARCHIVO_CODIGOS.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(["codigo_archivo", "codigo_nuevo", "nombre", "proveedor"])
        for item in productos:
            escritor.writerow([item.codigo_archivo, item.codigo, item.nombre, item.proveedor])


def cargar(
    db: Session,
    archivo: Path | None = None,
    simular: bool = False,
    con_stock: bool = True,
) -> dict[str, Any]:
    """Carga el catálogo consolidado. Devuelve el resumen de lo hecho.

    Con `con_stock=False` se crea el catálogo (productos, presentaciones,
    proveedores y la regla de «medio saco») pero **no el inventario inicial**:
    las existencias quedan en cero. Es lo que se usa en la instalación de
    producción, donde el sistema arranca sin mercadería en bodega y el stock
    se carga con el conteo físico.

    No borra el stock que ya exista: solo deja de crearlo.
    """
    ruta = archivo or ARCHIVO_POR_DEFECTO
    if not ruta.exists():
        raise RuntimeError(f"No se encuentra el catálogo consolidado: {ruta}")

    secciones = _leer_secciones(ruta.read_text(encoding="utf-8"))
    tabla_catalogo = next(
        (s for nombre, s in secciones.items() if _normalizar(nombre).startswith("catalogo")),
        None,
    )
    if tabla_catalogo is None:
        raise RuntimeError("El archivo no tiene la sección «Catalogo».")

    tabla_control = next(
        (s for nombre, s in secciones.items() if _normalizar(nombre).startswith("control")),
        None,
    )

    productos = _aplicar_reglas(tabla_catalogo)
    reconciliacion = _reconciliar(tabla_catalogo, tabla_control)

    resumen: dict[str, Any] = {
        "productos": len(productos),
        "presentaciones": sum(1 for p in productos if p.presentacion),
        "proveedores": len({p.proveedor for p in productos}),
        "categorias": len({p.categoria for p in productos}),
        "con_stock": sum(1 for p in productos if dec(p.stock_inicial) > 0) if con_stock else 0,
        "admite_fraccion": sum(1 for p in productos if p.permite_fraccion),
        "nuevos": 0,
        "actualizados": 0,
        "desactivados": 0,
        "lotes_iniciales": 0,
        "reconciliacion": reconciliacion,
        "avisos": [(p.codigo, a) for p in productos for a in p.avisos],
    }

    if simular:
        return resumen

    unidades = {u.codigo: u for u in db.execute(select(UnidadMedida)).scalars().all()}
    if "UND" not in unidades:
        raise RuntimeError(
            "No está registrada la unidad UND. Ejecute primero: "
            "python -m app.cli.instalar --usuario admin --password clave"
        )
    unidad = unidades["UND"]

    almacen = db.execute(
        select(Almacen).where(Almacen.activo.is_(True)).order_by(Almacen.id)
    ).scalars().first()
    if almacen is None:
        raise RuntimeError("No hay un almacén activo configurado.")

    admin = db.execute(select(Usuario).order_by(Usuario.id)).scalars().first()
    usuario_id = admin.id if admin else None

    proveedores: dict[str, Proveedor] = {}
    for item in productos:
        categoria = _obtener_crear_categoria(db, item.categoria)
        marca = _obtener_crear_marca(db, item.proveedor)
        clave = item.proveedor.strip().lower()
        if clave not in proveedores:
            proveedores[clave] = _obtener_crear_proveedor(db, item.proveedor)

        producto, estado = _cargar_producto(
            db, item, categoria, marca, unidad, proveedores[clave]
        )
        if estado == "nuevo":
            resumen["nuevos"] += 1
        else:
            resumen["actualizados"] += 1

        if con_stock and _cargar_stock_inicial(db, producto, item, almacen.id, usuario_id):
            resumen["lotes_iniciales"] += 1

    resumen["desactivados"] = _desactivar_sobrantes(
        db, {p.codigo.lower() for p in productos}
    )

    db.commit()
    _escribir_mapa_codigos(productos)
    return resumen


def main() -> int:
    analizador = argparse.ArgumentParser(
        description="Carga el catálogo consolidado de la tienda.",
    )
    analizador.add_argument(
        "--simular",
        action="store_true",
        help="Muestra lo que se cargaría sin escribir nada.",
    )
    analizador.add_argument(
        "--archivo",
        type=Path,
        default=None,
        help=f"Catálogo a cargar (por defecto: {ARCHIVO_POR_DEFECTO}).",
    )
    analizador.add_argument(
        "--sin-stock",
        action="store_true",
        help=(
            "Carga el catálogo pero no el inventario inicial: las existencias "
            "quedan en cero (es lo que se usa en la instalación de producción)."
        ),
    )
    argumentos = analizador.parse_args()

    db = SessionLocal()
    try:
        resumen = cargar(
            db,
            archivo=argumentos.archivo,
            simular=argumentos.simular,
            con_stock=not argumentos.sin_stock,
        )
    finally:
        db.close()

    encabezado = "SIMULACIÓN" if argumentos.simular else "Catálogo consolidado cargado"
    print(f"{encabezado}:")
    print(f"  Productos:            {resumen['productos']}")
    print(f"  Presentaciones:       {resumen['presentaciones']}")
    print(f"  Proveedores:          {resumen['proveedores']}")
    print(f"  Categorías:           {resumen['categorias']}")
    print(f"  Con stock inicial:    {resumen['con_stock']}")
    print(f"  Admiten media unidad: {resumen['admite_fraccion']}")
    if not argumentos.simular and argumentos.sin_stock:
        print("  Inventario inicial:   NO (las existencias quedan en cero)")
    if not argumentos.simular:
        print(f"  Productos nuevos:     {resumen['nuevos']}")
        print(f"  Productos actualizados: {resumen['actualizados']}")
        print(f"  Productos desactivados: {resumen['desactivados']}")
        print(f"  Lotes de inventario inicial: {resumen['lotes_iniciales']}")
        print(f"  Mapa de códigos:      {ARCHIVO_CODIGOS}")

    reconciliacion = resumen.get("reconciliacion") or {}
    if reconciliacion:
        print("  Conciliación con la hoja de control:")
        print(f"    Productos comparados:   {reconciliacion.get('con_control', 0)}")
        print(f"    Diferencias de stock:   {len(reconciliacion.get('diferencias_stock', []))}")
        print(f"    Diferencias de fracción: {len(reconciliacion.get('diferencias_fraccion', []))}")
        for diferencia in reconciliacion.get("diferencias_stock", [])[:10]:
            print(f"      · {diferencia}")

    if resumen.get("avisos"):
        print(f"  Avisos ({len(resumen['avisos'])}):")
        for codigo, aviso in resumen["avisos"][:10]:
            print(f"    · {codigo}: {aviso}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
