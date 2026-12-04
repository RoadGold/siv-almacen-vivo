"""Impresión de tickets en una impresora térmica ESC/POS.

La impresora se maneja desde el backend (y no desde el navegador) porque un
navegador no puede abrir sockets TCP crudos ni enviar bytes a una cola de
Windows. Hay dos modos, elegidos con `IMPRESORA_MODO`:

* **red** — socket TCP al puerto de impresión (normalmente 9100). Es el modo
  pensado para varias computadoras: el ticket sale igual aunque la venta se
  registre desde otro equipo de la red local.
* **usb** — envía los bytes en crudo (RAW) a una cola de impresión de Windows
  (`IMPRESORA_NOMBRE`). Sirve para equipos conectados por USB a la misma
  computadora que ejecuta el backend; solo funciona en Windows.

Comandos ESC/POS implementados:

===========  =====================================================
ESC @        Reiniciar la impresora
ESC t n      Elegir la tabla de caracteres (acentos y ñ)
ESC - n      Alineación (0 izquierda, 1 centro, 2 derecha)
ESC E n      Negrita
GS ! n       Tamaño del carácter (doble alto/ancho, subrayado)
ESC d n      Avanzar n líneas
GS ( k       Código QR (modelo 2)
GS V m       Corte del papel
===========  =====================================================

La tabla de caracteres y el corte dependen del firmware de cada equipo: se
ajustan desde la configuración, sin tocar el código.
"""

from __future__ import annotations

import socket
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from app.core.config import settings
from app.domain.unidades import ErrorNegocio

# --- Comandos ESC/POS -------------------------------------------------------
ESC = b"\x1b"
GS = b"\x1d"

ALINEAR_IZQUIERDA = 0
ALINEAR_CENTRO = 1
ALINEAR_DERECHA = 2

#: Puntos de un carácter con la fuente A (12 x 24). Con 48 columnas el papel
#: imprimible es de 48 x 12 = 576 puntos = 72 mm, que es lo que dice la
#: CBX-POS89E («PrintWidth 72 mm»).
PUNTOS_POR_CARACTER = 12

#: Logotipos para el ticket, en mapa de bits de 1 bit por punto. Los genera
#: `frontend/scripts/generar-marca.mjs`.
CARPETA_ASSETS = Path(__file__).resolve().parents[1] / "assets"

_logos: dict[str, bytes] = {}


@dataclass(frozen=True)
class ConfigImpresora:
    """Configuración de la impresora de tickets."""

    activa: bool = False
    modo: str = "red"  # «red» (TCP 9100) o «usb» (cola de Windows)
    host: str = "127.0.0.1"
    puerto: int = 9100
    nombre: str = ""  # cola de Windows cuando modo = «usb»
    columnas: int = 48
    cortar: bool = True
    qr: bool = True
    pagina_codigo: int = 2
    tiempo_limite: float = 8.0

    @classmethod
    def desde_configuracion(cls) -> "ConfigImpresora":
        return cls(
            activa=bool(settings.impresora_activa),
            modo=settings.impresora_modo,
            host=settings.impresora_host,
            puerto=int(settings.impresora_puerto),
            nombre=settings.impresora_nombre,
            columnas=int(settings.impresora_columnas),
            cortar=bool(settings.impresora_cortar),
            qr=bool(settings.impresora_qr),
            pagina_codigo=int(settings.impresora_pagina_codigo),
            tiempo_limite=float(settings.impresora_tiempo_limite),
        )


class ErrorImpresora(ErrorNegocio):
    """Fallo al imprimir el ticket."""

    codigo = "error_impresora"
    http_status = 503


# --- Logotipos del ticket ----------------------------------------------------
def bytes_logo(nombre: str) -> bytes:
    """El mapa de bits del logo pedido (vacío si no existe).

    El archivo trae una cabecera propia: 2 bytes con el ancho en puntos y 2 con
    el alto en líneas (little endian), y después el mapa de bits.
    """
    if not nombre:
        return b""
    if nombre not in _logos:
        archivo = CARPETA_ASSETS / f"logo-{nombre}.bin"
        try:
            _logos[nombre] = archivo.read_bytes() if archivo.exists() else b""
        except OSError:  # pragma: no cover - depende del equipo
            _logos[nombre] = b""
    return _logos[nombre]


