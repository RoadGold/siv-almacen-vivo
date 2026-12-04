# Molinera Sequeiros · Sistema de inventario

Sistema web local de inventario, proveedores, abastecimiento y ventas para una tienda de abarrotes.

**Proveedor → Abastecimiento → Existencias → Venta → Movimiento auditado → Reporte.**

Funciona sin Internet. Todo el stack se ejecuta en el equipo del negocio.

---

## Estado actual del proyecto

| Fase del plan | Estado |
|---|---|
| Fase 0 · Descubrimiento y reglas operativas | ✅ Completada (`docs/requisitos/especificacion-funcional.md`) |
| Fase 1 · Diseño UX/UI | 🔄 En curso (prototipo navegable en `frontend/`) |
| Fase 2 · Fundación técnica | ✅ Completada (FastAPI + React + PostgreSQL + Docker + pruebas) |
| Fase 3 · Modelo de datos y motor de inventario | ✅ Completada (migraciones, existencias, kardex, costo promedio, conciliación) |
| Fase 4 · Productos, unidades y presentaciones | ✅ Catálogo, presentaciones, importación Excel con vista previa |
| Fase 5 · Proveedores | ✅ Alta, productos habituales, costos e historial |
| Fase 6 · Abastecimiento desde proveedor | ✅ Flujo de 3 pasos, previsualización, confirmación y reversión. **Cada línea crea un lote con su precio de venta** |
| Fase 7 · Punto de venta | ✅ Carrito, cinta de impacto, idempotencia, concurrencia, **precios variables con límite de descuento**, **selección de lote (PEPS)**, **cobro** (forma de pago, recibido, vuelto) e **impresión del ticket** |
| Fase 8 · Exploración, kardex y radar | ✅ Ficha viva con **panel de lotes**, radar, conciliación y **pantalla de kardex** |
| Fase 9 · Reportes e indicadores | ✅ Ventas, costos, valorización, margen bruto, exportación CSV y **pantalla Analizar** |
| Fase 10 · Seguridad, roles y respaldo | ✅ Roles, auditoría (incluidos los cambios de precio), **configuración del negocio**, respaldo y restauración |
| Fase 11 · Pruebas, empaquetado y puesta en marcha | 🔄 En curso (380 pruebas de backend y 121 de frontend en verde + recorrido de aceptación E2E). **Instalación en Windows con arranque automático** lista. **Pendiente**: empaquetador (instalador con asistente) y prueba física de la impresora |

---

## Estructura del repositorio

```text
siv-almacen-vivo/
├── backend/                 # API FastAPI (Python 3.11)
│   ├── app/
│   │   ├── api/v1/routers/  # endpoints
│   │   ├── core/            # configuración, seguridad, permisos, errores
│   │   ├── domain/          # reglas puras: conversiones y costos
│   │   ├── services/        # casos de uso (inventario, ventas, abastecimientos…)
│   │   ├── db/              # modelos SQLAlchemy y sesión
│   │   ├── schemas/         # contratos Pydantic
│   │   ├── cli/             # instalación, datos de ejemplo, limpieza
│   │   └── tests/           # pytest
│   ├── alembic/             # migraciones versionadas
│   └── pyproject.toml
├── frontend/                # React + TypeScript + Vite + Tailwind
├── docs/                    # requisitos, arquitectura, manuales, pruebas
├── scripts/                 # instalar, iniciar, respaldo, restaurar
├── compose.yaml             # PostgreSQL + API (y base de pruebas en tmpfs)
└── .env.example
```

---

## Puesta en marcha (desarrollo)

> **¿Va a instalarlo en otro ordenador?** Vea
> [`docs/manuales/instalacion-windows.md`](docs/manuales/instalacion-windows.md): el
> instalador deja el sistema listo, con **arranque automático al encender el equipo**.
>
> ```powershell
> git clone https://github.com/RoadGold/siv-almacen-vivo.git C:\SIV\siv-almacen-vivo
> cd C:\SIV\siv-almacen-vivo
> powershell -ExecutionPolicy Bypass -File scripts\instalar\instalar-windows.ps1
> ```

### Requisitos

- Python 3.11+
- Node.js 18+
- Docker Desktop (solo para PostgreSQL en desarrollo)

### 1. Configurar el entorno

```powershell
Copy-Item .env.example .env
```

Ajuste `SECRET_KEY` y las credenciales de la base de datos.

### 2. Levantar todo

```powershell
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-local.ps1 -ConFrontend
```

El script levanta PostgreSQL, aplica las migraciones, arranca la API en
`http://127.0.0.1:8000` y el frontend de desarrollo en `http://127.0.0.1:5173`.

### 3. Instalación inicial del sistema

