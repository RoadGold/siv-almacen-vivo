# AGENTS.md · Molinera Sequeiros

Sistema local (Windows) de inventario, proveedores, abastecimiento y ventas.
Backend FastAPI + PostgreSQL; frontend React + Vite + Tailwind servido por el propio backend.
La interfaz usa la identidad de **Molinera Sequeiros** (verde `#0E5A38`, maíz `#F0B206`).

## Comandos

Los comandos del backend usan `backend\.venv\Scripts\python.exe` y deben correrse
**desde la carpeta `backend/`**: ahí están `alembic.ini` y `pyproject.toml`, que
Alembic y pytest leen de esa carpeta.

```powershell
# Pruebas backend (base de pruebas en memoria tmpfs, puerto 5433)
docker compose --profile test up -d db-test
cd backend
.\.venv\Scripts\python.exe -m pytest app/tests -q
.\.venv\Scripts\python.exe -m pytest app/tests/test_lotes.py -q           # un archivo
.\.venv\Scripts\python.exe -m pytest app/tests/test_lotes.py::test_14 -q  # una prueba

# Frontend
cd frontend
npm test              # vitest
npm run typecheck     # tsc -b --force
npm run build         # genera frontend/dist (lo sirve el backend)
npm run generar:marca # regenera los WebP de marca desde frontend/marca/originales/

# Migraciones (desde backend/)
.\.venv\Scripts\python.exe -m alembic upgrade head

# Desarrollo: API en 8000 + Vite en 5173
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-local.ps1 -ConFrontend

# Producción local: base + migraciones + API (sirve frontend/dist)
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-windows.ps1 -AbrirNavegador
powershell -ExecutionPolicy Bypass -File scripts\iniciar\iniciar-windows.ps1 -Detener
```

## Fallos que un agente no anticiparía

1. **El contrato de validaciones es un archivo generado.** Si cambias un schema
   Pydantic del backend, hay que regenerar
   `frontend/src/shared/contrato/reglas.json`:
   `.\.venv\Scripts\python.exe -m app.core.contrato_cli --escribir` (desde `backend/`).
   Si no, falla `test_contrato_validaciones.py`.
2. **La codificación está vigilada.** `test_codificacion.py` exige UTF-8 **sin BOM**
   en `.py/.ts/.tsx/.md/.json/.css/.html` y **con BOM** en los `.ps1`. Al crear un
   script de PowerShell, añade el BOM (sin él, Windows 5.1 muestra los acentos rotos).
3. **Ruff está configurado pero el código no lo cumple** (cientos de avisos) y la CI
   no lo ejecuta. No corras `ruff check --fix`: genera un diff enorme. Sigue el estilo
   del archivo que estás tocando (línea de 100 caracteres).
4. **El dinero nunca es `float`.** En el backend todo es `NUMERIC` y se redondea en el
   servidor (2 decimales dinero, 4 cantidades, 6 costos unitarios). En el frontend la
   clase `Decimal` (`frontend/src/shared/format/decimal.ts`, bigint) es la única forma
   de sumar importes: nunca `parseFloat` ni aritmética con `number`.
5. **El enrutado usa `HashRouter`** (`frontend/src/main.tsx`): las rutas son
   `/#/vender`. El backend sí tiene una ruta comodín que serviría para `BrowserRouter`,
   pero cambiar el router implica cambiar las dos cosas.
6. **La base de datos se carga con el catálogo consolidado.** El archivo fuente es
   `datos/catalogo/Catalogo_SIV_consolidado.md` y se carga con
   `python -m app.cli.cargar_catalogo_consolidado` (idempotente, con `--simular`).
   Con `--sin-stock` entra el catálogo **sin existencias** (lo que usa el instalador de
   producción). Los **precios de venta** se cargan exportando el catálogo a Excel
   (`GET /catalogo/exportar`), editando la hoja y volviéndola a importar.
7. **Cuidado con los comandos que vacían la base.** `limpiar_operacion` conserva el
   catálogo; `reiniciar_base` lo borra todo; `limpiar_desarrollo` trunca absolutamente
   todo. Los dos primeros aceptan `--simular`: úsalo primero y haz un respaldo.

## Modelo de inventario (lo que no se deduce de los nombres)

- **El lote es la fuente de verdad.** Cada línea de un ingreso crea un
  `lotes_inventario` con su stock, su costo y su precio de venta. `existencias` es la
  caché consolidada y `movimientos_inventario` el kardex.
- **El precio de venta sale del lote**, no de la presentación: un mismo producto
  puede tener lotes a precios distintos (temporadas). Las ventas llevan `lote_id`.
- **Una línea de ingreso = un lote.** Nunca fusiones dos líneas del mismo producto y
  presentación en la pantalla de recepción: el usuario puede querer dos lotes.
- **El transporte se ingresa por unidad** (`costo_transporte_unitario`, por saco); la
  base guarda el total de la línea y el costo del lote ya lo incluye.
- **La unidad base es la UND**: una presentación (un saco, una bolsa) es **una unidad**.
  Vender medio saco descuenta **0,5** del stock; la regla «1/2 saco» sale de la columna
  «¿Admite fracción?» del catálogo (en blanco = no).
- **Cada lote recuerda a su proveedor** (`lotes_inventario.proveedor_id`): es lo que
  permite atribuir la venta a un proveedor en el histórico de ganancias.

## Marca (Molinera Sequeiros)