def comando_imagen(datos: bytes, ancho_puntos: int) -> bytes:
    """Monta el comando ESC/POS «GS v 0» con la imagen centrada en el papel.

    El comando es::

        GS v 0 m xL xH yL yH [datos]

    con `m` = 0 (densidad normal), `xL`/`xH` = bytes por línea e `yL`/`yH` =
    número de líneas. Cada byte empaqueta 8 puntos horizontales, el de la
    izquierda en el bit más alto; 1 = negro.
    """
    if len(datos) < 4:
        return b""

    ancho = int.from_bytes(datos[0:2], "little")
    alto = int.from_bytes(datos[2:4], "little")
    if ancho <= 0 or alto <= 0:
        return b""

    cuerpo = datos[4:]
    bytes_por_linea = (ancho + 7) // 8
    if len(cuerpo) < bytes_por_linea * alto:
        return b""

    # Se desplaza la imagen a la derecha para que quede centrada.
    desplazamiento = max(0, (ancho_puntos - ancho) // 2)
    bytes_desplazados = bytes_por_linea + (desplazamiento + 7) // 8
    salto_bytes, salto_bits = divmod(desplazamiento, 8)

    lineas = bytearray()
    for indice in range(alto):
        origen = cuerpo[indice * bytes_por_linea : (indice + 1) * bytes_por_linea]
        destino = bytearray(bytes_desplazados)
        for posicion, byte in enumerate(origen):
            destino[salto_bytes + posicion] |= (byte << salto_bits) & 0xFF
            if salto_bits:
                destino[salto_bytes + posicion + 1] |= byte >> (8 - salto_bits)
        lineas.extend(destino)

    cabecera = bytes(
        [
            0x1D,
            0x76,
            0x30,
            0x00,  # GS v 0, modo normal
            bytes_desplazados & 0xFF,
            (bytes_desplazados >> 8) & 0xFF,
            alto & 0xFF,
            (alto >> 8) & 0xFF,
        ]
    )
    return cabecera + bytes(lineas)


# --- Construcción del ticket ------------------------------------------------
def _codificar(texto: str) -> bytes:
    """Codifica el texto con la tabla de caracteres de la impresora."""
    for codificacion in ("cp850", "cp858", "latin-1"):
        try:
            return texto.encode(codificacion, errors="replace")
        except LookupError:  # pragma: no cover - depende del sistema
            continue
    return texto.encode("latin-1", errors="replace")  # pragma: no cover


class ConstructorTicket:
    """Compone el ticket en comandos ESC/POS."""

    def __init__(self, config: ConfigImpresora | None = None) -> None:
        self.config = config or ConfigImpresora.desde_configuracion()
        self.columnas = max(16, self.config.columnas)
        self._buffer = bytearray()

    # --- Comandos base ---------------------------------------------------
    def reiniciar(self) -> "ConstructorTicket":
        self._buffer.extend(ESC + b"@")
        return self

    def tabla_caracteres(self, tabla: int | None = None) -> "ConstructorTicket":
        self._buffer.extend(ESC + b"t" + bytes([tabla or self.config.pagina_codigo]))
        return self

    def alinear(self, alineacion: int) -> "ConstructorTicket":
        self._buffer.extend(ESC + b"-" + bytes([alineacion]))
        return self

    def negrita(self, activo: bool = True) -> "ConstructorTicket":
        self._buffer.extend(ESC + b"E" + bytes([1 if activo else 0]))
        return self

    def doble(self, ancho: bool = False, alto: bool = False) -> "ConstructorTicket":
        mascara = (0x10 if ancho else 0) | (0x20 if alto else 0)
        self._buffer.extend(GS + b"!" + bytes([mascara]))
        return self

    def subrayado(self, activo: bool = True) -> "ConstructorTicket":
        mascara = 0x08 if activo else 0
        self._buffer.extend(GS + b"!" + bytes([mascara]))
        return self

    def avanzar(self, lineas: int = 1) -> "ConstructorTicket":
        self._buffer.extend(ESC + b"d" + bytes([max(0, min(255, lineas))]))
        return self

    def imagen(self, datos: bytes) -> "ConstructorTicket":
        """Imagen de mapa de bits (GS v 0).

        Los bytes vienen ya convertidos (1 bit por punto, con la cabecera del
        comando) desde `backend/app/assets/`: una impresora térmica solo sabe
        imprimir mapas de bits.
        """
        if datos:
            self._buffer.extend(datos)
        return self

    def cortar(self) -> "ConstructorTicket":
        if self.config.cortar:
            self._buffer.extend(GS + b"V" + bytes([66, 0]))
        else:
            self.avanzar(4)
        return self

    # --- Contenido -------------------------------------------------------
    def texto(self, contenido: str = "") -> "ConstructorTicket":
        self._buffer.extend(_codificar(contenido))
        return self

    def linea(self, contenido: str = "") -> "ConstructorTicket":
        return self.texto(contenido).texto("\n")

    def separador(self, caracter: str = "-") -> "ConstructorTicket":
        return self.linea(caracter * self.columnas)

    def doble_linea(self, contenido: str = "") -> "ConstructorTicket":
        """Texto en doble alto (útil para el nombre del negocio)."""
        return self.doble(alto=True).linea(contenido).doble(False)

    def centro(self, contenido: str) -> "ConstructorTicket":
        return self.alinear(ALINEAR_CENTRO).linea(contenido).alinear(ALINEAR_IZQUIERDA)

    def derecha(self, contenido: str) -> "ConstructorTicket":
        return self.alinear(ALINEAR_DERECHA).linea(contenido).alinear(ALINEAR_IZQUIERDA)

    def pares(self, izquierda: str, derecha: str) -> "ConstructorTicket":
        """Escribe «izquierda ......... derecha» en una sola línea."""
        espacio = self.columnas - len(izquierda) - len(derecha)
        if espacio < 1:
            self.linea(izquierda)
            self.linea(derecha)
            return self
        self.linea(f"{izquierda}{' ' * espacio}{derecha}")
        return self

    def codigo_qr(self, contenido: str) -> "ConstructorTicket":
        """Código QR (modelo 2)."""
        if not self.config.qr:
            return self
        datos = _codificar(contenido)
        longitud = len(datos) + 3
        prefijo = bytes([49, 65, 48])  # modelo 2
        self._buffer.extend(GS + b"( k" + bytes([longitud & 0xFF, longitud >> 8]) + prefijo)
        # Tamaño del módulo
        self._buffer.extend(
            GS + b"( k" + bytes([3, 0, 49, 67, 4])
        )
        # Corrección de errores M
        self._buffer.extend(GS + b"( k" + bytes([3, 0, 49, 69, 48]))
        # Almacenar datos
        self._buffer.extend(
            GS + b"( k"
            + bytes([longitud & 0xFF, longitud >> 8])
            + bytes([49, 80, 48])
            + datos
        )
        # Imprimir
        self._buffer.extend(GS + b"( k" + bytes([3, 0, 49, 81, 48]))
        return self

    # --- Resultado -------------------------------------------------------
    def bytes(self) -> bytes:
        return bytes(self._buffer)


# --- Envío a la impresora ---------------------------------------------------
_candado_impresion = threading.Lock()


def enviar(datos: bytes, config: ConfigImpresora | None = None) -> None:
    """Envía los bytes a la impresora. Solo un trabajo a la vez."""
    config = config or ConfigImpresora.desde_configuracion()
    if not config.activa:
        raise ErrorImpresora(
            "La impresora está desactivada. Actívela en la configuración del sistema."
        )
    with _candado_impresion:
        if config.modo == "usb":
            _enviar_usb(datos, config)
        else:
            _enviar_red(datos, config)


def _enviar_red(datos: bytes, config: ConfigImpresora) -> None:
    """Envía los bytes por el socket TCP del puerto de impresión."""
    try:
        with socket.create_connection(
            (config.host, config.puerto), timeout=config.tiempo_limite
        ) as conexion:
            conexion.settimeout(config.tiempo_limite)
            conexion.sendall(datos)
            # Algunas impresoras necesitan una pausa para vaciar el búfer.
            try:
                conexion.shutdown(socket.SHUT_WR)
            except OSError:  # pragma: no cover - depende del equipo
                pass
    except socket.timeout as error:
        raise ErrorImpresora(
            f"La impresora no respondió en {config.tiempo_limite:g} s "
            f"({config.host}:{config.puerto}).",
            detalle={"host": config.host, "puerto": config.puerto},
        ) from error
    except OSError as error:
        raise ErrorImpresora(
            f"No se pudo conectar con la impresora ({config.host}:{config.puerto}). "
            "Revise que esté encendida y en la misma red.",
            detalle={"host": config.host, "puerto": config.puerto, "error": str(error)},
        ) from error


def _cargar_winspool():
    """Carga `winspool.drv` y declara las funciones de impresión en crudo.

    Se hace en tiempo de ejecución porque el servidor también puede correr en
    Linux (CI, servidor de desarrollo), donde la impresión USB no existe.
    """
    if sys.platform != "win32":
        raise ErrorImpresora(
            "La impresión por USB solo está disponible cuando el servidor corre en "
            "Windows. En otro sistema use IMPRESORA_MODO=red."
        )
    import ctypes
    from ctypes import wintypes

    class DocInfo1(ctypes.Structure):
        _fields_ = [
            ("pDocName", wintypes.LPWSTR),
            ("pOutputFile", wintypes.LPWSTR),
            ("pDatatype", wintypes.LPWSTR),
        ]

    dll = ctypes.WinDLL("winspool.drv", use_last_error=True)
    dll.OpenPrinterW.argtypes = [
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.LPVOID,
    ]
    dll.OpenPrinterW.restype = wintypes.BOOL
    dll.ClosePrinter.argtypes = [wintypes.HANDLE]
    dll.ClosePrinter.restype = wintypes.BOOL
    dll.StartDocPrinterW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(DocInfo1),
    ]
    dll.StartDocPrinterW.restype = wintypes.DWORD
    dll.EndDocPrinter.argtypes = [wintypes.HANDLE]
    dll.EndDocPrinter.restype = wintypes.BOOL
    dll.StartPagePrinter.argtypes = [wintypes.HANDLE]
    dll.StartPagePrinter.restype = wintypes.BOOL
    dll.EndPagePrinter.argtypes = [wintypes.HANDLE]
    dll.EndPagePrinter.restype = wintypes.BOOL
    dll.WritePrinter.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    dll.WritePrinter.restype = wintypes.BOOL
    return dll, DocInfo1


