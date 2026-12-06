# CARTERA//TERMINAL

Revisión de tu cartera de acciones, ETFs, fondos y cripto desde la terminal, en verde y con paneles tipo "hacker".
Precios en tiempo (casi) real desde Yahoo Finance, sin API key.

```
 ▓▒░ CARTERA//TERMINAL ░▒▓  :: LINK YAHOO [ONLINE] ::            sáb 05/12/2026  23:51:07
╭─[ RESUMEN ]──────────╮╭─[ MERCADO ]──────────────╮╭─[ SISTEMA ]──────╮
│ VALOR TOTAL 12.345 € ││ IBEX 35   11.234 ▲ +0,4% ││ ÚLT. SYNC ...    │
╰──────────────────────╯╰──────────────────────────╯╰──────────────────╯
╭─[ POSICIONES ]─────────────────────────────────────╮╭─[ DISTRIBUCIÓN ]╮
│ TICKER  NOMBRE  TIPO  CANT.  P.MEDIO  PRECIO  HOY…  ││ accion ████░░░  │
╰─────────────────────────────────────────────────────╯╰─────────────────╯
╭─[ AAPL · 3M ]──────╮╭─[ CARTERA · 3M ]────╮╭─[ LOG ]────────────────╮
│ gráfica ▂▃▅▇█      ││ gráfica ▃▅▆▇█       ││ ✓ sync OK · 7 activos  │
╰────────────────────╯╰─────────────────────╯╰────────────────────────╯
 IBEX 35 11.234 ▲+0,40%  ░  S&P 500 ...   (cinta que se desplaza)
```

## Instalación (Windows)

Necesitas **Python 3.9 o superior** (marca *Add Python to PATH*) y **Git**.

En PowerShell / Windows Terminal (en el cmd clásico cambia `cd ~` por `cd %USERPROFILE%`):

```
cd ~
git clone https://github.com/svaronam/carteraCMD
cd carteraCMD
instalar.bat
```

Abre una terminal nueva y escribe:

```
cartera
```

## Tamaño de la ventana

Si escribes `cartera` en una ventana pequeña, se abre en una ventana nueva de **200 × 50**. Para cambiar el tamaño, añade en `%USERPROFILE%\.cartera\cartera.json` la línea `"ventana": [180, 45],`. Para abrirla en la misma ventana tal cual: `cartera --aqui`.

## Móvil + PC con los mismos datos (servidor en la Raspberry)

La cartera puede vivir en la Pi (homelab1): el PC y el móvil leen y guardan ahí.

**En la Pi** (por SSH):
```
sudo apt install -y git
cd ~ && git clone https://github.com/svaronam/carteraCMD
bash ~/carteraCMD/pi/instalar_pi.sh
```
Te muestra la dirección y la **clave**. Actualizar el servidor:
```
cd ~/carteraCMD && git pull && sudo systemctl restart cartera
```

**En el PC** (sube tu cartera al servidor la primera vez):
```
cartera conectar http://IP-DE-LA-PI:8797 CLAVE
```
`cartera desconectar` vuelve a usar la cartera del PC. Sin conexión con la Pi, el programa abre la última copia en solo lectura.

**En el móvil**: APK de GitHub Actions (artefacto *Cartera-apk*) o el navegador en `http://IP-DE-LA-PI:8797`. Fuera de casa, con Tailscale.

## Actualizar

```
cartera actualizar
```

Hace `git pull` en la carpeta del programa y solo reinstala si cambian las dependencias. Tus datos (`%USERPROFILE%\.cartera`) no se tocan.

Si el comando no se reconoce: `python -m cartera` desde esta carpeta.
Se ve mejor en **Windows Terminal** (viene con Windows 11) que en el cmd clásico, y a pantalla completa.

## Abrirlo con un atajo de teclado

Doble clic en **`crear_atajo.bat`**: crea un acceso directo en el Escritorio y, desde entonces, **Ctrl + Alt + C** abre la cartera desde cualquier sitio (en Windows Terminal si lo tienes; si no, en el cmd), en una ventana normal.
Por defecto la ventana se abre con **200 × 50 caracteres**. Para otro tamaño: `crear_atajo.bat 180 45` (columnas filas). Para cambiar la combinación: clic derecho en el acceso directo → Propiedades → *Tecla de método abreviado*. No borres el acceso directo del Escritorio, porque Windows solo reconoce el atajo si existe.

## Teclas

| Tecla | Acción |
|---|---|
| `a` | Añadir compra (ticker, ISIN o nombre · cantidad · precio · fecha opcional). Si ya la tienes, recalcula el precio medio y guarda la compra aparte con su fecha |
| `e` | Editar el activo seleccionado: ticker, nombre, tipo, cantidad, precio medio y fecha de compra |
| `c` | Añadir o cambiar un saldo de efectivo (por broker y moneda). Saldo 0 = quitarlo |
| `v` | Vender parte o todo del activo seleccionado (suma al "Realizado") |
| `d` | Borrar el activo seleccionado (sin contar como venta) |
| `p` | Precio manual (para fondos que no estén en Yahoo). Vacío = volver a automático |
| `b` | Buscar un activo por nombre o ISIN para saber su ticker |
| `1`…`9`, `0` | Rango de las gráficas: 1D · 5D · 1M · 3M · 6M · YTD · 1A · 5A · MAX · desde la compra |
| `g` | Siguiente rango |
| `x` | A qué gráfica afectan los rangos: las dos · solo activo · solo cartera (◆ marca cuál) |
| `r` | Refrescar ya (se refresca solo cada 60 s) |
| `o` | Ver las últimas operaciones en el log |
| `f` | Distribución y tarta: todo · solo acciones · solo fondos (los ETF cuentan como fondos) |
| `t` | Tarta grande (ocupa todo el panel, con leyenda compacta) |
| `h` | Panel de horarios de las bolsas en hora de España (vuelve a pulsar para ver la distribución) |
| `Shift + ↑ ↓` o arrastrar con el ratón | Cambiar el orden de las posiciones (se guarda) |
| `↑ ↓` | Moverte por la tabla (la gráfica de la izquierda muestra el activo seleccionado) |
| `q` | Salir |

## Tickers de ejemplo

- Bolsa española: `SAN.MC`, `ITX.MC`, `IBE.MC`, `BBVA.MC`
- EE. UU.: `AAPL`, `MSFT`, `NVDA`
- ETFs europeos: `VWCE.DE`, `IWDA.AS`, `CSPX.AS`
- Fondos: pon el **ISIN** (p. ej. `IE00B03HCZ61`) y el programa busca el código de Yahoo (`0P0000…F`). Si no lo encuentra, se añade igual y le pones el precio con `p`.
- Cripto: `BTC-EUR`, `ETH-EUR`

## Mercado abierto

La columna **MERCADO** indica la bolsa de cada valor: `●` abierto (hasta qué hora), `◐` pre/post-mercado, `○` cerrado (a qué hora abre). Las horas salen en la hora de tu PC.

## Notas

- Todo se convierte a **euros** con el cambio actual. El precio medio se mete en la moneda del activo (dólares para AAPL, etc.), así que la ganancia en € no tiene en cuenta el cambio de divisa del día de compra.
- La gráfica **CARTERA** muestra cuánto habrían valido tus posiciones actuales en cada día del rango.
- Los datos se guardan en `%USERPROFILE%\.cartera\cartera.json` (puedes cambiar la ruta con la variable `CARTERA_DATA`). Es un JSON normal: puedes hacer copia o editarlo a mano.
- Yahoo Finance es una fuente no oficial y gratuita: algún fondo puede ir con un día de retraso o no aparecer.
