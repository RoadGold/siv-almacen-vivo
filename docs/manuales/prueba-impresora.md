# Prueba física de la impresora de tickets · Molinera Sequeiros

> Procedimiento para conectar y verificar una **impresora térmica ESC/POS de 80 mm**
> (CBX POS-89E / POS-88E) con el sistema, **por red o por USB**. Está pensado para hacerse
> **junto a la impresora**, en la computadora donde se va a instalar el sistema.

---

## 1. Qué se necesita

| Elemento | Detalle |
|---|---|
| Impresora | Encendida y conectada a la **misma red** que la computadora (Ethernet) **o por USB** a la computadora que ejecuta el backend. |
| Dirección IP | Solo en modo red: la de la impresora en la red local (por ejemplo `192.168.1.50`). |
| Puerto | Solo en modo red: el de impresión en crudo, normalmente **9100** (algunas clones usan 9200). |
| Computadora | La que alojará el sistema SIV. El modo USB solo funciona si el servidor corre en **Windows**. |

> La impresora **no** necesita internet ni estar en la misma subnet si el equipo tiene ruta
> hacia ella; lo normal es que estén en la misma red.

## 2. Obtener la dirección IP de la impresora

1. Con la impresora apagada, enciéndala manteniendo pulsado el botón **FEED** (o **MENU**): sale
   una hoja de configuración con la dirección IP.
2. Si la impresora tiene panel web, ábrela en el navegador: `http://<IP-de-la-impresora>`.
   Ahí se ve y se cambia la IP y el puerto de impresión.

Anote la IP y el puerto.

## 3. Probar la conexión

### 3.1 Sin tocar la impresora

La comprobación **no imprime nada**: solo abre y cierra la conexión con el
puerto de impresión. Puede hacerse de dos formas:

| Desde | Cómo | Qué muestra |
|---|---|---|
| El sistema | **Administrar → Impresora → «Comprobar conexión (sin imprimir)»** | Si el puerto responde, en cuántos milisegundos y, si no responde, el motivo (timeout, conexión rechazada, sin ruta) |
| La consola | `Test-NetConnection 192.168.1.50 -Port 9100` | Si el puerto está abierto |

> **¿Se pueden ver las especificaciones de la impresora sin tocarla?**
> La impresora ESC/POS por red **no informa de su modelo, su ancho ni su
> resolución**: no existe un comando estándar para preguntárselo. Por eso el
> sistema separa dos cosas:
>
> - **Estado en vivo** — lo que sí se puede saber sin gastar papel: si el
>   puerto responde, cuánto tarda y si el equipo contesta a la consulta de
>   estado (`ESC i`), que informa de papel, tapa o atasco. Es opcional y
>   algunos equipos no la soportan.
> - **Especificaciones declaradas** — modelo, ancho (58/80 mm) y resolución
>   (180/203 dpi), que **se anotan a mano** en
>   **Administrar → Configuración → Impresora de tickets**, porque el equipo no
>   las informa.
>
> La única acción que **sí consume papel** es «Imprimir ticket de prueba».

### 3.2 Enviar un ticket de prueba (esto sí usa papel)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\pruebas\probar-impresora.ps1 -Ip 192.168.1.50 -Puerto 9100
```

El script hace tres cosas:

1. Comprueba el puerto.
2. Envía un ticket con acentos, un código QR y corte de papel.
3. Explica qué revisar y qué valores copiar al `.env`.

### Si los acentos salen mal

Cambie la tabla de caracteres y repita:

```powershell
... -PaginaCodigo 0      # PC437 (sin acentos completos)
... -PaginaCodigo 2      # PC850 ( habitual en estas impresoras)
... -PaginaCodigo 16     # WPC1252
... -PaginaCodigo 19     # PC858
```

### Si no sale el código QR

Algunas clones no admiten QR. Repita con `-SinQR` y desactive `IMPRESORA_QR=false` en el `.env`.

### Si no corta el papel

Repita con `-SinCorte` y desactive `IMPRESORA_CORTAR=false`. El ticket se imprimirá íntegro y
habrá que desprenderlo a mano.

### 3.3 Impresora conectada por USB (solo Windows)

El sistema también puede imprimir por USB, pero **desde el backend**, no desde el navegador:

1. Instale el driver en Windows y compruebe que la cola aparece en **Configuración →
   Bluetooth y dispositivos → Impresoras y escáneres**. Para la CBX POS-89E el paquete
   oficial es `DRIVER_POS89E_CBX.rar` (contiene `SP-DRV2148Win.exe`, serie de 80 mm).
2. Anote el **nombre exacto** de la cola (por ejemplo `CBX POS-89E`).
3. En el `.env`:
   ```ini
   IMPRESORA_ACTIVA=true
   IMPRESORA_MODO=usb
   IMPRESORA_NOMBRE=CBX POS-89E
   IMPRESORA_COLUMNAS=48
   ```
4. Reinicie la API y abra **Administrar → Impresora**: debe aparecer «Activada»,
   «Conectada» y `USB · CBX POS-89E`.
5. Pulse **Imprimir ticket de prueba**.

> La comprobación USB solo abre y cierra la cola de Windows: **no gasta papel**. La consulta
> de estado en vivo (`ESC i`) **no está disponible por USB**, porque el puerto de Windows no
> devuelve la respuesta del equipo; no afecta a la impresión.
>
> Si el servidor no corre en Windows, use el modo red (`IMPRESORA_MODO=red`).

## 5. Dejar la impresora configurada en el sistema

Copie al archivo `.env` de la raíz del repositorio los valores que funcionaron (si existe
también `backend\.env`, gana el de la raíz). Elija **un** modo:

```ini
# --- Modo red: la impresora tiene IP y puede imprimir cualquier equipo ---
IMPRESORA_ACTIVA=true
IMPRESORA_MODO=red
IMPRESORA_HOST=192.168.1.50
IMPRESORA_PUERTO=9100