def _motivo_error_windows(codigo: int, nombre: str) -> str:
    """Traduce los errores de impresión de Windows que ve el operador."""
    if codigo == 1801:
        return (
            f"No existe una impresora llamada «{nombre}». Revise IMPRESORA_NOMBRE "
            "en el .env: debe coincidir con el nombre de la cola en Windows."
        )
    if codigo == 5:
        return (
            f"Windows no dio permiso para usar la impresora «{nombre}». "
            "Ejecute el servidor con un usuario que pueda imprimir en ella."
        )
    if codigo == 1722:
        return f"El servicio de impresión de Windows no responde (impresora «{nombre}»)."
    return f"Windows devolvió el error {codigo} al imprimir en «{nombre}»."


def _enviar_usb(datos: bytes, config: ConfigImpresora) -> None:
    """Envía los bytes en crudo (RAW) a una cola de impresión de Windows."""
    if not config.nombre:
        raise ErrorImpresora(
            "Falta el nombre de la impresora USB. Anote IMPRESORA_NOMBRE en el .env "
            "con el nombre exacto de la cola de Windows."
        )
    dll, DocInfo1 = _cargar_winspool()
    import ctypes
    from ctypes import wintypes

    manejador = wintypes.HANDLE()
    if not dll.OpenPrinterW(config.nombre, ctypes.byref(manejador), None):
        codigo = ctypes.get_last_error()
        raise ErrorImpresora(
            _motivo_error_windows(codigo, config.nombre),
            detalle={"nombre": config.nombre, "error": codigo},
        )
    try:
        info = DocInfo1("Ticket SIV", None, "RAW")
        if not dll.StartDocPrinterW(manejador, 1, ctypes.byref(info)):
            codigo = ctypes.get_last_error()
            raise ErrorImpresora(
                _motivo_error_windows(codigo, config.nombre),
                detalle={"nombre": config.nombre, "error": codigo},
            )
        try:
            if not dll.StartPagePrinter(manejador):
                codigo = ctypes.get_last_error()
                raise ErrorImpresora(
                    _motivo_error_windows(codigo, config.nombre),
                    detalle={"nombre": config.nombre, "error": codigo},
                )
            try:
                buffer = ctypes.create_string_buffer(datos)
                escritos = wintypes.DWORD()
                if not dll.WritePrinter(
                    manejador,
                    ctypes.cast(buffer, wintypes.LPVOID),
                    len(datos),
                    ctypes.byref(escritos),
                ):
                    codigo = ctypes.get_last_error()
                    raise ErrorImpresora(
                        _motivo_error_windows(codigo, config.nombre),
                        detalle={"nombre": config.nombre, "error": codigo},
                    )
                if escritos.value != len(datos):
                    raise ErrorImpresora(
                        f"La impresora «{config.nombre}» recibió {escritos.value} de "
                        f"{len(datos)} bytes.",
                        detalle={"nombre": config.nombre, "escritos": escritos.value},
                    )
            finally:
                dll.EndPagePrinter(manejador)
        finally:
            dll.EndDocPrinter(manejador)
    finally:
        dll.ClosePrinter(manejador)


