"""Gráficas ASCII con bloques y formato de números."""
from __future__ import annotations

from rich.text import Text

VERDE = "#00ff41"
VERDE_OSC = "#008f11"
ROJO = "#ff3b3b"
BLOQUES = " ▁▂▃▄▅▆▇█"


def eur(x: float | None, dec: int = 2, signo: bool = False) -> str:
    if x is None:
        return "—"
    s = f"{x:+,.{dec}f}" if signo else f"{x:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x: float | None, signo: bool = True) -> str:
    return "—" if x is None else eur(x, 2, signo) + "%"


def corto(x: float) -> str:
    a = abs(x)
    if a >= 1_000_000:
        return eur(x / 1_000_000, 1) + "M"
    if a >= 10_000:
        return eur(x / 1_000, 1) + "k"
    if a >= 100:
        return eur(x, 0)
    return eur(x, 2)


def color(x: float | None) -> str:
    if x is None:
        return VERDE_OSC
    return VERDE if x >= 0 else ROJO


def flecha(x: float | None) -> str:
    if x is None:
        return "·"
    return "▲" if x >= 0 else "▼"


def remuestrear(valores: list[float], n: int) -> list[float]:
    if len(valores) <= n:
        return list(valores)
    paso = len(valores) / n
    return [valores[min(len(valores) - 1, int((i + 1) * paso) - 1)] for i in range(n)]


def grafico(valores: list[float], ancho: int, alto: int) -> Text:
    if not valores or ancho < 14 or alto < 2:
        return Text("\n  ░░ SIN SEÑAL ░░", style=VERDE_OSC)
    eje = 9
    v = remuestrear(valores, ancho - eje)
    lo, hi = min(v), max(v)
    rango = (hi - lo) or 1.0
    niveles = [(x - lo) / rango * (alto * 8 - 1) + 1 for x in v]
    tono = VERDE if v[-1] >= v[0] else ROJO
    t = Text()
    for fila in range(alto):
        base = (alto - 1 - fila) * 8
        if fila == 0:
            etq = corto(hi)
        elif fila == alto - 1:
            etq = corto(lo)
        elif fila == alto // 2 and alto > 4:
            etq = corto((hi + lo) / 2)
        else:
            etq = ""
        t.append(etq[:7].rjust(7) + " ┤", style=VERDE_OSC)
        linea = []
        for n in niveles:
            r = n - base
            linea.append("█" if r >= 8 else (BLOQUES[int(r)] if r > 0 else " "))
        t.append("".join(linea), style=tono)
        if fila < alto - 1:
            t.append("\n")
    return t


def barra(porcentaje: float, ancho: int) -> str:
    llenos = porcentaje / 100 * ancho
    entero = int(llenos)
    resto = llenos - entero
    parcial = "▏▎▍▌▋▊▉"[int(resto * 7)] if resto > 0.07 and entero < ancho else ""
    return ("█" * entero + parcial).ljust(ancho, "░")
