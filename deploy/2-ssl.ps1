# ============================================================
#  Bot-Tradeo — Certificado SSL gratuito con Let's Encrypt
#  (win-acme — cliente ACME nativo para Windows)
#
#  Requisitos PREVIOS:
#    - El DNS de tu dominio ya apunta a la IP del VPS
#    - El puerto 80 está abierto (verificado en 1-install.ps1)
#    - Nginx está parado (lo paramos aquí temporalmente)
#
#  Uso:
#    .\2-ssl.ps1 -Domain "tudominio.com" -Email "tu@email.com"
# ============================================================
param(
    [Parameter(Mandatory=$true)]
    [string]$Domain,

    [Parameter(Mandatory=$true)]
    [string]$Email,

    [string]$NginxDir  = "C:\nginx",
    [string]$WacsDir   = "C:\wacs"
)

$ErrorActionPreference = "Stop"
$ProgressPreference    = "SilentlyContinue"

function Write-Step($msg) { Write-Host "`n===  $msg  ===" -ForegroundColor Cyan }
function Write-OK($msg)   { Write-Host "  [OK] $msg"  -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "  [!]  $msg"  -ForegroundColor Yellow }

# ── 1. Verificar DNS antes de continuar ───────────────────────────────────
Write-Step "Verificando resolución DNS de $Domain"
try {
    $resolved = [System.Net.Dns]::GetHostAddresses($Domain) | Select-Object -First 1 -ExpandProperty IPAddressToString
    $myIp     = (Invoke-RestMethod "https://api.ipify.org" -ErrorAction Stop)
    Write-Host "  DNS resuelve a: $resolved"
    Write-Host "  IP del servidor: $myIp"
    if ($resolved -ne $myIp) {
        Write-Warn "¡ATENCIÓN! El DNS aún no apunta a este servidor."
        Write-Warn "Espera a que la propagación DNS se complete antes de pedir el certificado."
        $continue = Read-Host "¿Continuar de todas formas? (s/N)"
        if ($continue -ne "s") { exit 1 }
    } else {
        Write-OK "DNS correcto — $Domain → $myIp"
    }
} catch {
    Write-Warn "No se pudo verificar DNS: $_"
}

# ── 2. Descargar win-acme ─────────────────────────────────────────────────
Write-Step "Instalando win-acme (Let's Encrypt para Windows)"
$wacsExe = "$WacsDir\wacs.exe"
if (-not (Test-Path $wacsExe)) {
    # Obtener última versión disponible
    $wacsZip = "$env:TEMP\wacs.zip"
    $wacsUrl = "https://github.com/win-acme/win-acme/releases/download/v2.2.9.1701/win-acme.v2.2.9.1701.x64.pluggable.zip"
    Invoke-WebRequest $wacsUrl -OutFile $wacsZip
    New-Item -ItemType Directory -Force $WacsDir | Out-Null
    Expand-Archive $wacsZip -DestinationPath $WacsDir -Force
    Write-OK "win-acme descargado en $WacsDir"
} else {
    Write-OK "win-acme ya disponible"
}

# ── 3. Parar Nginx temporalmente (port 80 libre para validación HTTP) ──────
Write-Step "Parando Nginx temporalmente"
$nginxSvc = "NginxBotTradeo"
$status = & nssm status $nginxSvc 2>&1
if ($status -match "RUNNING") {
    & nssm stop $nginxSvc 2>&1 | Out-Null
    Start-Sleep -Seconds 2
    Write-OK "Nginx parado"
} else {
    # Si Nginx no corre como servicio, intentar proceso directo
    Get-Process nginx -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-OK "Proceso Nginx detenido"
}

# ── 4. Preparar directorio ACME challenge bajo Nginx ─────────────────────
$challengeDir = "$NginxDir\html\.well-known\acme-challenge"
New-Item -ItemType Directory -Force $challengeDir | Out-Null