def comprobar(config: ConfigImpresora | None = None) -> dict:
    """Comprueba si la impresora responde, **sin imprimir nada**.

    Solo abre y cierra la conexión TCP: no envía ni un byte, así que el equipo
    no gasta papel ni queda en ningún estado raro. Devuelve el diagnóstico
    (tiempo de respuesta y motivo del fallo) para que el operador sepa qué
    revisar.
    """
    config = config or ConfigImpresora.desde_configuracion()
    if not config.activa:
        return {
            "activa": False,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "desactivada",
            "mensaje": "La impresora está desactivada.",
        }
    if config.modo == "usb":
        return _comprobar_usb(config)
    inicio = time.monotonic()
    try:
        with socket.create_connection(
            (config.host, config.puerto), timeout=config.tiempo_limite
        ):
            pasado = int((time.monotonic() - inicio) * 1000)
            return {
                "activa": True,
                "conectada": True,
                "tiempo_ms": pasado,
                "motivo": "ok",
                "mensaje": (
                    f"Impresora disponible en {config.host}:{config.puerto} "
                    f"({pasado} ms). No se ha enviado nada: no gastó papel."
                ),
            }
    except socket.timeout:
        return {
            "activa": True,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "timeout",
            "mensaje": (
                f"La impresora no respondió en {config.tiempo_limite:g} s "
                f"({config.host}:{config.puerto}). Revise que esté encendida y en la red."
            ),
        }
    except ConnectionRefusedError:
        return {
            "activa": True,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "rechazada",
            "mensaje": (
                f"El puerto {config.puerto} de {config.host} rechazó la conexión. "
                "El puerto de impresión puede ser otro (9200 en algunas clones)."
            ),
        }
    except OSError as error:
        return {
            "activa": True,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "sin_ruta",
            "mensaje": f"No se pudo conectar con {config.host}:{config.puerto}: {error}",
        }


