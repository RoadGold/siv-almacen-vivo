# Manual técnico · Molinera Sequeiros

> Guía para quien administra el equipo donde vive el sistema.

## 1. Arquitectura en una computadora

```text
Navegador (http://127.0.0.1:8000)
        │
   FastAPI + archivos estáticos del frontend  (127.0.0.1:8000)
        │
   PostgreSQL  (127.0.0.1:5432)
```

Todo escucha **solo en localhost**. Para abrirlo a la red local ver la sección 7.

## 2. Instalación en el equipo del negocio

> Para instalar en un equipo Windows nuevo, la guía completa está en
> [`instalacion-windows.md`](instalacion-windows.md). El script
> `scripts\instalar\instalar-windows.ps1` hace todo el proceso (base de datos,
> dependencias, compilación, migraciones, usuario administrador, catálogo,
> arranque automático y respaldo diario).

### Opción A · PostgreSQL nativo (recomendada en producción)

1. Instale PostgreSQL 16 desde <https://www.postgresql.org/download/windows/>.
2. Cree la base y el usuario:

```sql
CREATE USER siv WITH PASSWORD 'una-clave-fuerte';
CREATE DATABASE siv_almacen_vivo OWNER siv;
```

3. Copie `.env.example` a `.env` y ajuste `DATABASE_URL` con esos datos.
4. Instale Python 3.11+ y ejecute:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m alembic upgrade head
```

5. Instale Node 18+ y compile el frontend:

```powershell
cd frontend
npm install
npm run build
```

6. Cree el usuario administrador:

```powershell
& ".\backend\.venv\Scripts\python.exe" "scripts\instalar\instalar.py" --usuario admin --password "clave-fuerte"
```

7. Arranque del sistema: cree un acceso directo que ejecute

```
powershell.exe -ExecutionPolicy Bypass -File C:\SIV\scripts\iniciar\iniciar-local.ps1
```

### Opción B · Docker (desarrollo y evaluación)

```powershell
Copy-Item .env.example .env
docker compose up -d db
.\backend\.venv\Scripts\python.exe -m alembic upgrade head   # desde la carpeta backend
```

## 3. Operación diaria

| Acción | Comando / acceso |
|---|---|
| Iniciar todo (Windows) | `scripts\iniciar\iniciar-windows.ps1 -AbrirNavegador` |
| Iniciar todo (desarrollo, con Docker) | `scripts\iniciar\iniciar-local.ps1` |
| Detener la API | `scripts\iniciar\iniciar-windows.ps1 -Detener` |
| Arranque automático al encender | `scripts\instalar\registrar-inicio-automatico.ps1` |
| Estado del servidor | <http://127.0.0.1:8000/api/salud> |
| Documentación de la API | <http://127.0.0.1:8000/api/docs> |
| Ver registros | `backend\api.log` y `backend\api.log.err` |

## 4. Respaldo

```powershell
# Manual
powershell -ExecutionPolicy Bypass -File scripts\respaldo\crear-respaldo.ps1

# Automático (tarea programada de Windows, 22:00 por defecto)
powershell -ExecutionPolicy Bypass -File scripts\instalar\registrar-tarea-respaldo.ps1 -Hora 22
```

- Los respaldos quedan en `respaldos\` con el nombre `siv-AAAAMMDD-HHMMSS.dump` y su `.info`
  (fecha y versión del esquema).
- **Copie además una copia a un dispositivo externo.** Una copia en el mismo disco no protege de
  una falla del equipo.
- La política de borrado de respaldos antiguos no es automática: revise la carpeta mensualmente.

## 5. Restauración

```powershell
# Restaurar en una base de pruebas (no toca la de trabajo)
powershell -ExecutionPolicy Bypass -File scripts\restaurar\restaurar.ps1 -Archivo respaldos\siv-AAAAMMDD-HHMMSS.dump