- Los originales (PNG de 3 MB) están en `frontend/marca/originales/`; los WebP que
  usa la interfaz, en `frontend/public/marca/`. Se regeneran con
  `npm run generar:marca` (script `frontend/scripts/generar-marca.mjs`, usa `sharp`).
  **Los WebP están versionados**: hay que subirlos al repo cuando cambian.
- El **mismo script** deja los logotipos del ticket ya convertidos en mapa de bits
  (`backend/app/assets/logo-*.bin`): una impresora térmica solo imprime 1 bit por punto
  (comando ESC/POS `GS v 0`), así que el logo no se puede mandar como imagen. El backend
  lo centra en el papel (`columnas × 12` puntos).
- Cada recurso tiene su versión clara y oscura; el archivo se elige con
  `useTema()` (`frontend/src/shared/marca/recursos.ts`), que ya resuelve
  «Según el sistema». No construyas `<picture media="(prefers-color-scheme)">`:
  no respeta el tema elegido a mano.
- El ticket impreso (`backend/app/services/tickets.py`) sigue la plantilla de una boleta:
  logotipo, datos del negocio, tabla de items, totales, importe en letras
  (`app/domain/importe_letras.py`), forma de pago y QR. **El IGV y el bloque de
  representación de SUNAT están apagados por defecto** (el primero porque el precio ya lo
  incluye; el segundo porque es una afirmación legal y el sistema no emite comprobantes
  electrónicos).
- La cabecera mide el hueco libre con un `ResizeObserver` y solo muestra el
  horizontal si cabe (`cabeHorizontal` en `recursos.ts`); si no, muestra el sello
  con el nombre. La altura de la fila es fija en los dos casos: no debe cambiar.
- **Todo el color sale de `tokens.css`.** No escribas hex sueltos en los
  componentes. El botón de acento usa `--sobre-accent` (el maíz es claro: el
  texto del tema oscuro no se lee encima).

## Dónde tocar cada cosa

| Necesidad | Fichero |
|---|---|
| Reglas de validación de la API | `backend/app/schemas/` (Pydantic; es la autoridad) |
| Lógica de negocio | `backend/app/services/` (ventas, lotes, abastecimiento, reportes) |
| Endpoints | `backend/app/api/v1/routers/` |
| Modelo de datos | `backend/app/db/models.py` + una migración en `backend/alembic/versions/` |
| Reglas puras (conversiones, precios, costo) | `backend/app/domain/` |
| Pantallas | `frontend/src/features/` (vender, recibir, explorar, analizar, …) |
| Formato de números y textos | `frontend/src/shared/format/` |
| Colores y componentes | `frontend/src/design-system/` (`tokens.css` es la fuente) |
| Logotipo y recursos de marca | `frontend/src/shared/marca/` + `frontend/scripts/generar-marca.mjs` |
| Carga de catálogo e inventario | `backend/app/cli/cargar_catalogo_consolidado.py` (+ `datos/catalogo/`) |

El backend sirve `frontend/dist`: **después de tocar el frontend hay que compilar**
(`npm run build`) o el navegador seguirá viendo la versión anterior.

## Migraciones

- La cabeza actual es `b8c4d2f71a35`; una migración nueva encadena desde ahí.
- `alembic/env.py` toma la URL de `settings.database_url`, así que hace falta el `.env`.
- Tras una migración que cambie el esquema, regenera el documento del esquema:
  `.\.venv\Scripts\python.exe -m app.cli.esquema_base_datos` (escribe
  `docs/arquitectura/esquema-base-datos.md`).

## Configuración

- El `.env` se busca en `backend/.env` y en la raíz del repo, y **gana el de la
  raíz** (`env_file=(BACKEND_DIR/".env", ROOT_DIR/".env")`: pydantic-settings da
  prioridad al último). Está en `.gitignore`: **nunca se sube**. `SECRET_KEY` y la
  clave de PostgreSQL deben cambiarse para una instalación real.
- Sin `frontend/.env` el cliente usa `http://127.0.0.1:8000/api/v1`; se cambia con
  `VITE_API_URL`.

## Conventions

- El código, los mensajes y los comentarios van **en español** (identificadores
  incluidos). Los términos de negocio también: *lote*, *existencia*, *abastecimiento*,
  *movimiento*.
- Los errores de la API son `{ "error": { codigo, mensaje, detalle } }`; el cliente los
  normaliza en `ErrorApi`.
- Los permisos se declaran por rol y **se validan en el servidor**
  (`app/api/deps.py::requiere_permiso`); ocultar un botón no es seguridad.
- Nada se borra: productos, proveedores y categorías se desactivan; las operaciones se
  anulan con contramovimientos.
- Rama de trabajo: `main`, con push directo. La CI (`.github/workflows/ci.yml`) corre
  pytest y vitest + build en cada push; commits en español describiendo el cambio.
- Antes de dar por terminado: `pytest app/tests -q`, `npm test`, `npm run build`.

## Documentación

- `README.md`: estado del proyecto y comandos.
- `docs/manuales/instalacion-windows.md`: instalación en otro equipo y arranque automático.
- `docs/manuales/guia-usuario.md`: las pantallas, paso a paso.
- `docs/manuales/administrador.md`: operación, respaldos y limpieza de la base.
- `docs/arquitectura/API.md`: el contrato de la API.
- `docs/arquitectura/esquema-base-datos.md`: el esquema (generado desde la base).
