# Actualizar el sistema y la base de datos

Guía paso a paso para **actualizar una instalación que ya existe** (por ejemplo, el
equipo de producción) a la versión actual del repositorio.

> **Antes de empezar:** la actualización no borra nada por sorpresa, pero sí cambia el
> catálogo: la versión anterior usaba el catálogo de balanceados (productos con códigos
> `INV-003`, `VP-052-P`…) y ahora se usa el **catálogo consolidado** (150 productos con el
> código derivado del nombre, `VMP-POLLOS-CRECIMIENTO-X-40-KG`). El capítulo
> [Qué pasa con la base de datos](#qué-pasa-con-la-base-de-datos) explica las dos formas de
> actualizar los datos y cuál conviene en cada caso.

---

## 1. Qué hay que saber antes

| | Antes | Ahora |
|---|---|---|
| Catálogo | Balanceados (161) + inventario de la tienda | **Catálogo consolidado** (`datos/catalogo/Catalogo_SIV_consolidado.md`) |
| Productos | 309 en total, con códigos internos | **150**, con el código derivado del nombre |
| Unidad base | Gramos (1 saco = 40 000 g) | **Unidades** (1 saco = 1 UND) |
| Medio saco | Descontaba 1 del stock | **Descuenta 0,5** |
| Interfaz | «SIV · Almacén Vivo» | **Molinera Sequeiros** (paleta y logotipo nuevos) |
| Precios de venta | Los traía el catálogo | **Hay que cargarlos** (hoja de cálculo) |

Lo bueno: **no cambia el esquema de la base de datos**. No hay migraciones pendientes, así
que la actualización no toca las tablas: solo la versión del programa y los datos del
catálogo.

---

## 2. Actualizar el programa

Todo se hace en la carpeta del proyecto, con **PowerShell como administrador** si la API
estuviera instalada como servicio o con inicio automático.

### 2.1 Detener la API

```powershell
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-windows.ps1 -Detener
```

### 2.2 Bajar los cambios

```powershell
git pull origin main
git log --oneline -1        # para ver qué versión se quedó
```

### 2.3 Actualizar el frontend

```powershell
cd frontend
npm install
npm run build
cd ..
```

`npm run build` deja la interfaz nueva en `frontend\dist`, que es lo que sirve el backend.

### 2.4 Actualizar el backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m alembic upgrade head
cd ..
```

`alembic upgrade head` no hará nada si ya está todo al día (no hay migraciones nuevas), pero
conviene ejecutarlo por si acaso.

### 2.5 Revisar la impresora

Si la impresora va **por USB**, compruebe que Windows la tiene en cola y que el nombre
coincide con `IMPRESORA_NOMBRE` del `.env` (Configuración → Impresoras y escáneres). Si
va **por red**, compruebe que la computadora llega a `IMPRESORA_HOST:IMPRESORA_PUERTO`.

```powershell
Test-NetConnection 192.168.1.114 -Port 9100
```

El `.env` **no se toca** al actualizar: el instalador solo lo escribe cuando no existe.
Si la impresora cambió de sitio, edítelo a mano en el `.env` de la raíz y reinicie la API.

### 2.6 Volver a levantar la API

```powershell
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-windows.ps1
```

Compruebe que responde: <http://127.0.0.1:8000/api/salud> debe devolver `"estado":"ok"`.

---

## 3. Actualizar la base de datos

**Haga un respaldo antes de tocar nada:**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\respaldo\crear-respaldo.ps1
```

El archivo queda en `respaldos\siv-<fecha>.dump`. Para deshacer la actualización, ese
archivo es la vuelta atrás.

### Qué pasa con la base de datos

El catálogo nuevo se carga con:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado
```

El cargador **no borra** los productos que ya estaban: los **desactiva** (siguen en la base,
con su historial, pero no se venden). Por eso hay dos caminos:

### Opción A · Empezar de cero (recomendada si la instalación no tiene datos que salvar)

Deja la base como recién instalada, con el catálogo nuevo y **las existencias en cero**:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.reiniciar_base --simular   # ver qué borra
.\.venv\Scripts\python.exe -m app.cli.reiniciar_base
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado --sin-stock
cd ..
```

Qué conserva: los **usuarios y sus roles**, el **almacén**, las **unidades de medida** y la
**configuración** del negocio. Qué borra: los productos antiguos, las ventas, los ingresos,
los lotes, los movimientos y la auditoría.

El resultado: **150 productos, 150 presentaciones de venta, 0 existencias**.

### Opción B · Conservar la operación (si ya hay ventas o ingresos que no se pueden perder)

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli.limpiar_operacion --simular   # ver qué borra
.\.venv\Scripts\python.exe -m app.cli.limpiar_operacion
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado
cd ..
```

Qué conserva: **todo el catálogo** (los productos antiguos, que quedan desactivados) y los
usuarios, el almacén, las unidades y la configuración. Qué borra: ventas, ingresos, lotes,
movimientos, ajustes, impresiones y auditoría.

El resultado: 150 productos **activos** con el catálogo nuevo, más los antiguos
desactivados (se ven en «Gestionar productos» filtrando por *Inactivo*).

> **Atención:** en la opción B el catálogo nuevo se crea con los **códigos derivados del
> nombre**, que no coinciden con los antiguos (`INV-003` → `VMP-POLLOS-CRECIMIENTO-PREMIUN-X-40-KG`).
> Los productos antiguos desactivados se quedan con su código viejo. Si quiere empezar
> limpio, use la **opción A**.

### Opción C · Dejar el catálogo viejo tal cual

Si todavía no quiere tocar los datos, basta con **no ejecutar ninguno** de los dos
comandos anteriores: la actualización del programa no borra nada. Podrá cargar el catálogo
nuevo más adelante.

---

## 4. Cargar los precios de venta

El catálogo consolidado **no trae precios de venta** (la columna viene vacía): hay que
cargarlos. La forma rápida es una hoja de cálculo:

1. En **Gestionar productos**, pulse **«Exportar catálogo»**. Se descarga `catalogo-siv.xlsx`
   con las 150 filas y los datos actuales.
2. Abra el archivo y rellene la columna **«Precio de venta»** (y, si lo conoce, la de
   **«Costo de referencia»**).
3. Vuelva a **«Importar desde Excel»**, elija el archivo y revise la vista previa.
4. **Confirme**: el importador actualiza el precio de las 150 presentaciones.

El archivo exportado tiene las mismas columnas que la plantilla, así que también se puede
usar como **hoja de conteo físico** (véase el capítulo siguiente).

---

## 5. Cargar el conteo físico (cuando se haga)

El sistema arranca con **las existencias en cero** (opción A) porque el conteo se hace
cuando la tienda ya está en marcha.

1. Rellene la columna **«Stock inicial»** de la hoja `catalogo-siv.xlsx` con la cantidad
   contada de cada producto, **en unidades** (la unidad base: un saco = 1).
2. Importe el archivo con **«Aplicar también el stock inicial»** marcado.

El stock entra como **saldo inicial**: es una carga de inventario, **no** una compra (no
genera deuda con el proveedor ni aparece en las cuentas de compra).

También se puede cargar el saldo de un producto suelto desde
**Explorar → Ficha viva → Cargar saldo inicial**.

---

## 6. Comprobaciones

| Qué | Dónde | Lo normal |
|---|---|---|
| La API responde | `http://127.0.0.1:8000/api/salud` | `"estado":"ok"` |
| Qué hay en la base | **Administrar → Diagnóstico → Estado de la base** | 150 productos, 0 existencias |
| El catálogo | **Gestionar productos** | 150 registros, todos con su presentación |
| Los precios | **Gestionar productos → Editar** | El precio de cada presentación |
| La regla de medio saco | `cd backend` → `.\.venv\Scripts\python.exe -m app.cli.verificar_medio_saco` | «medio saco ACEPTADO» |

---

## 7. Si algo sale mal

**Volver a la versión anterior del programa:**

```powershell
git log --oneline -3          # ver los commits
git checkout <commit-anterior>
cd frontend
npm install
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-windows.ps1
```

**Volver a la base de datos anterior** (borra todo lo hecho después del respaldo):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\restaurar\restaurar.ps1 -Archivo "respaldos\siv-<fecha>.dump" -ConfirmarSobreescribir
```

---

## 8. Instalación desde cero (para un equipo nuevo)

Si el equipo **no** tiene nada instalado, use el instalador, que ya deja el catálogo
cargado **sin existencias**:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\instalar\instalar-windows.ps1
```

Opciones:

| Interruptor | Qué hace |
|---|---|
| `-ConStockInicial` | Carga también el inventario inicial del archivo (150 existencias con su conteo) |
| `-SinCatalogo` | No carga el catálogo: la base queda vacía de productos |
| `-SinVerificarMedioSaco` | No ejecuta la comprobación de la regla de medio saco |

El instalador deja el stock en **cero** salvo que se pida `-ConStockInicial`.