```powershell
& ".\backend\.venv\Scripts\python.exe" "scripts\instalar\instalar.py" --usuario admin --password "mi-clave-segura"
& ".\backend\.venv\Scripts\python.exe" "scripts\instalar\cargar_ejemplos.py"   # datos ficticios opcionales
```

Crea el usuario administrador, el almacén, las unidades de medida y las categorías básicas.

### 4. Entrar

- Frontend: <http://127.0.0.1:5173> (desarrollo) o <http://127.0.0.1:8000> (build)
- Documentación de la API: <http://127.0.0.1:8000/api/docs>

---

## Pruebas

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest app/tests -q
```

La base de pruebas vive en memoria (`tmpfs`) y se crea sola:

```powershell
docker compose --profile test up -d db-test
```

Cobertura actual: **380 pruebas** de backend (pytest) y **121** de frontend (Vitest), que incluyen
conversiones exactas (caja × 24, saco de 50 kg, venta fraccionada de 0,750 kg), rechazo de
fracciones en productos indivisibles, stock insuficiente, idempotencia, concurrencia sobre la
última unidad, atomicidad de la transacción, reversión por anulación, snapshots históricos,
**inventario por lotes (13 escenarios: lote inicial, ingreso que no toca el anterior, venta de
lote antiguo, venta de lote nuevo, venta combinada, stock insuficiente por lote, ajuste sobre un
lote, cambio de precio por lote, anulación con dos lotes, concurrencia, productos sin lotes,
código de barras y conciliación de existencias)**, **venta de medios sacos (−1/2 saco y luego
−1 saco) y la regla «1/2 saco» del inventario de la tienda**, **costo de transporte por línea de
recepción**, precios variables y su límite de descuento, impresión del ticket y su falla sin
pérdida de la venta, permisos por rol, importación de Excel, reportes, **contraste WCAG AA de
las paletas clara y oscura**, **validaciones de los puntos de entrada (deuda por cobrar, forma
de pago cerrada, limpieza de campos al editar, RUC y correo con formato, configuración del
negocio e importación que respeta los schemas)** y el **contrato de validaciones entre el
backend y el cliente**.

### Validaciones: el backend manda, el cliente avisa

Las reglas de cada dato viven en los schemas del backend (`backend/app/schemas/`), que es la
única autoridad. El cliente aplica la misma regla para avisar antes de enviar, sin una ida y
vuelta al servidor.

Para que las dos capas no se separen, el backend **extrae** sus reglas de los schemas y las
publica en `frontend/src/shared/contrato/reglas.json`:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.core.contrato_cli --escribir
```

Si se cambia una regla en el backend y no se regenera ese archivo, la prueba
`test_contrato_validaciones.py` falla. El cliente lee el contrato con
`@/shared/contrato/reglas` y lo usa en lugar de escribir las reglas a mano.

Recorrido de aceptación contra el sistema en marcha:

```powershell
& ".\backend\.venv\Scripts\python.exe" "scripts\pruebas\recorrido_aceptacion.py" --usuario admin --password "mi-clave"
```

Conjunto de datos ficticio para pruebas de rendimiento (10 000 productos · 500 proveedores ·
100 000 ventas): `backend\.venv\Scripts\python.exe -m app.cli.datos_carga`.

### Catálogo consolidado de la tienda

El catálogo que maneja la tienda (`datos\catalogo\Catalogo_SIV_consolidado.md`) se carga con
un comando:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado --simular   # ver qué se cargaría
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado             # cargarlo
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado --sin-stock  # catálogo SIN existencias
```

Qué hace:

- Crea los **15 proveedores** (la columna «Marca» del archivo son los proveedores que
  suministran cada producto; los que no tienen ninguno se asignan al proveedor
  **«Por asignar»**), las **5 categorías** y las marcas.
- Carga los **150 productos** con **una presentación de venta cada uno** (el empaque:
  «saco 40 kg», «sobre 100 gr», «bolsa 1 kg»…). Si la presentación viene en blanco, se
  deduce del nombre del producto («X 40 KG» → «saco 40 kg»).
- El stock se lleva en **unidades** (`UND`): una presentación es una unidad del producto.
- Aplica la **regla «1/2 saco»**: si la columna «¿Admite fracción?» dice «sí», el producto
  admite venta de medios sacos (0,5 saco descuenta **0,5**); si dice «no» —o si está en
  blanco— **solo se vende entero**.
- Registra el conteo inicial como **lotes de inventario inicial** (`INVENTARIO_INICIAL`).
  Con `--sin-stock` no los crea: **las existencias quedan en cero** (es lo que se usa en
  la instalación de producción, donde el stock se carga con el conteo físico).
- El **código de cada producto se deriva de su nombre** (`VMP-POLLOS-CRECIMIENTO-X-40-KG`)
  y queda en `datos\catalogo\codigos.csv` la tabla con el código anterior del archivo.
- Al final **concilia** el catálogo con la hoja de control del archivo y avisa si algún
  producto no cuadra.

Es **idempotente**: se puede volver a ejecutar sin duplicar nada. Los productos que ya no
están en el catálogo se **desactivan**, no se borran.

Los **precios de venta** los carga la persona usuaria desde **Gestionar productos → Exportar
catálogo** (sale un Excel con las 150 filas), edita los precios y lo vuelve a importar.

### Actualizar una instalación que ya existe

Si el equipo ya tiene el sistema instalado (con su base de datos), siga la guía
**[docs/manuales/actualizar-produccion.md](docs/manuales/actualizar-produccion.md)**: bajar
los cambios, recompilar la interfaz y actualizar el catálogo según si hay ventas que
conservar.

### Comprobar la regla de medio saco

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.verificar_medio_saco
```

