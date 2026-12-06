"""CARTERA//TERMINAL — revisión de cartera de acciones y fondos en la terminal."""
from __future__ import annotations

import random
import time
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from rich.table import Table
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.message import Message
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Input, Label, RichLog, Static

from . import datos as D
from . import precios as P
from .graficos import (OTROS, PALETA, ROJO, VERDE, VERDE_OSC, barra, color, eur, flecha,
                       grafico, pct, tarta)

__version__ = "1.0.0"

MERCADO = [
    ("^IBEX", "IBEX 35"),
    ("^STOXX50E", "EUROSTOXX 50"),
    ("^GSPC", "S&P 500"),
    ("^IXIC", "NASDAQ"),
    ("EURUSD=X", "EUR/USD"),
    ("GC=F", "ORO"),
    ("BTC-EUR", "BTC/EUR"),
]
# tecla → rango. "yahoo" = se descarga aparte (range, interval); "paso" = segundos por punto
RANGOS = [
    {"id": "1D", "tecla": "1", "yahoo": ("1d", "5m"), "paso": 300},
    {"id": "5D", "tecla": "2", "yahoo": ("5d", "30m"), "paso": 1800},
    {"id": "1M", "tecla": "3", "dias": 30},
    {"id": "3M", "tecla": "4", "dias": 91},
    {"id": "6M", "tecla": "5", "dias": 182},
    {"id": "YTD", "tecla": "6", "ytd": True},
    {"id": "1A", "tecla": "7", "dias": 365},
    {"id": "5A", "tecla": "8", "yahoo": ("5y", "1wk")},
    {"id": "MAX", "tecla": "9", "yahoo": ("max", "1mo")},
    {"id": "COMPRA", "tecla": "0", "compra": True},
]
OBJETIVOS = ["AMBAS", "ACTIVO", "CARTERA"]
AUTO_SEG = 60

CSS = f"""
Screen {{ background: #000000; color: {VERDE}; layout: vertical; }}
.panel {{
    border: round {VERDE_OSC}; background: #000000; padding: 0 1;
    border-title-color: {VERDE}; border-title-style: bold;
    border-subtitle-color: {VERDE_OSC};
    scrollbar-color: {VERDE_OSC}; scrollbar-background: #000000;
    scrollbar-color-hover: {VERDE}; scrollbar-color-active: {VERDE};
}}
.panel:focus, .panel:focus-within {{ border: round {VERDE}; }}
#cabecera {{ height: 1; background: #003300; color: {VERDE}; }}
#fila1 {{ height: 9; }}
#fila2 {{ height: 1fr; min-height: 8; }}
#fila3 {{ height: 13; }}
#resumen {{ width: 3fr; }}
#mercado {{ width: 3fr; }}
#sistema {{ width: 2fr; }}
#tabla {{ width: 3fr; height: 100%; }}
#reparto {{ width: 1fr; min-width: 30; height: 100%; }}
#graf_activo, #graf_cartera {{ width: 1fr; height: 100%; }}
#log {{ width: 1fr; height: 100%; overflow-x: hidden; }}
#cinta {{ height: 1; background: #001a00; color: {VERDE}; }}
DataTable {{ background: #000000; color: {VERDE}; }}
DataTable > .datatable--header {{ background: #002200; color: {VERDE}; text-style: bold; }}
DataTable > .datatable--cursor {{ background: #00ff41 30%; color: #ffffff; text-style: bold; }}
DataTable > .datatable--hover {{ background: #003300; }}
Footer {{ background: #001a00; color: {VERDE}; }}

Formulario, Confirmar {{ align: center middle; background: #000000 70%; }}
#dialogo {{
    width: 76; height: auto; max-height: 90%; padding: 1 2;
    border: double {VERDE}; background: #000000;
}}
#dlg_titulo {{ text-style: bold; color: #000000; background: {VERDE}; padding: 0 1; margin-bottom: 1; }}
#dialogo Label {{ color: {VERDE_OSC}; margin-top: 1; }}
#dialogo Input {{ background: #001a00; color: {VERDE}; border: tall {VERDE_OSC}; }}
#dialogo Input:focus {{ border: tall {VERDE}; }}
#dlg_error {{ color: {ROJO}; height: auto; margin-top: 1; }}
#dlg_ayuda {{ color: {VERDE_OSC}; margin-top: 1; }}
"""


# ───────────────────────────── widgets ─────────────────────────────

