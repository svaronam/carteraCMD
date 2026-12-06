"""Guardado de la cartera y cálculos (valor, rentabilidad, histórico)."""
from __future__ import annotations

import json
import os
import time
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

BASE = "EUR"


def ruta_datos() -> Path:
    env = os.environ.get("CARTERA_DATA")
    return Path(env) if env else Path.home() / ".cartera" / "cartera.json"


class Conflicto(Exception):
    """La cartera del servidor ha cambiado (p. ej. desde el móvil) desde la última lectura."""


def ruta_config() -> Path:
    return ruta_datos().parent / "config.json"


FORZAR_LOCAL = False  # el propio servidor de la Pi siempre usa su archivo


def remoto():
    """(url, clave) si el PC está conectado al servidor de la Pi; si no, None."""
    if FORZAR_LOCAL:
        return None
    url, clave = os.environ.get("CARTERA_SERVIDOR"), os.environ.get("CARTERA_CLAVE")
    if not url:
        try:
            cfg = json.loads(ruta_config().read_text(encoding="utf-8"))
            url, clave = cfg.get("servidor"), cfg.get("clave")
        except (OSError, ValueError):
            return None
    return (url.rstrip("/"), clave or "") if url else None


def _peticion(metodo: str, ruta: str, cuerpo=None, timeout: int = 10):
    import urllib.request
    url, clave = remoto()
    datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8") if cuerpo is not None else None
    req = urllib.request.Request(url + ruta, data=datos, method=metodo,
                                 headers={"X-Clave": clave, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _normalizar(datos: dict) -> dict:
    datos.setdefault("posiciones", [])
    datos.setdefault("operaciones", [])
    datos.setdefault("realizado", 0.0)
    for p in datos["posiciones"]:
        if "compras" not in p:
            p["compras"] = [{"fecha": None, "cantidad": p["cantidad"], "precio": p["precio_medio"]}]
    return datos


def _copia_local() -> Path:
    return ruta_datos().parent / "copia_servidor.json"


def cargar() -> dict:
    if remoto():
        try:
            datos = _normalizar(_peticion("GET", "/api/datos"))
            _copia_local().parent.mkdir(parents=True, exist_ok=True)
            _copia_local().write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
            return datos
        except Exception:  # noqa: BLE001  sin conexión: última copia, solo lectura
            try:
                datos = json.loads(_copia_local().read_text(encoding="utf-8"))
            except (OSError, ValueError):
                datos = {}
            datos = _normalizar(datos)
            datos["_sin_conexion"] = True
            return datos
    ruta = ruta_datos()
    datos = {}
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # copia de seguridad del archivo roto para no perder nada
            ruta.replace(ruta.with_suffix(".roto.json"))
            datos = {}
    datos.setdefault("posiciones", [])
    datos.setdefault("operaciones", [])
    datos.setdefault("realizado", 0.0)
    for p in datos["posiciones"]:
        # cada compra por separado (fecha opcional); las antiguas quedan sin fecha
        if "compras" not in p:
            p["compras"] = [{"fecha": None, "cantidad": p["cantidad"], "precio": p["precio_medio"]}]
    return datos


def guardar(datos: dict) -> None:
    if remoto():
        import urllib.error
        if datos.get("_sin_conexion"):
            raise OSError("sin conexión con el servidor: los cambios no se pueden guardar")
        envio = {k: v for k, v in datos.items() if not k.startswith("_") or k == "_version"}
        try:
            r = _peticion("PUT", "/api/datos", envio)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                raise Conflicto() from e
            raise OSError(f"el servidor respondió {e.code}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise OSError(f"sin conexión con el servidor ({e})") from e
        datos["_version"] = r["version"]
        return
    ruta = ruta_datos()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(ruta)


def num(texto: str) -> float:
    """Acepta 1234.5, 1234,5 y 1.234,5."""
    t = str(texto).strip().replace(" ", "").replace("€", "")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    return float(t)


def fecha(texto: str) -> str:
    """dd/mm/aaaa, dd-mm-aaaa, dd/mm/aa o aaaa-mm-dd → 'aaaa-mm-dd'. Vacío = hoy."""
    t = str(texto).strip()
    if not t:
        return date.today().isoformat()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(t, fmt).date()
            break
        except ValueError:
            continue
    else:
        raise ValueError("fecha no válida")
    if d > date.today():
        raise ValueError("la fecha es futura")
    return d.isoformat()


def fecha_es(iso: str | None) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y") if iso else "—"


def primera_compra(p: dict) -> str | None:
    fechas = [c["fecha"] for c in p.get("compras", []) if c.get("fecha")]
    return min(fechas) if fechas else None


def consumir_fifo(p: dict, cantidad: float) -> None:
    """Quita la cantidad vendida de las compras más antiguas primero (sin fecha = más antigua)."""
    compras = sorted(p.get("compras", []), key=lambda c: c.get("fecha") or "")
    resto = cantidad
    for c in compras:
        if resto <= 1e-12:
            break
        usar = min(c["cantidad"], resto)
        c["cantidad"] -= usar
        resto -= usar
    p["compras"] = [c for c in compras if c["cantidad"] > 1e-12]


def es_efectivo(p: dict) -> bool:
    return p.get("tipo") == "efectivo"


def tasa(moneda: str | None, fx: dict) -> float | None:
    if not moneda or moneda == BASE:
        return 1.0
    return fx.get(moneda)


def precio_actual(p: dict, cache: dict):
    if p.get("precio_manual") is not None:
        return p["precio_manual"], None
    c = cache.get(p["simbolo"])
    if not c:
        return None, None
    return c["precio"], c.get("anterior")


def valorar(datos: dict, cache: dict, fx: dict):
    filas = []
    tot = {"valor": 0.0, "coste": 0.0, "hoy": 0.0, "ayer": 0.0, "sin_precio": 0, "efectivo": 0.0}
    for p in datos["posiciones"]:
        if es_efectivo(p):
            moneda = p.get("moneda") or BASE
            t = tasa(moneda, fx)
            f = {"p": p, "moneda": moneda, "precio": None, "valor": None, "coste": None,
                 "pl": None, "plp": None, "hoy": None, "hoyp": None, "peso": None}
            if t is None:
                tot["sin_precio"] += 1
            else:
                f["valor"] = p["cantidad"] * t
                tot["valor"] += f["valor"]
                tot["efectivo"] += f["valor"]
                tot["ayer"] += f["valor"]
            filas.append(f)
            continue
        c = cache.get(p["simbolo"]) or {}
        moneda = c.get("moneda") or p.get("moneda") or BASE
        t = tasa(moneda, fx)
        precio, anterior = precio_actual(p, cache)
        f = {"p": p, "moneda": moneda, "precio": precio, "valor": None, "coste": None,
             "pl": None, "plp": None, "hoy": None, "hoyp": None, "peso": None}
        if t is not None:
            f["coste"] = p["cantidad"] * p["precio_medio"] * t
        if precio is not None and t is not None:
            f["valor"] = p["cantidad"] * precio * t
            f["pl"] = f["valor"] - f["coste"]
            f["plp"] = (f["pl"] / f["coste"] * 100) if f["coste"] else None
            tot["valor"] += f["valor"]
            tot["coste"] += f["coste"]
            if anterior:
                f["hoy"] = p["cantidad"] * (precio - anterior) * t
                f["hoyp"] = (precio / anterior - 1) * 100
                tot["hoy"] += f["hoy"]
                tot["ayer"] += p["cantidad"] * anterior * t
            else:
                tot["ayer"] += f["valor"]
        else:
            tot["sin_precio"] += 1
        filas.append(f)
    for f in filas:
        if f["valor"] is not None and tot["valor"]:
            f["peso"] = f["valor"] / tot["valor"] * 100
    tot["pl"] = tot["valor"] - tot["efectivo"] - tot["coste"]  # el efectivo no da ganancia
    tot["plp"] = (tot["pl"] / tot["coste"] * 100) if tot["coste"] else 0.0
    tot["hoyp"] = (tot["hoy"] / tot["ayer"] * 100) if tot["ayer"] else 0.0
    tot["realizado"] = datos.get("realizado", 0.0)
    sesiones = [(cache.get(f["p"]["simbolo"]) or {}).get("sesion") for f in filas]
    sesiones = [x for x in sesiones if x]
    tot["sesion"] = max(sesiones) if sesiones else None
    return filas, tot


def _dia(ts: int):
    return datetime.fromtimestamp(ts, timezone.utc).date()


def norm_tipo(tipo: str | None) -> str:
    """'Acción' y 'accion' cuentan como el mismo tipo."""
    t = unicodedata.normalize("NFKD", (tipo or "").strip().lower())
    return "".join(c for c in t if not unicodedata.combining(c)) or "accion"


def historial_cartera(datos: dict, cache: dict, series: dict, fx: dict, desde_ts: float,
                      paso: int | None = None, semillas: dict | None = None) -> list[float]:
    """Valor de la cartera actual a lo largo del rango.

    series: {simbolo: [(ts, cierre)]}. paso: segundos por punto (intradía) o None (por día).
    semillas: {simbolo: cierre anterior} para que el intradía empiece con todos los activos.
    """
    clave = (lambda ts: int(ts) // paso) if paso else _dia
    corte = clave(int(desde_ts))
    constante = 0.0
    mapas, inicio = [], []
    for p in datos["posiciones"]:
        c = cache.get(p["simbolo"]) or {}
        t = tasa(c.get("moneda") or p.get("moneda"), fx)
        if t is None:
            continue
        if es_efectivo(p):
            constante += p["cantidad"] * t
            continue
        if p.get("precio_manual") is not None:
            constante += p["cantidad"] * p["precio_manual"] * t
            continue
        hist = series.get(p["simbolo"])
        if not hist:
            continue
        q = p["cantidad"] * t
        mapas.append({clave(ts): cierre * q for ts, cierre in hist})
        sem = (semillas or {}).get(p["simbolo"])
        inicio.append(sem * q if sem else None)
    if not mapas:
        return []
    claves = sorted({k for m in mapas for k in m})
    ultimo = list(inicio)
    serie = []
    for k in claves:
        for i, m in enumerate(mapas):
            if k in m:
                ultimo[i] = m[k]
        if k >= corte and all(u is not None for u in ultimo):
            serie.append(sum(ultimo) + constante)
    return serie


def hora(ts: int) -> str:
    """Timestamp → hora local del PC (hora de España)."""
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def estado_mercado(c: dict | None, ahora: float | None = None):
    """('abierto'|'pre'|'post'|'cerrado'|None, texto corto)."""
    if not c:
        return None, ""
    ahora = ahora or time.time()
    h = c.get("horario") or {}
    if c.get("bolsa") == "CRIPTO":
        return "abierto", "24 h"
    reg = h.get("regular")
    if not reg:
        return None, ""
    ini, fin = reg
    if ini <= ahora < fin:
        return "abierto", f"hasta {hora(fin)}"
    pre, post = h.get("pre"), h.get("post")
    if pre and pre[0] <= ahora < pre[1] and pre[0] != pre[1]:
        return "pre", f"abre {hora(ini)}"
    if post and post[0] <= ahora < post[1] and post[0] != post[1]:
        return "post", f"post hasta {hora(post[1])}"
    return "cerrado", f"abre {hora(ini)}"


def registrar(datos: dict, tipo: str, simbolo: str, cantidad: float, precio: float, extra=None):
    op = {
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "tipo": tipo,
        "simbolo": simbolo,
        "cantidad": cantidad,
        "precio": precio,
    }
    if extra:
        op.update(extra)
    datos["operaciones"].append(op)
