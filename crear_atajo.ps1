# Crea un acceso directo en el Escritorio que abre CARTERA//TERMINAL con Ctrl+Alt+C
$tecla = "CTRL+ALT+C"
$escritorio = [Environment]::GetFolderPath("Desktop")
$ruta = Join-Path $escritorio "CARTERA TERMINAL.lnk"

$shell = New-Object -ComObject WScript.Shell
$atajo = $shell.CreateShortcut($ruta)

$wt = Get-Command wt.exe -ErrorAction SilentlyContinue
if ($wt) {
    # Windows Terminal, ventana nueva de tamaño fijo (150x42), nunca maximizada
    $atajo.TargetPath = $wt.Source
    $atajo.Arguments = '-w new --size 150,42 --title "CARTERA//TERMINAL" cmd /c cartera'
} else {
    # cmd clásico
    $atajo.TargetPath = "$env:WINDIR\System32\cmd.exe"
    $atajo.Arguments = "/c title CARTERA//TERMINAL && color 0A && cartera"
    $atajo.WindowStyle = 1   # ventana normal
}
$atajo.WindowStyle = 1   # ventana normal, también para Windows Terminal
$atajo.WorkingDirectory = $env:USERPROFILE
$atajo.Hotkey = $tecla
$atajo.Description = "CARTERA//TERMINAL"
$atajo.IconLocation = "$env:WINDIR\System32\cmd.exe,0"
$atajo.Save()

Write-Host ""
Write-Host "  Acceso directo creado en el Escritorio." -ForegroundColor Green
Write-Host "  Pulsa $tecla en cualquier momento para abrir la cartera." -ForegroundColor Green
Write-Host ""
