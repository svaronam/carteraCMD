"""Cotizaciones desde Yahoo Finance (sin API key, solo librería estándar)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

HOSTS = ["https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"]
CABECERAS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

RE_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")

TIPOS_YAHOO = {
    "EQUITY": "accion",
    "MUTUALFUND": "fondo",
    "ETF": "etf",
    "CRYPTOCURRENCY": "cripto",
    "INDEX": "indice",
    "CURRENCY": "divisa",
    "FUTURE": "futuro",
}


class SinDatos(Exception):
    pass


def es_isin(texto: str) -> bool:
    return bool(RE_ISIN.match(texto.strip().upper()))


def _get(ruta: str) -> dict:
    ultimo: Exception | None = None
    for host in HOSTS:
        try:
            req = Request(host + ruta, headers=CABECERAS)
            with urlopen(req, timeout=12) as r:
                return json.loads(r.read().decode("utf-8"))
        except HTTPError as e:
            if e.code == 404:
                raise SinDatos("símbolo no encontrado") from e
            ultimo = e
        except (URLError, TimeoutError, OSError) as e:
            ultimo = e
    raise SinDatos(f"sin conexión ({ultimo})")


def _fecha(ts: int):
    return datetime.fromtimestamp(ts, timezone.utc).date()


BOLSAS = {
    "NMS": "NASDAQ", "NGM": "NASDAQ", "NCM": "NASDAQ", "NAS": "NASDAQ", "NYQ": "NYSE",
    "PCX": "NYSE", "ASE": "NYSE", "GER": "XETRA", "MCE": "BME", "PAR": "PARÍS",
    "AMS": "AMS", "MIL": "MIL", "LSE": "LSE", "STO": "STO", "ASX": "ASX", "FRA": "FRA",
    "EBS": "SIX", "BRU": "BRU", "LIS": "LIS", "HEL": "HEL", "CPH": "CPH", "OSL": "OSL",
    "CCC": "CRIPTO", "CCY": "DIVISA",
}


def nombre_bolsa(codigo: str) -> str:
    return BOLSAS.get(codigo, codigo or "?")


def _horario(periodo: dict) -> dict:
    """{'pre': (ini, fin), 'regular': (ini, fin), 'post': (ini, fin)} en timestamps."""
    salida = {}
    for k in ("pre", "regular", "post"):
        v = periodo.get(k) or {}
        if v.get("start") and v.get("end"):
            salida[k] = (int(v["start"]), int(v["end"]))
    return salida


def cotizacion(simbolo: str, rango: str = "1y", intervalo: str = "1d") -> dict:
    """Precio actual, cierre anterior e histórico de un símbolo."""
    ruta = f"/v8/finance/chart/{quote(simbolo)}?range={rango}&interval={intervalo}"
    datos = _get(ruta)
    chart = datos.get("chart") or {}
    if chart.get("error") or not chart.get("result"):
        raise SinDatos("símbolo no encontrado")
    res = chart["result"][0]
    meta = res.get("meta", {})
    tiempos = res.get("timestamp") or []
    cierres = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    hist = [(t, c) for t, c in zip(tiempos, cierres) if c is not None]

    precio = meta.get("regularMarketPrice")
    if precio is None and hist:
        precio = hist[-1][1]
    if precio is None:
        raise SinDatos("sin precio")

    # Cierre anterior: si la última vela es de hoy, la anterior; si no, la última.
    anterior = None
    if hist:
        hoy = _fecha(meta.get("regularMarketTime") or hist[-1][0])
        if _fecha(hist[-1][0]) == hoy and len(hist) >= 2:
            anterior = hist[-2][1]
        elif _fecha(hist[-1][0]) != hoy:
            anterior = hist[-1][1]
    if anterior is None:
        anterior = meta.get("chartPreviousClose") or meta.get("previousClose")

    moneda = meta.get("currency") or "EUR"
    # Bolsa de Londres cotiza en peniques
    if moneda in ("GBp", "GBX"):
        f = 0.01
        precio *= f
        anterior = anterior * f if anterior else anterior
        hist = [(t, c * f) for t, c in hist]
        moneda = "GBP"

    return {
        "simbolo": simbolo,
        "nombre": meta.get("longName") or meta.get("shortName") or "",
        "moneda": moneda,
        "precio": float(precio),
        "anterior": float(anterior) if anterior else None,
        "tipo": TIPOS_YAHOO.get(meta.get("instrumentType", ""), ""),
        "hist": hist,
        # día de la última sesión con precio (para saber si "hoy" es hoy o el viernes)
        "bolsa": nombre_bolsa(meta.get("exchangeName") or ""),
        "horario": _horario(meta.get("currentTradingPeriod") or {}),
        "sesion": _fecha(meta.get("regularMarketTime") or (hist[-1][0] if hist else 0)).isoformat(),
    }


def buscar(texto: str, maximo: int = 8) -> list[dict]:
    """Busca por nombre, ticker o ISIN. Devuelve [{simbolo, nombre, tipo, mercado}]."""
    ruta = (
        f"/v1/finance/search?q={quote(texto)}&quotesCount={maximo}"
        "&newsCount=0&listsCount=0"
    )
    datos = _get(ruta)
    salida = []
    for q in datos.get("quotes", []):
        if not q.get("symbol"):
            continue
        salida.append(
            {
                "simbolo": q["symbol"],
                "nombre": q.get("longname") or q.get("shortname") or "",
                "tipo": TIPOS_YAHOO.get(q.get("quoteType", ""), q.get("quoteType", "")),
                "mercado": q.get("exchDisp") or q.get("exchange") or "",
            }
        )
    return salida