class Grafico(Widget):
    """Gráfica de bloques que se adapta al tamaño del panel."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.valores: list[float] = []
        self.pie = ""

    def poner(self, valores: list[float], pie: str = "") -> None:
        self.valores = valores
        self.pie = pie
        self.refresh()

    def render(self):
        ancho, alto = self.size.width, self.size.height
        t = grafico(self.valores, ancho, max(1, alto - 1))
        if self.valores and len(self.valores) > 1:
            ini, fin = self.valores[0], self.valores[-1]
            var = (fin / ini - 1) * 100 if ini else 0
            t.append("\n")
            t.append(f"{' ' * 9}Δ {pct(var)} {flecha(var)}", style=color(var))
            if self.pie:
                t.append(f"   {self.pie}", style=VERDE_OSC)
        return t


class TablaPosiciones(DataTable):
    """Tabla que permite reordenar filas arrastrándolas con el ratón."""

    class Mover(Message):
        def __init__(self, origen: int, destino: int):
            super().__init__()
            self.origen = origen
            self.destino = destino

    def __init__(self, **kw):
        super().__init__(**kw)
        self._arrastre: int | None = None

    def on_mouse_down(self, evento) -> None:
        fila = self.hover_coordinate.row
        if evento.button == 1 and 0 <= fila < self.row_count:
            self._arrastre = fila
            self.capture_mouse()

    def on_mouse_up(self, evento) -> None:
        if self._arrastre is None:
            return
        self.release_mouse()
        origen, self._arrastre = self._arrastre, None
        destino = self.hover_coordinate.row
        if 0 <= destino < self.row_count and destino != origen:
            self.post_message(self.Mover(origen, destino))


class Formulario(ModalScreen):
    """Ventana emergente con campos de texto. Devuelve dict o None."""

    BINDINGS = [Binding("escape", "cancelar", "Cancelar")]

    def __init__(self, titulo: str, campos: list[dict]):
        super().__init__()
        self.titulo = titulo
        self.campos = campos

    def compose(self) -> ComposeResult:
        with Vertical(id="dialogo"):
            yield Static(f"▓▒░ {self.titulo}", id="dlg_titulo")
            for c in self.campos:
                yield Label(c["etiqueta"])
                yield Input(value=str(c.get("valor", "")), placeholder=c.get("ayuda", ""),
                            id=f"f_{c['id']}")
            yield Static("", id="dlg_error")
            yield Static("\\[ENTER] siguiente / aceptar    \\[ESC] cancelar", id="dlg_ayuda")

    def on_mount(self) -> None:
        self.query(Input).first().focus()

    def on_input_submitted(self, evento: Input.Submitted) -> None:
        entradas = list(self.query(Input))
        i = entradas.index(evento.input)
        if i < len(entradas) - 1:
            entradas[i + 1].focus()
        else:
            self.enviar()

    def enviar(self) -> None:
        res = {}
        for c in self.campos:
            v = self.query_one(f"#f_{c['id']}", Input).value.strip()
            if not v and c.get("obligatorio", True):
                self.error(f"Falta: {c['etiqueta']}")
                return
            if c.get("fecha"):
                try:
                    v = None if (not v and c.get("vacio_nada")) else D.fecha(v)
                except ValueError as e:
                    self.error(f"{c['etiqueta']}: {e}")
                    return
            elif v and c.get("numero"):
                try:
                    v = D.num(v)
                except ValueError:
                    self.error(f"Número no válido en: {c['etiqueta']}")
                    return
                if v < 0 or (v == 0 and not c.get("cero_ok")):
                    self.error(f"Debe ser mayor que 0: {c['etiqueta']}")
                    return
            res[c["id"]] = v
        self.dismiss(res)

    def error(self, msg: str) -> None:
        self.query_one("#dlg_error", Static).update(f"!! {msg}")

    def action_cancelar(self) -> None:
        self.dismiss(None)


class Confirmar(ModalScreen):
    BINDINGS = [
        Binding("s", "si", "Sí"),
        Binding("y", "si", "Sí", show=False),
        Binding("n", "no", "No"),
        Binding("escape", "no", "No", show=False),
    ]

    def __init__(self, pregunta: str):
        super().__init__()
        self.pregunta = pregunta

    def compose(self) -> ComposeResult:
        with Vertical(id="dialogo"):
            yield Static("▓▒░ CONFIRMAR", id="dlg_titulo")
            yield Static(self.pregunta)
            yield Static("\\[S] sí    \\[N] no", id="dlg_ayuda")

    def action_si(self) -> None:
        self.dismiss(True)

    def action_no(self) -> None:
        self.dismiss(False)


# ───────────────────────────── app ─────────────────────────────

class CarteraApp(App):
    CSS = CSS
    TITLE = "CARTERA//TERMINAL"
    BINDINGS = [
        Binding("a", "anadir", "Añadir"),
        Binding("e", "editar", "Editar"),
        Binding("c", "efectivo", "Efectivo"),
        Binding("v", "vender", "Vender"),
        Binding("d", "borrar", "Borrar"),
        Binding("p", "precio_manual", "Precio manual"),
        Binding("b", "buscar", "Buscar"),
        Binding("shift+up", "mover(-1)", "Subir", show=False),
        Binding("shift+down", "mover(1)", "Bajar", show=False),
        Binding("g", "rango", "Rango"),
        Binding("x", "objetivo", "Gráf. activo/cartera"),
        *[Binding(r["tecla"], f"rango({i})", r["id"], show=False) for i, r in enumerate(RANGOS)],
        Binding("r", "refrescar", "Refrescar"),
        Binding("o", "operaciones", "Operaciones"),
        Binding("h", "horarios", "Horarios"),
        Binding("f", "filtro", "Filtro tarta", show=False),
        Binding("t", "tarta", "Tarta grande", show=False),
        Binding("q", "quit", "Salir"),
    ]

    def __init__(self):
        super().__init__()
        self.datos = D.cargar()
        self.cache: dict = {}
        self.fx: dict = {}
        self.mercado: dict = {}
        self.sel: str | None = None
        self.rango_a = 3          # gráfica del activo: 3M
        self.rango_c = 3          # gráfica de la cartera: 3M
        self.objetivo = 0         # a qué gráfica afectan las teclas 0-9 / g
        self.extra: dict = {}     # (simbolo, fuente) -> histórico de rangos especiales
        self.extra_t: dict = {}
        self.pidiendo: set = set()
        self.ver_horarios = False
        self.filtro_dist = 0      # distribución: TODO / ACCIONES / FONDOS
        self.tarta_grande = False
        self.ultima: datetime | None = None
        self.cuenta = 3
        self.cargando = False
        self.cinta_txt = "  ░▒▓ CARTERA//TERMINAL ▓▒░  ESTABLECIENDO ENLACE CON LOS MERCADOS...  "
        self.cinta_pos = 0

    # ── montaje ──
    def compose(self) -> ComposeResult:
        yield Static(id="cabecera")
        with Horizontal(id="fila1"):
            yield Static(id="resumen", classes="panel")
            yield Static(id="mercado", classes="panel")
            yield Static(id="sistema", classes="panel")
        with Horizontal(id="fila2"):
            yield TablaPosiciones(id="tabla", classes="panel", cursor_type="row")
            yield Static(id="reparto", classes="panel")
        with Horizontal(id="fila3"):
            yield Grafico(id="graf_activo", classes="panel")
            yield Grafico(id="graf_cartera", classes="panel")
            yield RichLog(id="log", classes="panel", markup=True, wrap=True, max_lines=500)
        yield Static(id="cinta")
        yield Footer()

    def on_mount(self) -> None:
        # referencias fijas: con una ventana emergente abierta, query_one buscaría en ella
        self.w = {w.id: w for w in self.screen.query("*") if w.id}
        titulos = {
            "#resumen": "\\[ RESUMEN ]", "#mercado": "\\[ MERCADO ]", "#sistema": "\\[ SISTEMA ]",
            "#tabla": "\\[ POSICIONES ]", "#reparto": "\\[ DISTRIBUCIÓN ]",
            "#graf_activo": "\\[ ACTIVO ]", "#graf_cartera": "\\[ CARTERA ]", "#log": "\\[ LOG ]",
        }
        for sel, tit in titulos.items():
            self.query_one(sel).border_title = tit
        tabla = self.w["tabla"]
        for col in ("TICKER", "NOMBRE", "MERCADO", "CANT.", "P.MEDIO", "PRECIO", "DÍA",
                    "VALOR €", "G/P €", "G/P %", "PESO"):
            tabla.add_column(col, key=col)
        tabla.focus()

        arranque = [
            "[b]>> INICIANDO CARTERA//TERMINAL v" + __version__ + "[/]",
            "cargando módulos......... [b]OK[/]",
            f"leyendo {D.ruta_datos()} ... [b]OK[/]",
            f"{len(self.datos['posiciones'])} posiciones descifradas",
            "abriendo canal con YAHOO FINANCE ...",
        ]
        for i, linea in enumerate(arranque):
            self.set_timer(0.15 * i, lambda l=linea: self.escribir(l))
        if D.remoto():
            url = D.remoto()[0]
            if self.datos.get("_sin_conexion"):
                self.set_timer(0.9, lambda: self.escribir(
                    f"[{ROJO}]!! sin conexión con {url}: copia local, SOLO LECTURA[/]"))
            else:
                self.set_timer(0.9, lambda: self.escribir(f"enlace con el servidor {url} ... [b]OK[/]"))
        if not self.datos["posiciones"]:
            self.set_timer(1.0, lambda: self.escribir(
                "[b]cartera vacía[/] → pulsa [reverse] a [/] para añadir tu primera compra"))

        self.redibujar()
        self.set_interval(1, self.tick)
        self.set_interval(0.12, self.mover_cinta)

    def check_action(self, action, parameters):
        # con una ventana emergente abierta, las teclas del panel principal no hacen nada
        if isinstance(self.screen, ModalScreen) and action in {
            "anadir", "editar", "efectivo", "vender", "borrar", "mover", "precio_manual", "buscar", "rango", "objetivo",
            "refrescar", "operaciones", "horarios", "filtro", "tarta", "quit"}:
            return False
        return True

    # ── utilidades ──
    def escribir(self, msg: str) -> None:
        hora = datetime.now().strftime("%H:%M:%S")
        self.w["log"].write(Text.from_markup(f"[{VERDE_OSC}]{hora}[/] {msg}"))

    def pos(self, simbolo: str | None):
        for p in self.datos["posiciones"]:
            if p["simbolo"] == simbolo:
                return p
        return None

    def guardar(self) -> None:
        try:
            D.guardar(self.datos)
        except D.Conflicto:
            # alguien (el móvil) cambió la cartera: se recarga la del servidor
            self.datos = D.cargar()
            self.escribir(f"[{ROJO}]!! la cartera cambió desde el móvil: recargada. "
                          f"Repite la última operación.[/]")
            self.redibujar()
        except OSError as e:
            self.escribir(f"[{ROJO}]!! error guardando: {e}[/]")

    # ── temporizadores ──
    def tick(self) -> None:
        ahora = datetime.now()
        g = Table.grid(expand=True)
        g.add_column(justify="left")
        g.add_column(justify="right")
        estado = "SYNC…" if self.cargando else ("ONLINE" if self.ultima else "STANDBY")
        izq = Text()
        izq.append(" ▓▒░ CARTERA//TERMINAL ░▒▓", style="bold")
        izq.append(f"  :: LINK YAHOO [{estado}] ::")
        tot = getattr(self, "tot", None)
        if tot and tot.get("valor"):
            izq.append(f"  CARTERA {eur(tot['valor'])} € ")
            izq.append(f"{flecha(tot['hoy'])} {pct(tot['hoyp'])}", style=f"bold {color(tot['hoy'])}")
        if self.size.width < 150 or self.size.height < 40:
            izq.append(f"  VENTANA PEQUEÑA {self.size.width}x{self.size.height} · AMPLÍALA",
                       style=f"bold {ROJO}")
        g.add_row(
            izq,
            Text(ahora.strftime("%a %d/%m/%Y  %H:%M:%S ")),
        )
        self.w["cabecera"].update(g)

        if not self.cargando:
            self.cuenta -= 1
            if self.cuenta <= 0:
                self.action_refrescar()
        self.pintar_sistema()

    def mover_cinta(self) -> None:
        txt = self.cinta_txt
        if not txt:
            return
        ancho = self.w["cinta"].size.width or 80
        self.cinta_pos = (self.cinta_pos + 1) % len(txt)
        rep = (txt * (ancho // len(txt) + 2))[self.cinta_pos:self.cinta_pos + ancho]
        self.w["cinta"].update(rep)

    # ── red ──
    def action_refrescar(self) -> None:
        if self.cargando:
            return
        self.cargando = True
        self.cuenta = AUTO_SEG
        simbolos = [p["simbolo"] for p in self.datos["posiciones"]
                    if p.get("precio_manual") is None and not D.es_efectivo(p)]
        monedas = [p.get("moneda") for p in self.datos["posiciones"] if p.get("moneda")]
        self.escribir(f"⟳ sincronizando {len(simbolos)} activos + mercado...")
        self.cargar_precios(simbolos, monedas)

    @work(thread=True, exclusive=True, group="red")
    def cargar_precios(self, simbolos: list[str], monedas: list[str]) -> None:
        cache, errores, mercado, fx = {}, [], {}, {}

        def una(sim, rango="1y"):
            try:
                return sim, P.cotizacion(sim, rango), None
            except Exception as e:  # noqa: BLE001
                return sim, None, str(e)

        with ThreadPoolExecutor(max_workers=8) as ex:
            for sim, res, err in ex.map(una, simbolos):
                if res:
                    cache[sim] = res
                else:
                    errores.append((sim, err))
            for sim, res, _ in ex.map(lambda s: una(s, "5d"), [m[0] for m in MERCADO]):
                if res:
                    mercado[sim] = res
            divisas = {c["moneda"] for c in cache.values()} | set(monedas)
            divisas = [m for m in divisas if m and m != D.BASE]
            for sim, res, err in ex.map(lambda m: una(f"{m}{D.BASE}=X", "5d"), divisas):
                if res:
                    fx[sim[:3]] = res["precio"]
                else:
                    errores.append((sim, err))
        remotos = None
        if D.remoto():
            try:
                remotos = D.cargar()
            except Exception:  # noqa: BLE001
                remotos = None
        self.call_from_thread(self.aplicar, cache, fx, mercado, errores, remotos)

    def aplicar(self, cache, fx, mercado, errores, remotos=None) -> None:
        self.cargando = False
        # cambios hechos desde el móvil: se recogen si no hay una ventana emergente abierta
        if (remotos and not remotos.get("_sin_conexion")
                and remotos.get("_version") != self.datos.get("_version")
                and not isinstance(self.screen, ModalScreen)):
            self.datos = remotos
            self.escribir("⇣ cambios recibidos del servidor (móvil)")
        self.cache.update(cache)
        self.fx.update(fx)
        if mercado:
            self.mercado = mercado
        cambios = False
        for p in self.datos["posiciones"]:
            c = cache.get(p["simbolo"])
            if c:
                if not p.get("nombre") and c["nombre"]:
                    p["nombre"] = c["nombre"]; cambios = True
                if p.get("moneda") != c["moneda"]:
                    p["moneda"] = c["moneda"]; cambios = True
        if cambios:
            self.guardar()
        for sim, err in errores:
            self.escribir(f"[{ROJO}]!! {sim}: {err}[/]")
        if not cache and not mercado:
            self.escribir(f"[{ROJO}]!! sin conexión con el mercado. Reintento en {AUTO_SEG}s[/]")
        else:
            self.ultima = datetime.now()
            self.escribir(f"✓ sync OK · {len(cache)} activos · {len(mercado)} índices")
        self.redibujar()

    # ── pintado ──
    def redibujar(self) -> None:
        filas, tot = D.valorar(self.datos, self.cache, self.fx)
        self.pintar_resumen(tot)
        self.pintar_tabla(filas)
        self.tot = tot
        tabla = self.w["tabla"]
        tono = "#00ff41" if tot["hoy"] >= 0 else "#ff3b3b"
        tabla.border_subtitle = (f"{len(filas)} activos · [b]{eur(tot['valor'])} €[/b] · "
                                 f"día [b {tono}]{flecha(tot['hoy'])} {pct(tot['hoyp'])} "
                                 f"({eur(tot['hoy'], signo=True)} €)[/]")
        self.pintar_reparto(filas)
        self.pintar_mercado()
        self.pintar_graficos()
        self.pintar_sistema()
        self.construir_cinta(filas)

    def pintar_resumen(self, tot) -> None:
        t = Text()
        t.append("  VALOR TOTAL   ", style=VERDE_OSC)
        t.append(f"{eur(tot['valor'])} €\n", style=f"bold {VERDE}")
        t.append("  INVERTIDO     ", style=VERDE_OSC)
        t.append(f"{eur(tot['coste'])} €\n")
        t.append("  GANANCIA      ", style=VERDE_OSC)
        t.append(f"{eur(tot['pl'], signo=True)} €  ({pct(tot['plp'])}) {flecha(tot['pl'])}\n",
                 style=f"bold {color(tot['pl'])}")
        hoy = datetime.now().date().isoformat()
        if tot.get("sesion") and tot["sesion"] != hoy:
            # mercado cerrado: lo que se muestra es la variación de la última sesión
            d = datetime.strptime(tot["sesion"], "%Y-%m-%d")
            dias = ["LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM"]
            etiqueta = f"{dias[d.weekday()]} {d.strftime('%d/%m')}"
        else:
            etiqueta = "HOY"
        t.append(f"  {etiqueta:<14}", style=VERDE_OSC)
        t.append(f"{eur(tot['hoy'], signo=True)} €  ({pct(tot['hoyp'])}) {flecha(tot['hoy'])}\n",
                 style=color(tot["hoy"]))
        if tot.get("efectivo"):
            t.append("  EFECTIVO      ", style=VERDE_OSC)
            t.append(f"{eur(tot['efectivo'])} €\n")
        t.append("  REALIZADO     ", style=VERDE_OSC)
        t.append(f"{eur(tot['realizado'], signo=True)} €", style=color(tot["realizado"]))
        if tot["sin_precio"]:
            t.append(f"\n  !! {tot['sin_precio']} sin precio (usa [p])", style=ROJO)
        self.w["resumen"].update(t)

    def pintar_tabla(self, filas) -> None:
        tabla = self.w["tabla"]
        tabla.clear()

        def r(texto, estilo=VERDE):
            return Text(texto, style=estilo, justify="right")

        for f in filas:
            p = f["p"]
            if D.es_efectivo(p):
                mon = p.get("moneda") or D.BASE
                tabla.add_row(
                    Text(p["simbolo"], style=f"bold {VERDE}"),
                    Text((p.get("nombre") or "efectivo")[:14], style=VERDE_OSC),
                    Text("$ efectivo", style=VERDE_OSC),
                    r(f"{eur(p['cantidad'])} {mon}"), r("—", VERDE_OSC), r("—", VERDE_OSC),
                    r("—", VERDE_OSC), r(eur(f["valor"]), f"bold {VERDE}"),
                    r("—", VERDE_OSC), r("—", VERDE_OSC),
                    r(pct(f["peso"], signo=False), VERDE_OSC),
                    key=p["simbolo"],
                )
                continue
            manual = p.get("precio_manual") is not None
            tabla.add_row(
                Text(p["simbolo"], style=f"bold {VERDE}"),
                Text((p.get("nombre") or "—")[:14], style=VERDE_OSC),
                self.celda_mercado(p),
                r(eur(p["cantidad"], 4).rstrip("0").rstrip(",")),
                r(eur(p["precio_medio"], 3)),
                r(("✎" if manual else "") + (eur(f["precio"], 3) if f["precio"] else "—")
                  + f" {f['moneda'] if f['moneda'] != D.BASE else ''}".rstrip()),
                r(f"{flecha(f['hoyp'])} {pct(f['hoyp'])}", color(f["hoyp"])),
                r(eur(f["valor"]), f"bold {VERDE}"),
                r(eur(f["pl"], signo=True), color(f["pl"])),
                r(pct(f["plp"]), color(f["plp"])),
                r(pct(f["peso"], signo=False), VERDE_OSC),
                key=p["simbolo"],
            )
        if filas:
            idx = next((i for i, f in enumerate(filas) if f["p"]["simbolo"] == self.sel), 0)
            self.sel = filas[idx]["p"]["simbolo"]
            tabla.move_cursor(row=idx)
        else:
            self.sel = None

    # ── mercado abierto / cerrado ──
    ICONOS = {"abierto": ("●", VERDE), "pre": ("◐", "#c8ff4d"), "post": ("◐", "#c8ff4d"),
              "cerrado": ("○", "#2a6b38")}

    def celda_mercado(self, p) -> Text:
        c = self.cache.get(p["simbolo"])
        estado, texto = D.estado_mercado(c)
        if not estado:
            return Text("—", style=VERDE_OSC)
        icono, tono = self.ICONOS[estado]
        t = Text()
        t.append(f"{icono} {c.get('bolsa', '')[:6]:<6} ", style=f"bold {tono}")
        t.append(texto, style=tono if estado != "abierto" else VERDE_OSC)
        return t

    def resumen_mercados(self) -> str:
        bolsas = {}
        for p in self.datos["posiciones"]:
            c = self.cache.get(p["simbolo"])
            estado, _ = D.estado_mercado(c)
            if estado:
                bolsas[c.get("bolsa")] = estado
        if not bolsas:
            return "—"
        return f"{sum(e == 'abierto' for e in bolsas.values())}/{len(bolsas)} abiertos"

    def action_horarios(self) -> None:
        self.ver_horarios = not self.ver_horarios
        self.redibujar()

    def pintar_horarios(self) -> None:
        panel = self.w["reparto"]
        panel.border_title = "\\[ HORARIOS · HORA ESPAÑA ]"
        ancho = max(12, (panel.size.width or 40) - 16)
        ahora = time.time()
        hoy = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

        def col(ts):  # posición en la barra de 24 h según la hora local
            d = datetime.fromtimestamp(ts)
            return int((d.hour * 60 + d.minute) / 1440 * ancho)

        t = Text()
        cab = [" "] * (ancho + 2)
        for k, etq in enumerate(("00", "06", "12", "18")):
            pos = 2 + k * ancho // 4
            cab[pos:pos + 2] = etq
        t.append("".join(cab[:ancho + 2]) + "\n", style=VERDE_OSC)
        vistos = {}
        for p in self.datos["posiciones"]:
            c = self.cache.get(p["simbolo"])
            if c and c.get("horario", {}).get("regular") and c.get("bolsa") not in vistos:
                vistos[c["bolsa"]] = c
        abiertos = 0
        ahora_col = int(((ahora - hoy.timestamp()) % 86400) / 86400 * ancho)
        for bolsa, c in vistos.items():
            estado, texto = D.estado_mercado(c, ahora)
            abiertos += estado == "abierto"
            icono, tono = self.ICONOS[estado]
            barra = ["·"] * ancho
            for k, simbolo in (("pre", "─"), ("post", "─"), ("regular", "━")):
                ini_fin = c["horario"].get(k)
                if ini_fin and ini_fin[0] != ini_fin[1]:
                    a, b = col(ini_fin[0]), col(ini_fin[1])
                    rango = range(a, b) if a <= b else list(range(a, ancho)) + list(range(0, b))
                    for i in rango:
                        barra[i] = simbolo
            t.append(f"{icono} {bolsa[:6]:<6} ", style=f"bold {tono}")
            reg = c["horario"]["regular"]
            t.append(f"{D.hora(reg[0])}-{D.hora(reg[1])}\n", style=VERDE_OSC)
            linea = Text("  ")
            for i, ch in enumerate(barra):
                if i == ahora_col:
                    linea.append("│", style="bold #ffffff")
                else:
                    linea.append(ch, style=tono if ch != "·" else "#0f5a20")
            t.append_text(linea)
            t.append(f"  {texto}\n", style=tono)
        if not vistos:
            t = Text("\n  ░░ SIN DATOS ░░", style=VERDE_OSC)
        else:
            t.append(f"\n{abiertos} de {len(vistos)} mercados abiertos · │ = ahora", style=VERDE_OSC)
        panel.update(t)

    FILTROS = ["TODO", "ACCIONES", "FONDOS"]

    def pintar_reparto(self, filas) -> None:
        if self.ver_horarios:
            self.pintar_horarios()
            return
        panel = self.w["reparto"]
        filtro = self.FILTROS[self.filtro_dist]
        panel.border_title = f"\\[ DISTRIBUCIÓN · {filtro} ]"
        panel.border_subtitle = "f filtro · t tarta grande"

        def es_fondo(f):
            return D.norm_tipo(f["p"].get("tipo")) in ("fondo", "etf")

        sel = [f for f in filas if f["valor"]]
        if filtro == "ACCIONES":
            sel = [f for f in sel if not es_fondo(f) and not D.es_efectivo(f["p"])]
        elif filtro == "FONDOS":
            sel = [f for f in sel if es_fondo(f)]
        total = sum(f["valor"] for f in sel)
        if not total:
            panel.update(Text(f"\n  ░░ SIN {filtro} ░░", style=VERDE_OSC))
            return
        activos = sorted(((f, f["valor"] / total * 100) for f in sel), key=lambda x: -x[1])
        colores = [PALETA[i] if i < len(PALETA) - 1 or len(activos) <= len(PALETA) else OTROS
                   for i in range(len(activos))]
        ancho_panel = (panel.size.width or 30) - 4
        alto_panel = (panel.size.height or 20) - 2
        ancho = max(8, ancho_panel - 16)
        t = Text()
        t.append(f"{eur(total)} € en {len(activos)} posiciones\n", style=VERDE_OSC)

        if self.tarta_grande:
            # leyenda compacta en pocas líneas y la tarta ocupando el resto
            leyenda = Text()
            linea = 0
            for (f, w), col in zip(activos, colores):
                trozo = f"■ {f['p']['simbolo'][:9]} {w:4.1f}%  ".replace(".", ",")
                if linea + len(trozo) > ancho_panel:
                    leyenda.append("\n")
                    linea = 0
                leyenda.append("■ ", style=col)
                leyenda.append(trozo[2:], style=VERDE_OSC)
                linea += len(trozo)
            t.append_text(leyenda)
            usadas = t.plain.count("\n") + 1
            t.append("\n\n")
            t.append_text(tarta([(w, c) for (_, w), c in zip(activos, colores)],
                                alto_panel - usadas - 1, ancho_panel))
            panel.update(t)
            return

        tipos: dict[str, float] = {}
        for f, w in activos:
            k = D.norm_tipo(f["p"].get("tipo"))
            tipos[k] = tipos.get(k, 0) + w
        t.append("POR TIPO\n", style=f"bold {VERDE}")
        for tipo, w in sorted(tipos.items(), key=lambda x: -x[1]):
            t.append(f"  {tipo[:7]:<7} ", style=VERDE_OSC)
            t.append(barra(w, ancho), style=VERDE)
            t.append(f" {w:5.1f}%\n".replace(".", ","), style=VERDE_OSC)
        t.append("\nPOR ACTIVO\n", style=f"bold {VERDE}")
        for (f, w), col in list(zip(activos, colores))[:12]:
            t.append("■ ", style=col)
            t.append(f"{f['p']['simbolo'][:7]:<7} ", style=VERDE_OSC)
            t.append(barra(w, ancho), style=col)
            t.append(f" {w:5.1f}%\n".replace(".", ","), style=VERDE_OSC)
        libres = alto_panel - (t.plain.count("\n") + 1)
        if libres >= 4:
            t.append("\n")
            t.append_text(tarta([(w, c) for (_, w), c in zip(activos, colores)],
                                libres - 1, ancho_panel))
        panel.update(t)

    def action_filtro(self) -> None:
        self.filtro_dist = (self.filtro_dist + 1) % len(self.FILTROS)
        if self.ver_horarios:
            self.ver_horarios = False
        self.redibujar()

    def action_tarta(self) -> None:
        self.tarta_grande = not self.tarta_grande
        self.ver_horarios = False
        self.redibujar()

    def pintar_mercado(self) -> None:
        t = Text()
        if not self.mercado:
            t.append("\n  esperando señal...", style=VERDE_OSC)
        for sim, nombre in MERCADO:
            c = self.mercado.get(sim)
            if not c:
                continue
            var = (c["precio"] / c["anterior"] - 1) * 100 if c.get("anterior") else None
            t.append(f" {nombre:<13}", style=VERDE_OSC)
            dec = 4 if sim.endswith("=X") else 2
            t.append(f"{eur(c['precio'], dec):>12} ", style=VERDE)
            t.append(f"{flecha(var)} {pct(var):>8}\n", style=color(var))
        self.w["mercado"].update(t)

    def pintar_sistema(self) -> None:
        t = Text()
        filas = [
            ("ÚLT. SYNC", self.ultima.strftime("%H:%M:%S") if self.ultima else "--:--:--"),
            ("PRÓX. SYNC", "en curso" if self.cargando else f"{max(self.cuenta, 0):>3} s"),
            ("POSICIONES", str(len(self.datos["posiciones"]))),
            ("VENTANA", f"{self.size.width} x {self.size.height}"),
            ("RANGO A/C", f"{RANGOS[self.rango_a]['id']} / {RANGOS[self.rango_c]['id']}"),
            ("0-9 →", OBJETIVOS[self.objetivo]),
            ("MERCADOS", self.resumen_mercados()),
            ("DIVISA BASE", D.BASE),
        ]
        for k, v in filas:
            t.append(f" {k:<12}", style=VERDE_OSC)
            t.append(f"{v}\n", style=VERDE)
        ruido = "".join(random.choice("01") for _ in range(22))
        t.append(f" {ruido}", style="#004d00")
        self.w["sistema"].update(t)

    # ── rangos de las gráficas ──
    def plan_rango(self, i: int, primera: str | None):
        """(desde_ts, fuente, paso). fuente None = histórico diario de 1 año ya descargado."""
        r = RANGOS[i]
        ahora = time.time()
        if "yahoo" in r:
            return 0, (r["id"], r["yahoo"]), r.get("paso")
        if r.get("ytd"):
            return datetime(datetime.now().year, 1, 1).timestamp(), None, None
        if "dias" in r:
            return ahora - r["dias"] * 86400, None, None
        # desde la compra
        if not primera:
            return 0, ("MAX", ("max", "1mo")), None
        desde = datetime.strptime(primera, "%Y-%m-%d").timestamp()
        if desde >= ahora - 360 * 86400:
            return desde, None, None
        return desde, ("COMPRA", ("max", "1wk")), None

    def serie(self, simbolo: str, fuente) -> list:
        if fuente is None:
            return (self.cache.get(simbolo) or {}).get("hist", [])
        return self.extra.get((simbolo, fuente[0]), [])

    def asegurar(self, fuente, simbolos: list[str]) -> None:
        """Descarga en segundo plano el histórico de un rango especial si falta o está viejo."""
        if fuente is None:
            return
        fid, (rango, intervalo) = fuente
        caduca = 60 if intervalo.endswith("m") else 3600
        faltan = [s for s in simbolos
                  if (s, fid) not in self.pidiendo
                  and time.time() - self.extra_t.get((s, fid), 0) > caduca]
        if faltan:
            self.pidiendo.update((s, fid) for s in faltan)
            self.cargar_series(fid, rango, intervalo, faltan)

    @work(thread=True, group="series")
    def cargar_series(self, fid: str, rango: str, intervalo: str, simbolos: list[str]) -> None:
        def una(sim):
            try:
                return sim, P.cotizacion(sim, rango, intervalo)["hist"]
            except Exception:  # noqa: BLE001
                return sim, None

        with ThreadPoolExecutor(max_workers=8) as ex:
            res = dict(ex.map(una, simbolos))
        self.call_from_thread(self.recibir_series, fid, res)

    def recibir_series(self, fid: str, res: dict) -> None:
        ahora = time.time()
        for sim, hist in res.items():
            self.pidiendo.discard((sim, fid))
            self.extra_t[(sim, fid)] = ahora
            if hist:
                self.extra[(sim, fid)] = hist
        self.pintar_graficos()

    def barra_rangos(self, i: int, activa: bool) -> str:
        partes = [f"[reverse]{r['id']}[/]" if j == i else r["id"] for j, r in enumerate(RANGOS)]
        return ("◆ " if activa else "") + " ".join(partes)

    def pintar_graficos(self) -> None:
        ga = self.w["graf_activo"]
        gc = self.w["graf_cartera"]
        ra, rc = RANGOS[self.rango_a]["id"], RANGOS[self.rango_c]["id"]
        ga.border_subtitle = self.barra_rangos(self.rango_a, self.objetivo in (0, 1))
        gc.border_subtitle = self.barra_rangos(self.rango_c, self.objetivo in (0, 2))

        p = self.pos(self.sel)
        if p:
            ga.border_title = f"\\[ {p['simbolo']} · {ra} ]"
            primera = D.primera_compra(p)
            pie = (p.get("moneda") or "") + (f" · desde {D.fecha_es(primera)}" if primera else "")
            if p.get("precio_manual") is not None:
                ga.poner([], "")
            else:
                desde, fuente, _ = self.plan_rango(self.rango_a, primera)
                self.asegurar(fuente, [p["simbolo"]])
                vals = [c for ts, c in self.serie(p["simbolo"], fuente) if ts >= desde]
                ga.poner(vals, pie if vals or fuente is None else "cargando...")
        else:
            ga.border_title = "\\[ ACTIVO ]"
            ga.poner([])

        gc.border_title = f"\\[ CARTERA · {rc} ]"
        fechas = [f for f in (D.primera_compra(x) for x in self.datos["posiciones"]) if f]
        desde, fuente, paso = self.plan_rango(self.rango_c, min(fechas) if fechas else None)
        simbolos = [x["simbolo"] for x in self.datos["posiciones"]
                    if x.get("precio_manual") is None and not D.es_efectivo(x)]
        self.asegurar(fuente, simbolos)
        series = {sim: self.serie(sim, fuente) for sim in simbolos}
        semillas = ({sim: (self.cache.get(sim) or {}).get("anterior") for sim in simbolos}
                    if paso else None)
        gc.poner(D.historial_cartera(self.datos, self.cache, series, self.fx, desde, paso, semillas),
                 "€")

    def construir_cinta(self, filas) -> None:
        trozos = []
        for sim, nombre in MERCADO:
            c = self.mercado.get(sim)
            if c and c.get("anterior"):
                var = (c["precio"] / c["anterior"] - 1) * 100
                trozos.append(f"{nombre} {eur(c['precio'])} {flecha(var)}{pct(var)}")
        for f in filas:
            if f["hoyp"] is not None:
                trozos.append(f"{f['p']['simbolo']} {eur(f['precio'])} {flecha(f['hoyp'])}{pct(f['hoyp'])}")
        if trozos:
            self.cinta_txt = "   ░   ".join(trozos) + "   ░▒▓   "

    def on_data_table_row_highlighted(self, evento: DataTable.RowHighlighted) -> None:
        if evento.row_key is not None and evento.row_key.value != self.sel:
            self.sel = evento.row_key.value
            self.pintar_graficos()

    def mover_posicion(self, origen: int, destino: int) -> None:
        pos = self.datos["posiciones"]
        if not (0 <= origen < len(pos)) or not (0 <= destino < len(pos)) or origen == destino:
            return
        p = pos.pop(origen)
        pos.insert(destino, p)
        self.sel = p["simbolo"]
        self.guardar()
        self.redibujar()

    def on_tabla_posiciones_mover(self, evento: TablaPosiciones.Mover) -> None:
        self.mover_posicion(evento.origen, evento.destino)
        self.escribir(f"↕ {self.sel} movida a la posición {evento.destino + 1}")

    def action_mover(self, paso: int) -> None:
        """Shift+↑ / Shift+↓: mueve la posición seleccionada."""
        i = next((k for k, x in enumerate(self.datos["posiciones"]) if x["simbolo"] == self.sel), None)
        if i is not None:
            self.mover_posicion(i, i + paso)

    def on_resize(self, _evento) -> None:
        self.call_after_refresh(self.redibujar)

    # ── acciones ──
    def action_rango(self, i: int | None = None) -> None:
        """Teclas 0-9: rango directo. g: siguiente rango."""
        if i is None:
            base = self.rango_a if self.objetivo == 1 else self.rango_c
            i = (base + 1) % len(RANGOS)
        if self.objetivo in (0, 1):
            self.rango_a = i
        if self.objetivo in (0, 2):
            self.rango_c = i
        self.pintar_graficos()
        self.pintar_sistema()

    def action_objetivo(self) -> None:
        self.objetivo = (self.objetivo + 1) % len(OBJETIVOS)
        self.escribir(f"teclas 0-9 → gráfica: {OBJETIVOS[self.objetivo]}")
        self.pintar_graficos()
        self.pintar_sistema()

    def action_anadir(self) -> None:
        campos = [
            {"id": "simbolo", "etiqueta": "Ticker, ISIN o nombre",
             "ayuda": "AAPL · SAN.MC · IE00B4L5Y983 · BTC-EUR"},
            {"id": "cantidad", "etiqueta": "Cantidad (acciones / participaciones)", "numero": True},
            {"id": "precio", "etiqueta": "Precio medio de compra (en la moneda del activo)",
             "numero": True},
            {"id": "fecha", "etiqueta": "Fecha de compra (opcional, vacío = hoy)", "obligatorio": False,
             "fecha": True, "ayuda": "dd/mm/aaaa"},
            {"id": "tipo", "etiqueta": "Tipo (vacío = automático)", "obligatorio": False,
             "ayuda": "accion / fondo / etf / cripto"},
        ]

        def hecho(r):
            if r:
                q = r["simbolo"].strip()
                self.escribir(f"⌕ resolviendo «{q}»...")
                self.resolver_y_anadir(q, r["cantidad"], r["precio"], (r.get("tipo") or "").lower(),
                                       r["fecha"])

        self.push_screen(Formulario("AÑADIR COMPRA", campos), hecho)

    @work(thread=True, group="resolver")
    def resolver_y_anadir(self, q: str, cantidad: float, precio: float, tipo: str,
                          fecha: str) -> None:
        simbolo, info, alternativas = q.upper(), None, []
        if not P.es_isin(q):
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
        self.call_from_thread(self.anadir_posicion, simbolo, cantidad, precio, tipo, info,
                              alternativas, fecha)

    def anadir_posicion(self, simbolo, cantidad, precio, tipo, info, alternativas, fecha) -> None:
        compra = {"fecha": fecha, "cantidad": cantidad, "precio": precio}
        p = self.pos(simbolo)
        if p:
            total = p["cantidad"] + cantidad
            p["precio_medio"] = (p["cantidad"] * p["precio_medio"] + cantidad * precio) / total
            p["cantidad"] = total
            p.setdefault("compras", []).append(compra)
            if tipo:
                p["tipo"] = tipo
            self.escribir(f"+ {simbolo}: ampliada a {eur(total, 4)} · P.medio {eur(p['precio_medio'], 3)}")
        else:
            p = {
                "simbolo": simbolo,
                "nombre": (info or {}).get("nombre", ""),
                "tipo": tipo or (info or {}).get("tipo") or "accion",
                "cantidad": cantidad,
                "precio_medio": precio,
                "moneda": (info or {}).get("moneda", D.BASE),
                "precio_manual": None,
                "compras": [compra],
            }
            self.datos["posiciones"].append(p)
            self.escribir(f"+ [b]{simbolo}[/] añadida · {p['nombre'] or 'sin nombre'}")
        if info:
            self.cache[simbolo] = info
            if info["moneda"] != D.BASE and info["moneda"] not in self.fx:
                self.cuenta = 1  # pedir la divisa cuanto antes
        else:
            self.escribir(f"[{ROJO}]!! {simbolo} sin cotización en Yahoo → pulsa \\[p] para precio manual[/]")
            if len(alternativas) > 1:
                self.escribir("   otras coincidencias: " + ", ".join(a["simbolo"] for a in alternativas[1:5]))
        D.registrar(self.datos, "compra", simbolo, cantidad, precio, {"fecha_compra": fecha})
        self.sel = simbolo
        self.guardar()
        self.redibujar()

    def action_efectivo(self) -> None:
        """Añade o actualiza un saldo de efectivo (por broker y moneda)."""
        sel = self.pos(self.sel)
        actual = sel if sel and D.es_efectivo(sel) else None
        campos = [
            {"id": "broker", "etiqueta": "Dónde está (IBKR, MyInvestor, DEGIRO…)", "obligatorio": False,
             "valor": (actual or {}).get("nombre", "")},
            {"id": "importe", "etiqueta": "Saldo", "numero": True, "cero_ok": True,
             "valor": eur(actual["cantidad"]).replace(".", "") if actual else ""},
            {"id": "moneda", "etiqueta": "Moneda", "valor": (actual or {}).get("moneda", D.BASE)},
        ]

        def hecho(r):
            if not r:
                return
            moneda = r["moneda"].strip().upper()[:3] or D.BASE
            broker = (r.get("broker") or "").strip()
            simbolo = f"CASH-{moneda}" + (f"-{broker.upper().replace(' ', '')[:10]}" if broker else "")
            p = actual or self.pos(simbolo)
            if r["importe"] == 0 and p:
                self.datos["posiciones"].remove(p)
                self.escribir(f"$ {p['simbolo']} eliminado (saldo 0)")
                self.sel = None
            elif p:
                p.update({"simbolo": simbolo, "nombre": broker, "cantidad": r["importe"], "moneda": moneda})
                self.sel = simbolo
                self.escribir(f"$ {simbolo}: saldo {eur(r['importe'])} {moneda}")
            else:
                self.datos["posiciones"].append({
                    "simbolo": simbolo, "nombre": broker, "tipo": "efectivo",
                    "cantidad": r["importe"], "precio_medio": 1.0, "moneda": moneda,
                    "precio_manual": None, "compras": []})
                self.sel = simbolo
                self.escribir(f"$ efectivo añadido: {eur(r['importe'])} {moneda}"
                              + (f" en {broker}" if broker else ""))
            if moneda != D.BASE and moneda not in self.fx:
                self.cuenta = 1  # pedir el cambio de divisa cuanto antes
            self.guardar()
            self.redibujar()

        titulo = f"EFECTIVO {actual['simbolo']}" if actual else "AÑADIR EFECTIVO"
        self.push_screen(Formulario(titulo, campos), hecho)

    def action_editar(self) -> None:
        p = self.pos(self.sel)
        if not p:
            self.escribir("selecciona un activo en la tabla primero")
            return
        if D.es_efectivo(p):
            self.action_efectivo()
            return
        compras = p.get("compras", [])
        primera = D.primera_compra(p)

        def num_txt(x, dec):
            return eur(x, dec).replace(".", "").rstrip("0").rstrip(",")

        campos = [
            {"id": "simbolo", "etiqueta": "Ticker", "valor": p["simbolo"]},
            {"id": "nombre", "etiqueta": "Nombre", "valor": p.get("nombre", ""), "obligatorio": False},
            {"id": "tipo", "etiqueta": "Tipo (accion / fondo / etf / cripto)",
             "valor": p.get("tipo", ""), "obligatorio": False},
            {"id": "cantidad", "etiqueta": "Cantidad", "valor": num_txt(p["cantidad"], 6),
             "numero": True},
            {"id": "precio", "etiqueta": "Precio medio de compra",
             "valor": num_txt(p["precio_medio"], 6), "numero": True},
            {"id": "fecha", "etiqueta": "Fecha de compra (vacío = sin fecha)",
             "valor": D.fecha_es(primera) if primera else "", "obligatorio": False,
             "fecha": True, "vacio_nada": True, "ayuda": "dd/mm/aaaa"},
        ]

        def hecho(r):
            if not r:
                return
            nuevo = r["simbolo"].strip().upper()
            if nuevo != p["simbolo"] and self.pos(nuevo):
                self.escribir(f"[{ROJO}]!! ya tienes {nuevo} en la cartera[/]")
                return
            cambios = []
            if nuevo != p["simbolo"]:
                cambios.append(f"ticker {p['simbolo']}→{nuevo}")
                self.cache.pop(p["simbolo"], None)
                p["simbolo"] = nuevo
                self.sel = nuevo
                self.cuenta = 1  # cotizar el ticker nuevo cuanto antes
            if (r.get("nombre") or "") != p.get("nombre", ""):
                p["nombre"] = r.get("nombre") or ""
                cambios.append("nombre")
            if (r.get("tipo") or "").lower() != p.get("tipo", ""):
                p["tipo"] = (r.get("tipo") or "").lower() or "accion"
                cambios.append("tipo")
            mueve = (abs(r["cantidad"] - p["cantidad"]) > 1e-9
                     or abs(r["precio"] - p["precio_medio"]) > 1e-9)
            if mueve or r["fecha"] != primera:
                if mueve and len(compras) > 1:
                    self.escribir(f"   {len(compras)} compras unificadas en una sola")
                p["cantidad"], p["precio_medio"] = r["cantidad"], r["precio"]
                if len(compras) > 1 and not mueve:
                    # solo cambia la fecha: se aplica a la compra más antigua
                    min(compras, key=lambda c: c.get("fecha") or "")["fecha"] = r["fecha"]
                else:
                    p["compras"] = [{"fecha": r["fecha"], "cantidad": r["cantidad"],
                                     "precio": r["precio"]}]
                cambios.append("cantidad/precio/fecha")
            if not cambios:
                self.escribir("sin cambios")
                return
            self.escribir(f"✎ {p['simbolo']} editada: {', '.join(cambios)}")
            self.guardar()
            self.redibujar()

        self.push_screen(Formulario(f"EDITAR {p['simbolo']}", campos), hecho)

    def action_vender(self) -> None:
        p = self.pos(self.sel)
        if not p:
            self.escribir("selecciona un activo en la tabla primero")
            return
        if D.es_efectivo(p):
            self.escribir("para cambiar el saldo de efectivo usa \\[c] o \\[e]")
            return
        precio, _ = D.precio_actual(p, self.cache)

        def hecho(r):
            if not r:
                return
            cant = min(r["cantidad"], p["cantidad"])
            t = D.tasa(p.get("moneda"), self.fx) or 1.0
            ganancia = (r["precio"] - p["precio_medio"]) * cant * t
            self.datos["realizado"] = self.datos.get("realizado", 0.0) + ganancia
            p["cantidad"] -= cant
            D.consumir_fifo(p, cant)
            D.registrar(self.datos, "venta", p["simbolo"], cant, r["precio"],
                        {"ganancia_eur": round(ganancia, 2)})
            if p["cantidad"] <= 1e-9:
                self.datos["posiciones"].remove(p)
                self.sel = None
            self.escribir(f"- {p['simbolo']}: vendidas {eur(cant, 4)} · resultado "
                          f"[{color(ganancia)}]{eur(ganancia, signo=True)} €[/]")
            self.guardar()
            self.redibujar()

        campos = [
            {"id": "cantidad", "etiqueta": f"Cantidad a vender (tienes {eur(p['cantidad'], 4)})",
             "valor": eur(p["cantidad"], 4).replace(".", ""), "numero": True},
            {"id": "precio", "etiqueta": "Precio de venta",
             "valor": eur(precio, 4).replace(".", "") if precio else "", "numero": True},
        ]
        self.push_screen(Formulario(f"VENDER {p['simbolo']}", campos), hecho)

    def action_borrar(self) -> None:
        p = self.pos(self.sel)
        if not p:
            return

        def hecho(ok):
            if ok:
                self.datos["posiciones"].remove(p)
                self.escribir(f"x {p['simbolo']} eliminada")
                self.sel = None
                self.guardar()
                self.redibujar()

        self.push_screen(Confirmar(
            f"¿Borrar {p['simbolo']} de la cartera?\n(no cuenta como venta; usa \\[v] para vender)"),
            hecho)

    def action_precio_manual(self) -> None:
        p = self.pos(self.sel)
        if not p:
            self.escribir("selecciona un activo en la tabla primero")
            return
        if D.es_efectivo(p):
            self.escribir("el efectivo no tiene precio: usa \\[c] para cambiar el saldo")
            return

        def hecho(r):
            if r is None:
                return
            v = r.get("precio")
            p["precio_manual"] = v if v not in ("", None) else None
            if p["precio_manual"] is None:
                self.escribir(f"✎ {p['simbolo']}: vuelve a precio automático")
                self.cuenta = 1
            else:
                self.escribir(f"✎ {p['simbolo']}: precio manual {eur(v, 4)}")
            self.guardar()
            self.redibujar()

        actual = p.get("precio_manual")
        campos = [{"id": "precio", "etiqueta": "Precio actual (vacío = automático desde Yahoo)",
                   "valor": eur(actual, 4).replace(".", "") if actual else "", "numero": True,
                   "obligatorio": False}]
        self.push_screen(Formulario(f"PRECIO MANUAL {p['simbolo']}", campos), hecho)

    def action_buscar(self) -> None:
        def hecho(r):
            if r:
                self.escribir(f"⌕ buscando «{r['q']}»...")
                self.hacer_busqueda(r["q"])

        self.push_screen(Formulario("BUSCAR ACTIVO",
                                    [{"id": "q", "etiqueta": "Nombre, ticker o ISIN",
                                      "ayuda": "ej: Santander · Vanguard Global Stock · IE00B03HCZ61"}]),
                         hecho)

    @work(thread=True, group="buscar")
    def hacer_busqueda(self, q: str) -> None:
        try:
            res = P.buscar(q)
        except Exception as e:  # noqa: BLE001
            self.call_from_thread(self.escribir, f"[{ROJO}]!! búsqueda fallida: {e}[/]")
            return

        def mostrar():
            if not res:
                self.escribir("sin resultados")
            for a in res:
                self.escribir(f"  [b]{a['simbolo']:<14}[/] {a['nombre'][:30]} "
                              f"[{VERDE_OSC}]{a['tipo']} · {a['mercado']}[/]")
            if res:
                self.escribir("→ copia el ticker y pulsa \\[a] para añadir")

        self.call_from_thread(mostrar)

    def action_operaciones(self) -> None:
        ops = self.datos["operaciones"][-15:]
        if not ops:
            self.escribir("sin operaciones registradas")
            return
        self.escribir("[b]── ÚLTIMAS OPERACIONES ──[/]")
        for o in ops:
            signo = "+" if o["tipo"] == "compra" else "-"
            extra = f" ({eur(o['ganancia_eur'], signo=True)} €)" if "ganancia_eur" in o else ""
            if o.get("fecha_compra"):
                extra += f" · compra {D.fecha_es(o['fecha_compra'])}"
            self.escribir(f"  {o['fecha']} {signo}{o['tipo'][:3].upper()} {o['simbolo']} "
                          f"{eur(o['cantidad'], 4)} @ {eur(o['precio'], 3)}{extra}")


def actualizar() -> None:
    """git pull del repo y reinstala solo si cambian las dependencias."""
    import hashlib
    import subprocess
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    if not (raiz / ".git").exists():
        print(f"{raiz} no es un clon de git. Instala con: git clone https://github.com/svaronam/carteraCMD")
        return
    pyproject = raiz / "pyproject.toml"

    def huella():
        return hashlib.sha1(pyproject.read_bytes()).hexdigest() if pyproject.exists() else ""

    antes = huella()
    print(">> descargando actualizacion...")
    if subprocess.run(["git", "-C", str(raiz), "pull", "--ff-only"]).returncode != 0:
        print("!! git pull ha fallado (¿cambios locales en la carpeta?)")
        return
    if huella() != antes:
        print(">> cambian las dependencias, reinstalando...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", str(raiz)])
    print(">> listo. Escribe: cartera")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] in ("-v", "--version"):
        print(f"cartera {__version__}")
        return
    if len(sys.argv) > 1 and sys.argv[1] == "conectar":
        conectar(sys.argv[2:])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "desconectar":
        try:
            D.ruta_config().unlink()
            print(">> desconectado: el programa vuelve a usar la cartera de este PC")
        except OSError:
            print(">> no estaba conectado a ningún servidor")
        return
    if len(sys.argv) > 1 and sys.argv[1] in ("actualizar", "update", "-u"):
        actualizar()
        return
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print("Uso: cartera              abre el terminal de la cartera (en ventana grande)\n"
              "     cartera --aqui       ábrelo en esta misma ventana, sin cambiar tamaño\n"
              "     cartera actualizar   baja la última versión (git pull)\n"
              "     cartera conectar URL CLAVE   usar la cartera del servidor de la Pi\n"
              "     cartera desconectar  volver a la cartera de este PC\n"
              f"Datos en: {D.ruta_datos()} (cámbialo con la variable CARTERA_DATA)")
        return
    aqui = "--aqui" in sys.argv
    if not aqui and abrir_en_ventana_propia():
        return
    CarteraApp().run()


def conectar(args: list[str]) -> None:
    """cartera conectar http://IP:8797 CLAVE  ->  el PC usa la cartera del servidor de la Pi."""
    import json
    import urllib.error
    if len(args) < 2:
        print("Uso: cartera conectar http://IP-DE-LA-PI:8797 CLAVE")
        return
    url = args[0].rstrip("/")
    if not url.startswith("http"):
        url = "http://" + url
    local = D.cargar() if not D.remoto() else None
    ruta = D.ruta_config()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({"servidor": url, "clave": args[1]}, indent=2), encoding="utf-8")
    try:
        servidor = D._peticion("GET", "/api/datos")
    except urllib.error.HTTPError as e:
        ruta.unlink()
        print("!! clave incorrecta" if e.code == 401 else f"!! el servidor respondió {e.code}")
        return
    except Exception as e:  # noqa: BLE001
        ruta.unlink()
        print(f"!! no puedo conectar con {url}: {e}")
        return
    print(f">> conectado a {url} ({len(servidor.get('posiciones', []))} posiciones en el servidor)")
    if local and local["posiciones"] and not servidor.get("posiciones"):
        envio = {k: v for k, v in local.items() if not k.startswith("_")}
        envio["_forzar"] = True
        D._peticion("PUT", "/api/datos", envio)
        print(f">> subidas tus {len(local['posiciones'])} posiciones de este PC al servidor")
    elif local and local["posiciones"]:
        print(">> el servidor ya tenía cartera: se usa la del servidor (la de este PC no se toca)")
    print(">> listo. A partir de ahora el PC y el móvil comparten la misma cartera.")


