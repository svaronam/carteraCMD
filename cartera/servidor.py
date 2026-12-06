"""Servidor de CARTERA//TERMINAL para la Raspberry (homelab1).

Guarda la cartera, mantiene los precios al día y sirve:
  - la web del móvil (la abre la APK o cualquier navegador),
  - una API que usa el programa del PC para leer y guardar los mismos datos.

Arranque:  python3 -m cartera.servidor      (solo librería estándar: no hace falta pip install)
Config:    ~/.cartera/servidor.json  ->  {"clave": "...", "puerto": 8805}
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import datos as D
from . import operaciones as O
from . import precios as P

VERSION = "1.0.0"
WEB = Path(__file__).parent / "web"
AUTO_SEG = 60

MERCADO = [
    ("^IBEX", "IBEX 35"), ("^STOXX50E", "EUROSTOXX 50"), ("^GSPC", "S&P 500"),
    ("^IXIC", "NASDAQ"), ("EURUSD=X", "EUR/USD"), ("GC=F", "ORO"), ("BTC-EUR", "BTC/EUR"),
]
# id -> (range, interval) de Yahoo si hay que descargarlo aparte; o días sobre el histórico de 1 año
RANGOS = {
    "1D": {"yahoo": ("1d", "5m"), "paso": 300}, "5D": {"yahoo": ("5d", "30m"), "paso": 1800},
    "1M": {"dias": 30}, "3M": {"dias": 91}, "6M": {"dias": 182}, "YTD": {"ytd": True},
    "1A": {"dias": 365}, "5A": {"yahoo": ("5y", "1wk")}, "MAX": {"yahoo": ("max", "1mo")},
    "COMPRA": {"compra": True},
}


# ─────────────────────── Pi Monitor (pi-agent) ───────────────────────

def _puerto_pihub() -> int:
    try:
        return int(json.loads(Path("/etc/pi-agent/config.json").read_text()).get("port", 8790))
    except (OSError, ValueError):
        return 8790


def pihub(ruta: str, cuerpo: dict) -> None:
    """Latidos y eventos para el hub de Pi Monitor (desde la propia Pi no hace falta token).
    Si pi-agent no está, no pasa nada."""
    def enviar():
        import urllib.request
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{_puerto_pihub()}{ruta}",
                                         data=json.dumps(cuerpo).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=3).close()
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=enviar, daemon=True).start()


# ───────────────────────────── estado ─────────────────────────────

class Estado:
    def __init__(self):
        self.lock = threading.RLock()
        self.datos = D.cargar()
        self.datos.setdefault("_version", 1)
        self.cache: dict = {}
        self.fx: dict = {}
        self.mercado: dict = {}
        self.extra: dict = {}       # (sim, fid) -> (ts, hist)
        self.actualizado = 0.0
        self.log: list[str] = []

    def apuntar(self, msg: str) -> None:
        self.log.append(f"{datetime.now().strftime('%H:%M:%S')} {msg}")
        del self.log[:-50]

    def guardar(self) -> None:
        self.datos["_version"] = int(self.datos.get("_version", 1)) + 1
        D.guardar(self.datos)

    # ── precios ──
    def refrescar(self) -> None:
        with self.lock:
            pos = list(self.datos["posiciones"])
        simbolos = [p["simbolo"] for p in pos if p.get("precio_manual") is None and not D.es_efectivo(p)]
        monedas = {p.get("moneda") for p in pos if p.get("moneda")}

        def una(sim, rango="1y"):
            try:
                return sim, P.cotizacion(sim, rango)
            except Exception:  # noqa: BLE001
                return sim, None

        with ThreadPoolExecutor(max_workers=6) as ex:
            cache = {s: r for s, r in ex.map(una, simbolos) if r}
            mercado = {s: r for s, r in ex.map(lambda s: una(s, "5d"), [m[0] for m in MERCADO]) if r}
            monedas |= {c["moneda"] for c in cache.values()}
            divisas = [m for m in monedas if m and m != D.BASE]
            fx = {s[:3]: r["precio"] for s, r in ex.map(lambda m: una(f"{m}{D.BASE}=X", "5d"), divisas) if r}
        with self.lock:
            self.cache.update(cache)
            self.fx.update(fx)
            if mercado:
                self.mercado = mercado
            cambios = False
            for p in self.datos["posiciones"]:
                c = cache.get(p["simbolo"])
                if c:
                    if not p.get("nombre") and c["nombre"]:
                        p["nombre"] = c["nombre"]
                        cambios = True
                    if p.get("moneda") != c["moneda"]:
                        p["moneda"] = c["moneda"]
                        cambios = True
            if cambios:
                self.guardar()
            if cache or mercado:
                self.actualizado = time.time()

    def bucle(self) -> None:
        while True:
            try:
                self.refrescar()
            except Exception as e:  # noqa: BLE001
                self.apuntar(f"error al actualizar precios: {e}")
            pihub("/api/latido", {"bot": "cartera"})
            time.sleep(AUTO_SEG)

    # ── series para gráficas ──
    def serie(self, sim: str, fuente) -> list:
        if fuente is None:
            return (self.cache.get(sim) or {}).get("hist", [])
        fid, (rango, intervalo) = fuente
        caduca = 60 if intervalo.endswith("m") else 3600
        ts, hist = self.extra.get((sim, fid), (0, []))
        if time.time() - ts > caduca:
            try:
                hist = P.cotizacion(sim, rango, intervalo)["hist"]
                self.extra[(sim, fid)] = (time.time(), hist)
            except Exception:  # noqa: BLE001
                pass
        return hist

    def plan(self, rid: str, primera: str | None):
        r = RANGOS.get(rid, RANGOS["3M"])
        ahora = time.time()
        if "yahoo" in r:
            return 0, (rid, r["yahoo"]), r.get("paso")
        if r.get("ytd"):
            return datetime(datetime.now().year, 1, 1).timestamp(), None, None
        if "dias" in r:
            return ahora - r["dias"] * 86400, None, None
        if not primera:
            return 0, ("MAX", ("max", "1mo")), None
        desde = datetime.strptime(primera, "%Y-%m-%d").timestamp()
        if desde >= ahora - 360 * 86400:
            return desde, None, None
        return desde, ("COMPRA", ("max", "1wk")), None

    def grafico(self, sim: str, rid: str) -> dict:
        with self.lock:
            datos = json.loads(json.dumps(self.datos))
        if sim == "__cartera__":
            fechas = [f for f in (D.primera_compra(x) for x in datos["posiciones"]) if f]
            desde, fuente, paso = self.plan(rid, min(fechas) if fechas else None)
            simbolos = [x["simbolo"] for x in datos["posiciones"]
                        if x.get("precio_manual") is None and not D.es_efectivo(x)]
            with ThreadPoolExecutor(max_workers=6) as ex:
                series = dict(zip(simbolos, ex.map(lambda s: self.serie(s, fuente), simbolos)))
            semillas = ({s: (self.cache.get(s) or {}).get("anterior") for s in simbolos} if paso else None)
            valores = D.historial_cartera(datos, self.cache, series, self.fx, desde, paso, semillas)
            return {"valores": valores, "moneda": "€"}
        p = O.buscar_pos(datos, sim)
        if not p or D.es_efectivo(p) or p.get("precio_manual") is not None:
            return {"valores": [], "moneda": ""}
        primera = D.primera_compra(p)
        desde, fuente, _ = self.plan(rid, primera)
        valores = [c for ts, c in self.serie(sim, fuente) if ts >= desde]
        return {"valores": valores, "moneda": p.get("moneda") or "", "desde": primera}

    # ── foto completa para la web ──
    def foto(self) -> dict:
        with self.lock:
            filas, tot = D.valorar(self.datos, self.cache, self.fx)
            salida = []
            for f in filas:
                p = f["p"]
                c = self.cache.get(p["simbolo"])
                estado, texto = D.estado_mercado(c)
                salida.append({
                    "simbolo": p["simbolo"], "nombre": p.get("nombre", ""),
                    "tipo": D.norm_tipo(p.get("tipo")) if not D.es_efectivo(p) else "efectivo",
                    "moneda": f["moneda"], "cantidad": p["cantidad"], "precio_medio": p["precio_medio"],
                    "precio": f["precio"], "valor": f["valor"], "coste": f["coste"], "pl": f["pl"],
                    "plp": f["plp"], "hoy": f["hoy"], "hoyp": f["hoyp"], "peso": f["peso"],
                    "efectivo": D.es_efectivo(p), "manual": p.get("precio_manual") is not None,
                    "primera": D.primera_compra(p), "compras": len(p.get("compras", [])),
                    "mercado": {"estado": estado, "texto": texto, "bolsa": (c or {}).get("bolsa", "")},
                })
            mercado = []
            for sim, nombre in MERCADO:
                c = self.mercado.get(sim)
                if c:
                    var = (c["precio"] / c["anterior"] - 1) * 100 if c.get("anterior") else None
                    mercado.append({"nombre": nombre, "precio": c["precio"], "var": var})
            etiqueta = "HOY"
            if tot.get("sesion") and tot["sesion"] != datetime.now().date().isoformat():
                d = datetime.strptime(tot["sesion"], "%Y-%m-%d")
                etiqueta = f"{['LUN', 'MAR', 'MIÉ', 'JUE', 'VIE', 'SÁB', 'DOM'][d.weekday()]} {d.strftime('%d/%m')}"
            return {
                "version": self.datos.get("_version", 1), "servidor": VERSION,
                "actualizado": self.actualizado, "tot": tot, "etiqueta_dia": etiqueta,
                "filas": salida, "mercado": mercado, "log": self.log[-15:],
                "operaciones": self.datos.get("operaciones", [])[-30:],
            }

    # ── acciones desde la web ──
    def accion(self, a: dict) -> str:
        tipo = a.get("accion")
        if tipo == "compra":
            simbolo, info, _ = O.resolver(a["simbolo"])  # red: fuera del candado
            with self.lock:
                msg = O.anadir_compra(self.datos, simbolo, D.num(a["cantidad"]), D.num(a["precio"]),
                                      (a.get("tipo") or "").lower(), a.get("fecha") or "", info)
                if info:
                    self.cache[simbolo] = info
                else:
                    msg += " (sin cotización en Yahoo: ponle precio manual)"
                self.guardar()
            threading.Thread(target=self.refrescar, daemon=True).start()
            return msg
        with self.lock:
            if tipo == "vender":
                msg = O.vender(self.datos, a["simbolo"], D.num(a["cantidad"]), D.num(a["precio"]), self.fx)
            elif tipo == "borrar":
                msg = O.borrar(self.datos, a["simbolo"])
            elif tipo == "efectivo":
                msg = O.efectivo(self.datos, a.get("broker", ""), D.num(a.get("importe") or 0),
                                 a.get("moneda", D.BASE), a.get("actual"))
            elif tipo == "editar":
                nuevo = {k: a[k] for k in ("simbolo", "nombre", "tipo") if k in a}
                for k in ("cantidad", "precio"):
                    if a.get(k) not in (None, ""):
                        nuevo[k] = D.num(a[k])
                if "fecha" in a:
                    nuevo["fecha"] = a["fecha"] or None
                msg = O.editar(self.datos, a["simbolo_actual"], nuevo)
            elif tipo == "precio_manual":
                v = a.get("precio")
                msg = O.precio_manual(self.datos, a["simbolo"], D.num(v) if v not in (None, "") else None)
            elif tipo == "mover":
                msg = O.mover(self.datos, a["simbolo"], int(a["paso"]))
            else:
                raise ValueError("acción desconocida")
            self.guardar()
        if tipo in ("editar", "efectivo", "precio_manual"):
            threading.Thread(target=self.refrescar, daemon=True).start()
        return msg


# ───────────────────────────── HTTP ─────────────────────────────

def config() -> dict:
    ruta = D.ruta_datos().parent / "servidor.json"
    try:
        cfg = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    if not cfg.get("clave"):
        cfg.setdefault("puerto", 8805)
        cfg["clave"] = secrets.token_urlsafe(9)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        try:
            ruta.chmod(0o600)
        except OSError:
            pass
    cfg.setdefault("puerto", 8805)
    return cfg


ESTADO: Estado | None = None
CLAVE = ""


class Manejador(BaseHTTPRequestHandler):
    server_version = "CarteraServidor/" + VERSION

    def log_message(self, *args):  # silencio: journald no necesita cada petición
        pass

    def _json(self, codigo: int, obj) -> None:
        cuerpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def _autorizado(self, qs) -> bool:
        clave = self.headers.get("X-Clave") or (qs.get("clave") or [""])[0]
        return bool(clave) and secrets.compare_digest(clave, CLAVE)

    def _cuerpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            cuerpo = (WEB / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
            return
        if url.path == "/api/ping":
            return self._json(200, {"ok": True, "servidor": VERSION})
        if not url.path.startswith("/api/"):
            return self._json(404, {"error": "no encontrado"})
        if not self._autorizado(qs):
            return self._json(401, {"error": "clave incorrecta"})
        try:
            if url.path == "/api/estado":
                return self._json(200, ESTADO.foto())
            if url.path == "/api/grafico":
                return self._json(200, ESTADO.grafico((qs.get("sim") or ["__cartera__"])[0],
                                                       (qs.get("rango") or ["3M"])[0]))
            if url.path == "/api/buscar":
                return self._json(200, P.buscar((qs.get("q") or [""])[0]))
            if url.path == "/api/datos":
                with ESTADO.lock:
                    return self._json(200, ESTADO.datos)
        except Exception as e:  # noqa: BLE001
            return self._json(500, {"error": str(e)})
        return self._json(404, {"error": "no encontrado"})

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        if not self._autorizado(parse_qs(url.query)):
            return self._json(401, {"error": "clave incorrecta"})
        if url.path == "/api/accion":
            try:
                msg = ESTADO.accion(self._cuerpo())
                ESTADO.apuntar(msg)
                pihub("/api/evento", {"bot": "cartera", "titulo": msg, "msg": "desde el móvil", "prio": 2})
                return self._json(200, {"ok": True, "mensaje": msg})
            except (ValueError, KeyError) as e:
                return self._json(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                return self._json(500, {"error": str(e)})
        return self._json(404, {"error": "no encontrado"})

    def do_PUT(self):  # noqa: N802
        """El programa del PC guarda la cartera entera. Si la versión no coincide -> 409."""
        url = urlparse(self.path)
        if not self._autorizado(parse_qs(url.query)):
            return self._json(401, {"error": "clave incorrecta"})
        if url.path != "/api/datos":
            return self._json(404, {"error": "no encontrado"})
        try:
            nuevo = self._cuerpo()
        except ValueError:
            return self._json(400, {"error": "JSON no válido"})
        if not isinstance(nuevo.get("posiciones"), list):
            return self._json(400, {"error": "faltan posiciones"})
        with ESTADO.lock:
            actual = int(ESTADO.datos.get("_version", 1))
            if int(nuevo.get("_version", -1)) != actual and not nuevo.get("_forzar"):
                return self._json(409, {"error": "la cartera ha cambiado", "version": actual})
            nuevo.pop("_forzar", None)
            ESTADO.datos = nuevo
            ESTADO.guardar()
            version = ESTADO.datos["_version"]
        ESTADO.apuntar("cartera guardada desde el PC")
        threading.Thread(target=ESTADO.refrescar, daemon=True).start()
        return self._json(200, {"ok": True, "version": version})


def main() -> None:
    global ESTADO, CLAVE
    D.FORZAR_LOCAL = True
    cfg = config()
    CLAVE = cfg["clave"]
    ESTADO = Estado()
    threading.Thread(target=ESTADO.bucle, daemon=True).start()
    servidor = ThreadingHTTPServer(("0.0.0.0", int(cfg["puerto"])), Manejador)
    print(f"CARTERA//SERVIDOR {VERSION} en el puerto {cfg['puerto']} · datos: {D.ruta_datos()}")
    print(f"clave: {CLAVE}   (está en {D.ruta_datos().parent / 'servidor.json'})", flush=True)
    servidor.serve_forever()


if __name__ == "__main__":
    main()