def _comprobar_usb(config: ConfigImpresora) -> dict:
    """Comprueba que la cola de Windows exista, **sin imprimir nada**."""
    if not config.nombre:
        return {
            "activa": True,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "sin_nombre",
            "mensaje": (
                "Falta el nombre de la impresora USB. Anote IMPRESORA_NOMBRE en el "
                ".env con el nombre exacto de la cola de Windows."
            ),
        }
    inicio = time.monotonic()
    try:
        dll, _ = _cargar_winspool()
    except ErrorImpresora as error:
        return {
            "activa": True,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "sin_soporte",
            "mensaje": error.mensaje,
        }
    import ctypes
    from ctypes import wintypes

    manejador = wintypes.HANDLE()
    if not dll.OpenPrinterW(config.nombre, ctypes.byref(manejador), None):
        codigo = ctypes.get_last_error()
        return {
            "activa": True,
            "conectada": False,
            "tiempo_ms": None,
            "motivo": "sin_cola",
            "mensaje": _motivo_error_windows(codigo, config.nombre),
        }
    dll.ClosePrinter(manejador)
    pasado = int((time.monotonic() - inicio) * 1000)
    return {
        "activa": True,
        "conectada": True,
        "tiempo_ms": pasado,
        "motivo": "ok",
        "mensaje": (
            f"Impresora USB «{config.nombre}» disponible ({pasado} ms). "
            "No se ha enviado nada: no gastó papel."
        ),
    }


