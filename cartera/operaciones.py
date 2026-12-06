"""Operaciones sobre la cartera sin interfaz (las usa el servidor de la Pi / la app del móvil).

Cada función modifica `datos` y devuelve un texto corto para el log. Si algo no es válido,
lanza ValueError con el motivo.
"""
from __future__ import annotations

from . import datos as D
from . import precios as P


def buscar_pos(datos: dict, simbolo: str | None):
    for p in datos["posiciones"]:
        if p["simbolo"] == simbolo:
            return p
    return None


def resolver(q: str):
    """Ticker, ISIN o nombre → (simbolo, info|None, alternativas)."""
    simbolo, info, alternativas = q.strip().upper(), None, []
    if not P.es_isin(simbolo):
        try:
            info = P.cotizacion(simbolo)
        except Exception:  # noqa: BLE001
            info = None
    if info is None:
        try:
            alternativas = P.buscar(q)
        except Exception:  # noqa: BLE001
            alternativas = []
        for alt in alternativas:
            try:
                info = P.cotizacion(alt["simbolo"])
                simbolo = alt["simbolo"]
                break
            except Exception:  # noqa: BLE001
                continue
    return simbolo, info, alternativas


def anadir_compra(datos: dict, simbolo: str, cantidad: float, precio: float, tipo: str = "",
                  fecha: str | None = None, info: dict | None = None) -> str:
    if cantidad <= 0 or precio <= 0:
        raise ValueError("cantidad y precio deben ser mayores que 0")
    fecha = D.fecha(fecha or "")
    compra = {"fecha": fecha, "cantidad": cantidad, "precio": precio}
    p = buscar_pos(datos, simbolo)
    if p:
        total = p["cantidad"] + cantidad
        p["precio_medio"] = (p["cantidad"] * p["precio_medio"] + cantidad * precio) / total
        p["cantidad"] = total
        p.setdefault("compras", []).append(compra)
        if tipo:
            p["tipo"] = tipo
        msg = f"{simbolo} ampliada a {total:g}"
    else:
        datos["posiciones"].append({
            "simbolo": simbolo,
            "nombre": (info or {}).get("nombre", ""),
            "tipo": tipo or (info or {}).get("tipo") or "accion",
            "cantidad": cantidad,
            "precio_medio": precio,
            "moneda": (info or {}).get("moneda", D.BASE),
            "precio_manual": None,
            "compras": [compra],
        })
        msg = f"{simbolo} añadida"
    D.registrar(datos, "compra", simbolo, cantidad, precio, {"fecha_compra": fecha})
    return msg


def vender(datos: dict, simbolo: str, cantidad: float, precio: float, fx: dict) -> str:
    p = buscar_pos(datos, simbolo)
    if not p:
        raise ValueError("no existe esa posición")
    if D.es_efectivo(p):
        raise ValueError("el efectivo no se vende: cambia el saldo")
    if cantidad <= 0 or precio <= 0:
        raise ValueError("cantidad y precio deben ser mayores que 0")
    cant = min(cantidad, p["cantidad"])
    t = D.tasa(p.get("moneda"), fx) or 1.0
    ganancia = (precio - p["precio_medio"]) * cant * t
    datos["realizado"] = datos.get("realizado", 0.0) + ganancia
    p["cantidad"] -= cant
    D.consumir_fifo(p, cant)
    D.registrar(datos, "venta", simbolo, cant, precio, {"ganancia_eur": round(ganancia, 2)})
    if p["cantidad"] <= 1e-9:
        datos["posiciones"].remove(p)
    return f"{simbolo}: vendidas {cant:g} · resultado {ganancia:+.2f} €"


def borrar(datos: dict, simbolo: str) -> str:
    p = buscar_pos(datos, simbolo)
    if not p:
        raise ValueError("no existe esa posición")
    datos["posiciones"].remove(p)
    return f"{simbolo} eliminada"