# Restaurar sobre la base de trabajo (requiere confirmación explícita)
powershell -ExecutionPolicy Bypass -File scripts\restaurar\restaurar.ps1 -Archivo <archivo> -BaseDestino siv_almacen_vivo -ConfirmarSobreescribir
```

Procedimiento de emergencia si el equipo principal falla:

1. Instalar PostgreSQL en el equipo nuevo.
2. Restaurar el último respaldo verificado.
3. Ejecutar `alembic upgrade head` (si el respaldo es anterior a la última versión).
4. Reinstalar la versión vigente del sistema.
5. Reanudar la operación y **no operar sobre ventas hasta verificar el inventario**.

## 6. Actualizaciones

1. cree un respaldo **antes** de actualizar;
2. no actualice mientras haya ventas en curso;
3. `git pull` / copie la nueva versión;
4. `pip install -e backend` y `npm ci && npm run build` en `frontend`;
5. `alembic upgrade head`;
6. reinicie la API y compruebe `/api/salud`.

## 7. Varias computadoras en la red local

1. Fije una IP privada estable en el equipo servidor (por ejemplo `192.168.1.10`).
2. Escucha: cambie `--host 127.0.0.1` por `--host 0.0.0.0` **solo** en la red interna.
3. Firewall de Windows: permita el puerto 8000 **solo en redes privadas**.
4. Los clientes acceden a `http://192.168.1.10:8000` desde el navegador. **Nunca** abra el puerto
   en el router ni en Internet.
5. Los usuarios se crean desde **Administrar → Usuarios**; cada uno con su propio nombre y
   contraseña.
6. Para varios almacén o varias estaciones de venta, revise el plan (V2.0) antes de activar el
   sistema en modo multiusuario.

## 8. Diagnóstico

| Síntoma | Causa probable | Solución |
|---|---|---|
| La página no abre | La API está detenida | Ejecute `scripts\iniciar\iniciar-local.ps1` y revise `backend\api.log.err` |
| «No hay un almacén activo configurado» | No se ejecutó la instalación inicial | `scripts\instalar\instalar.py` |
| «No se pudo conectar con el servidor local» | PostgreSQL detenido o firewall | `docker compose ps` / revise el servicio de PostgreSQL |
| Error de autenticación de la base | Cambió la contraseña del usuario `siv` | Actualice `DATABASE_URL` en `.env` y reinicie |
| La pantalla va lenta | Disco lento o demasiadas operaciones abiertas | Cierre la sesión del navegador; compruebe el uso de CPU de PostgreSQL |
| Un usuario no entra | Cuenta desactivada o contraseña incorrecta | Administrar → Usuarios → activar o restablecer contraseña |

## 9. Registro y auditoría

- `backend\api.log`: registro estructurado de la API.
- Tabla `auditoria`: anulaciones, cambios de precio, altas y modificaciones críticas, con usuario,
  fecha y detalle. Se consulta desde **Administrar → Auditoría**.
- La conciliación de inventario (`/api/v1/inventario/conciliacion`) compara el kardex con las
  existencias y **reporta** diferencias sin corregirlas: es una herramienta de revisión, no un
  botón de reparación automática.
- **Administrar → Diagnóstico → «Estado de la base de datos»** muestra el estado en vivo: qué
  contiene la base, si queda operación pendiente y si las existencias cuadran con los lotes.

## 9 bis. Limpiar y reiniciar la base

```powershell
cd backend

# Vaciar la OPERACIÓN (ventas, ingresos, ajustes, movimientos, lotes, auditoría)
# y conservar TODO el catálogo.
.\.venv\Scripts\python.exe -m app.cli.limpiar_operacion --simular
.\.venv\Scripts\python.exe -m app.cli.limpiar_operacion

# Dejar la base TOTALMENTE vacía (también sin catálogo).
# Conserva usuarios, roles, almacén, unidades y la configuración del negocio.
.\.venv\Scripts\python.exe -m app.cli.reiniciar_base --simular
.\.venv\Scripts\python.exe -m app.cli.reiniciar_base

# Volver a llenarla con el catálogo consolidado
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado

# O solo el catálogo, dejando las existencias en cero (arranque en producción)
.\.venv\Scripts\python.exe -m app.cli.cargar_catalogo_consolidado --sin-stock
```

Las secuencias se reinician: la primera venta será la `V-000001` y el primer ingreso el `A-000001`.

> **Haga un respaldo antes** (`scripts\respaldo\crear-respaldo.ps1`): ninguna de estas dos
> operaciones se puede deshacer.

Para **actualizar una instalación que ya existe** (equipo de producción), siga la guía
[Actualizar el sistema y la base de datos](actualizar-produccion.md).

El **esquema** de la base está en
[`esquema-base-datos.md`](esquema-base-datos.md) y se regenera desde la base viva con
`python -m app.cli.esquema_base_datos` (por ejemplo, después de una migración).

## 10. Límites conocidos de la versión actual

- Los comprobantes son internos: no sustituyen los comprobantes tributarios exigibles.
- No se manejan lotes ni fechas de vencimiento.
- No hay transferencias entre almacenes ni órdenes de compra.
- El catálogo se importa por Excel; todavía no hay importación massive por API ni/exportación
  completa del catálogo.
