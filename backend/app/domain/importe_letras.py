"""El importe de una venta escrito en letras (para el ticket).

Es lo que ve el cliente en el pie del comprobante: «SON: TRESCIENTOS CINCO
CON 00/100 SOLES». Se usa la convención peruana: el número entero en letras,
después «CON» y los céntimos como fracción de cien.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

UNIDADES = [
    "",
    "UNO",
    "DOS",
    "TRES",
    "CUATRO",
    "CINCO",
    "SEIS",
    "SIETE",
    "OCHO",
    "NUEVE",
    "DIEZ",
    "ONCE",
    "DOCE",
    "TRECE",
    "CATORCE",
    "QUINCE",
    "DIECISÉIS",
    "DIECISIETE",
    "DIECIOCHO",
    "DIECINUEVE",
    "VEINTE",
    "VEINTIUNO",
    "VEINTIDÓS",
    "VEINTITRÉS",
    "VEINTICUATRO",
    "VEINTICINCO",
    "VEINTISÉIS",
    "VEINTISIETE",
    "VEINTIOCHO",
    "VEINTINUEVE",
]

DECENAS = [
    "",
    "",
    "VEINTE",
    "TREINTA",
    "CUARENTA",
    "CINCUENTA",
    "SESENTA",
    "SETENTA",
    "OCHENTA",
    "NOVENTA",
]

#: Del 21 al 29: «VEINTIUNO», «VEINTIDÓS»…
VEINTIS = {
    21: "VEINTIUNO",
    22: "VEINTIDÓS",
    23: "VEINTITRÉS",
    24: "VEINTICUATRO",
    25: "VEINTICINCO",
    26: "VEINTISÉIS",
    27: "VEINTISIETE",
    28: "VEINTIOCHO",
    29: "VEINTINUEVE",
}

CENTENAS = [
    "",
    "CIENTO",
    "DOSCIENTOS",
    "TRESCIENTOS",
    "CUATROCIENTOS",
    "QUINIENTOS",
    "SEISCIENTOS",
    "SETECIENTOS",
    "OCHOCIENTOS",
    "NOVECIENTOS",
]

MONEDA = "SOLES"


def _tres_digitos(numero: int) -> str:
    """Escribe un número de 1 a 999 en letras."""
    if numero == 0:
        return ""

    partes: list[str] = []
    centena = numero // 100
    resto = numero % 100

    if centena:
        partes.append(CENTENAS[centena])
    if resto:
        if 1 <= resto <= 9:
            partes.append(UNIDADES[resto])
        elif resto <= 19:
            partes.append(UNIDADES[resto])
        elif resto == 20:
            partes.append(DECENAS[2])  # VEINTE
        elif resto < 30:
            partes.append(VEINTIS[resto])
        else:
            decena = resto // 10
            unidad = resto % 10
            partes.append(DECENAS[decena])
            if unidad:
                partes.append(f"Y {UNIDADES[unidad]}")
    return " ".join(partes)


def entero_en_letras(numero: int) -> str:
    """Escribe un entero en letras: 305 -> «TRESCIENTOS CINCO»."""
    if numero < 0:
        raise ValueError("El importe no puede ser negativo.")
    if numero == 0:
        return "CERO"

    partes: list[str] = []
    millones, resto = divmod(numero, 1_000_000)
    if millones:
        partes.append(f"{_tres_digitos(millones)} MILLÓN" if millones == 1 else f"{_tres_digitos(millones)} MILLONES")
    miles, resto = divmod(resto, 1_000)
    if miles:
        partes.append("MIL" if miles == 1 else f"{_tres_digitos(miles)} MIL")
    if resto:
        partes.append(_tres_digitos(resto))
    return " ".join(part for part in partes if part)


def importe_en_letras(monto: Decimal | str | int, moneda: str = MONEDA) -> str:
    """«305.00» -> «TRESCIENTOS CINCO CON 00/100 SOLES»."""
    valor = Decimal(str(monto)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    entero = int(valor)
    centimos = int(abs(valor - entero) * 100)
    # Redondeo de los céntimos: 0.999 -> 1.00
    if centimos == 100:
        entero += 1
        centimos = 0
    return f"{entero_en_letras(entero)} CON {centimos:02d}/100 {moneda}"


__all__ = ["MONEDA", "entero_en_letras", "importe_en_letras"]
