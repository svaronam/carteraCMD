# Crea un acceso directo en el Escritorio que abre CARTERA//TERMINAL con Ctrl+Alt+C
# Uso: crear_atajo.bat              -> ventana de 200 x 50 caracteres
#      crear_atajo.bat 180 45       -> ventana de 180 columnas x 45 filas
param(
    [int]$Columnas = 200,
    [int]$Filas = 50
)
$tecla = "CTRL+ALT+C"
$escritorio = [Environment]::GetFolderPath("Desktop")
$ruta = Join-Path $escritorio "CARTERA TERMINAL.lnk"

$shell = New-Object -ComObject WScript.Shell
$atajo = $shell.CreateShortcut($ruta)

$wt = Get-Command wt.exe -ErrorAction SilentlyContinue
if ($wt) {
    # Windows Terminal: ventana nueva con el tamaño indicado (en caracteres)
    $atajo.TargetPath = $wt.Source
    $atajo.Arguments = "-w new --size $Columnas,$Filas --title `"CARTERA//TERMINAL`" cmd /c cartera --aqui"
} else {
    # cmd clásico: el tamaño se fija con "mode"
    $atajo.TargetPath = "$env:WINDIR\System32\cmd.exe"
    $atajo.Arguments = "/c mode con: cols=$Columnas lines=$Filas && title CARTERA//TERMINAL && color 0A && cartera --aqui"
}
$atajo.WindowStyle = 1   # ventana normal, nunca maximizada
$atajo.WorkingDirectory = $env:USERPROFILE
$atajo.Hotkey = $tecla
$atajo.Description = "CARTERA//TERMINAL"
$atajo.IconLocation = "$env:WINDIR\System32\cmd.exe,0"
$atajo.Save()

Write-Host ""
Write-Host "  Acceso directo creado en el Escritorio ($Columnas x $Filas)." -ForegroundColor Green
Write-Host "  Pulsa $tecla en cualquier momento para abrir la cartera." -ForegroundColor Green
Write-Host ""