# Servidor HTTP mínimo temporal en Python para responder al challenge ──────
$httpScript = @"
import http.server, socketserver, os
os.chdir(r'$($NginxDir -replace "\\","\\")\html')
with socketserver.TCPServer(('', 80), http.server.SimpleHTTPRequestHandler) as h:
    print('HTTP server listo en puerto 80')
    h.handle_request()
"@
$httpScriptFile = "$env:TEMP\acme_http.py"
$httpScript | Set-Content $httpScriptFile -Encoding UTF8
$httpJob = Start-Process python -ArgumentList $httpScriptFile -PassThru -WindowStyle Hidden

Write-OK "Servidor HTTP temporal iniciado (PID $($httpJob.Id))"
Start-Sleep -Seconds 2

# ── 5. Solicitar certificado con win-acme ─────────────────────────────────
Write-Step "Solicitando certificado SSL para $Domain"
$sslDir     = "$NginxDir\ssl\$Domain"
New-Item -ItemType Directory -Force $sslDir | Out-Null

$wacsArgs = @(
    "--source", "manual",
    "--host", "$Domain,www.$Domain",
    "--validation", "filesystem",
    "--webroot", "$NginxDir\html",
    "--store", "pemfiles",
    "--pemfilespath", $sslDir,
    "--accepttos",
    "--emailaddress", $Email,
    "--nocache"
)

& $wacsExe @wacsArgs
$wacsExit = $LASTEXITCODE

# Parar servidor temporal
Stop-Process -Id $httpJob.Id -Force -ErrorAction SilentlyContinue

if ($wacsExit -ne 0) {
    Write-Error "win-acme falló (código $wacsExit). Verifica que el DNS esté propagado y el puerto 80 accesible."
}

# ── 6. Verificar archivos del certificado ─────────────────────────────────
Write-Step "Verificando certificados"
$certFiles = @("fullchain.pem", "privkey.pem")
foreach ($f in $certFiles) {
    $path = "$sslDir\$f"
    if (Test-Path $path) {
        Write-OK "$f generado correctamente"
    } else {
        Write-Error "No se encontró $path — el certificado no se generó bien."
    }
}

# ── 7. Programar renovación automática (90 días) ──────────────────────────
Write-Step "Programando renovación automática"
$renewScript = @"
cd /d $WacsDir
wacs.exe --renew --nocache
cd /d $NginxDir
nginx.exe -s reload
"@
$renewBat = "$WacsDir\renew.bat"
$renewScript | Set-Content $renewBat -Encoding ASCII

$taskName = "BotTradeo-SSLRenew"
$trigger  = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "03:00"
$action   = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$renewBat`""
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 1)
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -RunLevel Highest

if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
}
Register-ScheduledTask -TaskName $taskName -Trigger $trigger -Action $action `
    -Settings $settings -Principal $principal -Description "Renovación SSL Bot-Tradeo" | Out-Null
Write-OK "Tarea programada: renovación SSL cada lunes a las 3:00 AM"

# ── 8. Reiniciar Nginx con SSL ────────────────────────────────────────────
Write-Step "Iniciando Nginx con SSL"
& nssm start $nginxSvc 2>&1 | Out-Null
Start-Sleep -Seconds 3
$statusNow = & nssm status $nginxSvc 2>&1
if ($statusNow -match "RUNNING") {
    Write-OK "Nginx corriendo con SSL"
} else {
    Write-Warn "Nginx no arrancó. Revisa $NginxDir\logs\error.log"
}

# ── Resumen ────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "╔══════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║           SSL configurado correctamente              ║" -ForegroundColor Green
Write-Host "╚══════════════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  Certificados en: $sslDir" -ForegroundColor Yellow
Write-Host "  Renovación automática: cada lunes 03:00 AM"
Write-Host ""
Write-Host "  SIGUIENTE PASO:"
Write-Host "    .\3-start.ps1"
Write-Host ""
