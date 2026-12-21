"""Teléfonos y canales de los proveedores (HU-16). La web tiene la misma regla en
`packages/shared/src/whatsapp.ts`."""

import re
from urllib.parse import quote

ARGENTINA = "54"
MENSAJE_MAX = 3000
NOTA_RECORTADO = "\n\n(…) Te paso el detalle completo aparte."


def _argentino(n):
    # El 9 de celular que va después del código de país.
    if n.startswith("9") and len(n) > 10:
        n = n[1:]
    n = n.removeprefix("0")
    if len(n) == 12:
        # El 15 va después del código de área: 2 dígitos en Buenos Aires (11), 3 o 4 en el resto.
        for largo in (2,) if n.startswith("11") else (3, 4):
            if n[largo : largo + 2] == "15":
                n = n[:largo] + n[largo + 2 :]
                break
    # Los códigos de área empiezan con 11, 2 o 3: "15 2345 6789" no tiene código de área.
    if len(n) != 10 or not re.match(r"11|[23]", n):
        return None
    return f"{ARGENTINA}9{n}"


def normalizar(telefono):
    """El teléfono como lo usa WhatsApp: sólo dígitos, con código de país. None si no sirve."""
    if not telefono or re.search(r"[a-z]", telefono, re.IGNORECASE):
        return None
    digitos = re.sub(r"[^0-9]", "", telefono)
    if not digitos:
        return None
    con_pais = telefono.strip().startswith("+") or digitos.startswith("00")
    digitos = digitos.removeprefix("00")
    if con_pais:
        if digitos.startswith(ARGENTINA):
            return _argentino(digitos[2:])
        return digitos if 8 <= len(digitos) <= 15 else None
    # "54 9 11 2345 6789" sin el +: ningún código de área argentino empieza con 54.
    if digitos.startswith(ARGENTINA) and len(digitos) > 11:
        return _argentino(digitos[2:])
    return _argentino(digitos)


def disponible(proveedor, canal):
    return bool(proveedor.email if canal == "EMAIL" else normalizar(proveedor.telefono))


def canal_de(proveedor):
    """El preferido si tiene los datos; si no, el correo; si no, WhatsApp (CP-16.1b)."""
    for canal in (proveedor.canal_preferido, "EMAIL", "WHATSAPP"):
        if canal in ("EMAIL", "WHATSAPP") and disponible(proveedor, canal):
            return canal
    return None


def error_de_preferido(proveedor):
    canal = proveedor.canal_preferido
    if canal is None or disponible(proveedor, canal):
        return None
    if canal == "EMAIL":
        return "Para elegir el correo como canal, cargá el email del proveedor."
    return "Para elegir WhatsApp como canal, cargá el teléfono con código de área."


def mensaje(asunto, texto):
    """El asunto en la primera línea y el texto debajo. Si no entra, se recorta (CP-16.4b)."""
    completo = f"{asunto.strip()}\n\n{texto.strip()}"
    if len(completo) <= MENSAJE_MAX:
        return completo
    tope = MENSAJE_MAX - len(NOTA_RECORTADO)
    corte = completo.rfind("\n", 0, tope + 1)
    return completo[: corte if corte > 0 else tope].rstrip() + NOTA_RECORTADO


def enlace(numero, texto):
    return f"https://wa.me/{numero}?text={quote(texto, safe="!'()*~")}"