def abrir_en_ventana_propia() -> bool:
    """En Windows, si la ventana es pequeña, abre la cartera en una ventana nueva del tamaño
    configurado. Devuelve True si la ha abierto (y esta ventana no debe arrancar el programa)."""
    import os
    import shutil
    import subprocess

    if os.name != "nt":
        return False
    cols, filas = 200, 50
    try:
        import json
        v = None
        for ruta in (D.ruta_config(), D.ruta_datos()):  # "ventana": [200, 50]
            if ruta.exists():
                v = v or json.loads(ruta.read_text(encoding="utf-8")).get("ventana")
        if v:
            cols, filas = int(v[0]), int(v[1])
    except (ValueError, TypeError, IndexError, OSError):
        pass
    actual = shutil.get_terminal_size((0, 0))
    if actual.columns >= cols - 10 and actual.lines >= filas - 5:
        return False  # ya es suficientemente grande
    wt = shutil.which("wt") or shutil.which("wt.exe")
    if not wt:
        posible = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "wt.exe")
        wt = posible if os.path.exists(posible) else None
    if not wt:
        return False  # sin Windows Terminal: se abre aquí mismo, sin tocar el tamaño
    # Windows Terminal no deja redimensionar la ventana: se abre otra con el tamaño bueno.
    # (No se usa "mode con": dentro de Windows Terminal descuadra la pantalla.)
    subprocess.Popen([wt, "-w", "new", "--size", f"{cols},{filas}",
                      "--title", "CARTERA//TERMINAL", "cmd", "/c", "cartera", "--aqui"])
    print(f">> abriendo CARTERA//TERMINAL en una ventana nueva ({cols}x{filas})...")
    return True


if __name__ == "__main__":
    main()