#: Comando ESC/POS de consulta de estado en vivo. No imprime: solo pregunta.
#: `ESC i 1` = estado de la impresora; la respuesta es de un byte.
CONSULTA_ESTADO = ESC + b"i" + b"\x01"

#: Bits del byte de estado según el estándar ESC/POS (0 = todo normal).
#: Algunas clones usan otro criterio, así que se muestra también el valor bruto.
BITS_ESTADO = (
    (0x01, "cajón abierto"),
    (0x02, "fuera de línea"),
    (0x04, "papel en movimiento"),
    (0x08, "atasco de papel"),
    (0x10, "tapa abierta"),
    (0x20, "sin papel"),
    (0x40, "papel por acabarse"),
    (0x80, "offline"),
)


def consultar_estado(config: ConfigImpresora | None = None) -> dict:
    """Pregunta al equipo su estado en vivo **sin imprimir**.

    Muchos equipos ESC/POS responden a `ESC i 1` con un byte que dice si están
    en línea, si tienen papel o si la tapa está abierta. Los que no lo soportan
    simplemente no contestan: en ese caso se avisa, sin que sea un error.
    """
    config = config or ConfigImpresora.desde_configuracion()
    if not config.activa:
        return {"respondio": False, "byte": None, "mensaje": "La impresora está desactivada."}
    if config.modo == "usb":
        return {
            "respondio": False,
            "byte": None,
            "mensaje": (
                "La consulta de estado en vivo no está disponible por USB: el puerto "
                "de Windows no devuelve la respuesta del equipo. No afecta a la impresión."
            ),
        }
    try:
        with socket.create_connection(
            (config.host, config.puerto), timeout=config.tiempo_limite
        ) as conexion:
            conexion.settimeout(config.tiempo_limite)
            conexion.sendall(CONSULTA_ESTADO)
            try:
                datos = conexion.recv(8)
            except socket.timeout:
                datos = b""
            if not datos:
                return {
                    "respondio": False,
                    "byte": None,
                    "mensaje": (
                        "El equipo no respondió a la consulta de estado. "
                        "Puede que su firmware no la soporte; no afecta a la impresión."
                    ),
                }
            valor = datos[0]
            avisos = [nombre for mascara, nombre in BITS_ESTADO if valor & mascara]
            return {
                "respondio": True,
                "byte": valor,
                "hexadecimal": f"0x{valor:02X}",
                "avisos": avisos,
                "mensaje": (
                    f"El equipo respondió: {valor} (0x{valor:02X}). "
                    + ("Todo normal." if not avisos else "Avisos: " + ", ".join(avisos) + ".")
                ),
            }
    except OSError as error:
        return {
            "respondio": False,
            "byte": None,
            "mensaje": f"No se pudo consultar el estado: {error}",
        }


def imprimir_lineas(lineas: Iterable[str], config: ConfigImpresora | None = None) -> None:
    """Atajo: escribe texto plano línea a línea."""
    constructor = ConstructorTicket(config).reiniciar().tabla_caracteres()
    for linea in lineas:
        constructor.linea(linea)
    constructor.avanzar(3).cortar()
    enviar(constructor.bytes(), config)


__all__ = [
    "ALINEAR_CENTRO",
    "ALINEAR_DERECHA",
    "ALINEAR_IZQUIERDA",
    "ConfigImpresora",
    "ConstructorTicket",
    "ErrorImpresora",
    "comprobar",
    "consultar_estado",
    "enviar",
    "imprimir_lineas",
]