# --- Modo USB: la impresora cuelga de esta computadora (solo Windows) ---
# IMPRESORA_MODO=usb
# IMPRESORA_NOMBRE=CBX POS-89E

IMPRESORA_COLUMNAS=48      # 80 mm; use 32 si el papel es de 58 mm
IMPRESORA_CORTAR=true
IMPRESORA_QR=true
IMPRESORA_PAGINA_CODIGO=2
IMPRESORA_TIEMPO_LIMITE=8
```

Después:

1. Reinicie la API.
2. Entre en **Administrar → Impresora**: debe aparecer «Activada» y «Conectada».
3. Anote las **especificaciones** en **Administrar → Configuración → Impresora de
   tickets** (modelo, ancho y resolución): el equipo no las informa y el
   sistema las muestra junto al estado en vivo.
4. Pulse **Imprimir ticket de prueba**: es la prueba definitiva (usa el mismo código que la caja).

## 6. Probar la caja completa

1. Ingrese al sistema como vendedor.
2. En **VENDER**, agregue un producto y confirme la venta con **Imprimir ticket** marcado.
3. Compruebe que sale el papel con los datos del negocio, las líneas, el total y el QR.
4. En **Ventas → Historial**, compruebe que la venta aparece con la etiqueta «Impreso».
5. Pruebe **Reimprimir**: debe salir un segundo papel.

## 7. Probar los fallos (importante)

| Prueba | Resultado esperado |
|---|---|
| Apagar la impresora y cobrar | La venta **se registra**; aparece «Venta registrada, pero el ticket no salió» con botón **Reintentar**. |
| Dejar la impresora sin papel | Igual que arriba: el stock baja, el ticket queda pendiente. |
| Volver a encender la impresora | «Reintentar impresión» imprime el ticket y la venta queda como «Impreso». |
| Cobrar y después anular | El stock vuelve a entrar y el historial marca la venta como anulada. |

> La regla de oro: **una venta nunca se pierde porque la impresora falle**. El papel se puede
> reimprimir; la mercadería ya salió.

## 8. Lista de verificación final

- [ ] (Red) La impresora tiene IP fija y responde al puerto de impresión.
- [ ] (USB) La cola de Windows existe y se llama igual que `IMPRESORA_NOMBRE`.
- [ ] El ticket sale con acentos correctos.
- [ ] El QR se imprime (o se desactivó en la configuración).
- [ ] El corte automático funciona (o se desactivó).
- [ ] En el sistema aparece «Activada · Conectada».
- [ ] El ticket de prueba del sistema sale correctamente.
- [ ] La venta de prueba imprime el ticket y el historial la marca como «Impreso».
- [ ] La reimpresión funciona.
- [ ] La venta con la impresora apagada se conserva y se puede reintentar.

---

## Nota sobre el valor legal del ticket

La CBX-POS88E **no es una impresora fiscal homologada**: el papel que sale es el **ticket interno**
del sistema. Sirve para el control del día y para el cliente, pero **no sustituye a los
comprobantes electrónicos exigibles por SUNAT**. Si el negocio necesita comprobantes válidos,
eso requiere una impresora fiscal homologada (o facturación electrónica) y es un alcance aparte.