def efectivo(datos: dict, broker: str, importe: float, moneda: str, actual: str | None = None) -> str:
    moneda = (moneda or D.BASE).strip().upper()[:3] or D.BASE
    broker = (broker or "").strip()
    simbolo = f"CASH-{moneda}" + (f"-{broker.upper().replace(' ', '')[:10]}" if broker else "")
    p = buscar_pos(datos, actual) if actual else None
    p = p or buscar_pos(datos, simbolo)
    if importe < 0:
        raise ValueError("el saldo no puede ser negativo")
    if importe == 0:
        if p:
            datos["posiciones"].remove(p)
            return f"{p['simbolo']} eliminado (saldo 0)"
        raise ValueError("saldo 0")
    if p:
        p.update({"simbolo": simbolo, "nombre": broker, "cantidad": importe, "moneda": moneda})
        return f"{simbolo}: saldo {importe:.2f} {moneda}"
    datos["posiciones"].append({
        "simbolo": simbolo, "nombre": broker, "tipo": "efectivo", "cantidad": importe,
        "precio_medio": 1.0, "moneda": moneda, "precio_manual": None, "compras": []})
    return f"efectivo añadido: {importe:.2f} {moneda}"


def editar(datos: dict, simbolo: str, nuevo: dict) -> str:
    """nuevo: simbolo, nombre, tipo, cantidad, precio, fecha (iso o None)."""
    p = buscar_pos(datos, simbolo)
    if not p:
        raise ValueError("no existe esa posición")
    compras = p.get("compras", [])
    primera = D.primera_compra(p)
    cambios = []
    ticker = (nuevo.get("simbolo") or simbolo).strip().upper()
    if ticker != p["simbolo"]:
        if buscar_pos(datos, ticker):
            raise ValueError(f"ya tienes {ticker} en la cartera")
        p["simbolo"] = ticker
        cambios.append("ticker")
    if "nombre" in nuevo and (nuevo["nombre"] or "") != p.get("nombre", ""):
        p["nombre"] = nuevo["nombre"] or ""
        cambios.append("nombre")
    if "tipo" in nuevo and (nuevo["tipo"] or "").lower() != p.get("tipo", ""):
        p["tipo"] = (nuevo["tipo"] or "").lower() or "accion"
        cambios.append("tipo")
    cant = float(nuevo.get("cantidad", p["cantidad"]))
    precio = float(nuevo.get("precio", p["precio_medio"]))
    if cant <= 0 or precio <= 0:
        raise ValueError("cantidad y precio deben ser mayores que 0")
    fecha = nuevo.get("fecha", primera)
    fecha = D.fecha(fecha) if fecha else None
    mueve = abs(cant - p["cantidad"]) > 1e-9 or abs(precio - p["precio_medio"]) > 1e-9
    if mueve or fecha != primera:
        p["cantidad"], p["precio_medio"] = cant, precio
        if len(compras) > 1 and not mueve:
            min(compras, key=lambda c: c.get("fecha") or "")["fecha"] = fecha
        else:
            p["compras"] = [{"fecha": fecha, "cantidad": cant, "precio": precio}]
        cambios.append("cantidad/precio/fecha")
    return f"{p['simbolo']} editada: {', '.join(cambios)}" if cambios else "sin cambios"


def precio_manual(datos: dict, simbolo: str, precio: float | None) -> str:
    p = buscar_pos(datos, simbolo)
    if not p:
        raise ValueError("no existe esa posición")
    p["precio_manual"] = precio if precio else None
    return f"{simbolo}: precio manual {precio}" if precio else f"{simbolo}: precio automático"


def mover(datos: dict, simbolo: str, paso: int) -> str:
    pos = datos["posiciones"]
    i = next((k for k, x in enumerate(pos) if x["simbolo"] == simbolo), None)
    if i is None:
        raise ValueError("no existe esa posición")
    j = max(0, min(len(pos) - 1, i + paso))
    pos.insert(j, pos.pop(i))
    return f"{simbolo} movida a la posición {j + 1}"
