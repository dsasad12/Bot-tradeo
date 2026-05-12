# ============================================================
#  Bot-Tradeo — Iniciar / verificar todos los servicios
#  Ejecutar como Administrador
# ============================================================
param(
    [string]$InstallDir = "C:\Bot-Tradeo",
    [string]$NginxDir   = "C:\nginx"
)

function Write-Step($msg) { Write-Host "`n===  $msg  ===" -ForegroundColor Cyan }
function Write-OK($msg)   { Write-Host "  [OK] $msg"  -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "  [!]  $msg"  -ForegroundColor Yellow }
function Write-Fail($msg) { Write-Host "  [X]  $msg"  -ForegroundColor Red }

$services = @{
    "BotTradeo"       = "Bot-Tradeo (Waitress/Python)"
    "NginxBotTradeo"  = "Nginx (Proxy SSL)"
}

# ── Iniciar servicios ──────────────────────────────────────────────────────
Write-Step "Iniciando servicios"
foreach ($svc in $services.GetEnumerator()) {
    $status = & nssm status $svc.Key 2>&1
    if ($status -match "SERVICE_STOPPED") {
        & nssm start $svc.Key 2>&1 | Out-Null
        Start-Sleep -Seconds 2
        $status = & nssm status $svc.Key 2>&1
    }
    if ($status -match "SERVICE_RUNNING") {
        Write-OK "$($svc.Value) — CORRIENDO"
    } else {
        Write-Fail "$($svc.Value) — NO CORRIENDO ($status)"
    }
}

# ── Verificar conectividad local ──────────────────────────────────────────
Write-Step "Verificando respuesta HTTP local"
Start-Sleep -Seconds 3
try {
    $resp = Invoke-WebRequest "http://127.0.0.1:8000" -TimeoutSec 5 -UseBasicParsing -ErrorAction Stop
    Write-OK "Waitress responde — HTTP $($resp.StatusCode)"
} catch {
    Write-Warn "Waitress no responde aún. Revisa logs\stderr.log"
}

# ── Mostrar logs recientes ────────────────────────────────────────────────
Write-Step "Últimas líneas del log del bot"
$logFile = "$InstallDir\logs\bot.log"
if (Test-Path $logFile) {
    Get-Content $logFile -Tail 15
} else {
    Write-Warn "Log no encontrado aún en $logFile"
}

Write-Host ""
Write-Host "╔══════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║              Bot-Tradeo en marcha                    ║" -ForegroundColor Green
Write-Host "╚══════════════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  Comandos útiles:" -ForegroundColor Yellow
Write-Host "    Ver logs:        Get-Content $InstallDir\logs\bot.log -Wait -Tail 50"
Write-Host "    Parar bot:       .\stop.bat"
Write-Host "    Reiniciar bot:   .\restart.bat"
Write-Host "    Estado:          nssm status BotTradeo"
Write-Host ""