Comprueba, sobre la base de trabajo, que un producto con «1/2 saco = sí» acepta vender 0,5
y descuenta 0,5, y que uno con «1/2 saco = no» rechaza la venta fraccionada.

### Empezar de cero con el catálogo

Para dejar la base como recién instalada pero **con tu catálogo** (sin ventas, sin
ingresos, sin stock y sin los datos de ejemplo):

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.limpiar_operacion --simular   # ver qué se borra
.\.venv\Scripts\python.exe -m app.cli.limpiar_operacion             # limpiar
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado   # recargar el catálogo
```

Qué conserva: los usuarios y sus roles, el almacén, las unidades de medida y **todo el
catálogo** (productos, presentaciones, proveedores, marcas y categorías). Qué borra: toda la
operación (ventas, ingresos, movimientos, ajustes, lotes, impresiones y auditoría).

Para dejar la base **totalmente vacía** (también sin catálogo), sin más que los usuarios,
el almacén, las unidades y la configuración del negocio:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.reiniciar_base --simular   # ver qué se borra
.\.venv\Scripts\python.exe -m app.cli.reiniciar_base             # vaciarla
```

Las secuencias se reinician, así que la primera venta es la **V-000001** y el primer
ingreso el **A-000001**.

### El esquema de la base de datos

[`docs/arquitectura/esquema-base-datos.md`](docs/arquitectura/esquema-base-datos.md) describe
**la base real**: cada tabla con sus columnas, tipos, claves, foráneas e índices, el diagrama
de relaciones y las reglas del modelo. Se genera desde la base viva, así que nunca queda
viejo:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.esquema_base_datos
```

El estado de la base también se ve desde el sistema, en **Administrar → Diagnóstico →
«Estado de la base de datos»**: qué contiene, si queda operación pendiente y si las
existencias cuadran con la suma de los lotes.

---

## Respaldo y restauración

```powershell
powershell -ExecutionPolicy Bypass -File scripts\respaldo\crear-respaldo.ps1
powershell -ExecutionPolicy Bypass -File scripts\restaurar\restaurar.ps1 -Archivo respaldos\siv-20261109-001431.dump
```

Se usa `pg_dump`/`pg_restore` (nunca una copia de los archivos de datos). Cada respaldo incluye un
archivo `.info` con fecha y versión del esquema.

---

## Documentación

| Documento | Contenido |
|---|---|
| `docs/requisitos/especificacion-funcional.md` | Glosario, reglas, historias de usuario, casos de borde |
| `docs/arquitectura/API.md` | Contrato completo de la API |
| `docs/arquitectura/decisiones.md` | Decisiones técnicas y sus motivos |
| `docs/manuales/usuario.md` | Manual corto de operación para el personal |
| `docs/manuales/guia-usuario.md` | **Guía de usuario completa**: todas las pantallas, paso a paso |
| `docs/manuales/carga-inicial-catalogo.md` | **Carga inicial del catálogo** (productos que aún no tienen proveedor) |
| `docs/manuales/instalacion-windows.md` | **Instalación en otro ordenador Windows** + arranque automático |
| `docs/manuales/prueba-impresora.md` | **Prueba física de la impresora** (CBX, ESC/POS por red o USB) |
| `docs/manuales/administrador.md` | Guía técnica: instalación, respaldo, restauración, red local, diagnóstico |
| `docs/pruebas/matriz-de-pruebas.md` | Estado de los casos T01–T20 y criterios de calidad |
| `PLAN_DESARROLLO_SIV_ALMACEN_VIVO.md` | Plan maestro del proyecto |

---

## Notas de operación

- El servidor escucha solo en `127.0.0.1`. Para varias computadoras en red local, revise la sección
  13.2 del plan antes de habilitar el acceso por LAN.
- Los comprobantes generados en V1 son **internos** y no sustituyen los comprobantes tributarios
  exigibles.
- Para la puesta en producción se recomienda PostgreSQL nativo en el equipo del negocio (ver
  AD-13 en `docs/arquitectura/decisiones.md`).
