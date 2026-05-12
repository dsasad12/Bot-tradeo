# ============================================================
#  Bot-Tradeo — Script de instalación para Windows Server 2022
#  Ejecutar como ADMINISTRADOR en PowerShell
#
#  Uso:
#    1. Abre PowerShell como Administrador
#    2. cd C:\Bot-Tradeo\deploy
#    3. .\1-install.ps1 -Domain "tudominio.com"
# ============================================================
param(
    [Parameter(Mandatory=$true)]
    [string]$Domain,

    [string]$InstallDir = "C:\Bot-Tradeo",
    [string]$NginxDir   = "C:\nginx",
    [string]$NssDir     = "C:\nssm",
    [int]   $AppPort    = 8000
)

$ErrorActionPreference = "Stop"
$ProgressPreference    = "SilentlyContinue"

function Write-Step($msg) { Write-Host "`n===  $msg  ===" -ForegroundColor Cyan }
function Write-OK($msg)   { Write-Host "  [OK] $msg"  -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "  [!]  $msg"  -ForegroundColor Yellow }

# ── 1. Verificar ejecución como administrador ──────────────────────────────
Write-Step "Verificando permisos"
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Error "Ejecuta este script como Administrador."
}
Write-OK "Permisos correctos"

# ── 2. Instalar Chocolatey (gestor de paquetes para Windows) ───────────────
Write-Step "Instalando Chocolatey"
if (-not (Get-Command choco -ErrorAction SilentlyContinue)) {
    Set-ExecutionPolicy Bypass -Scope Process -Force
    [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072
    Invoke-Expression ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    Write-OK "Chocolatey instalado"
} else {
    Write-OK "Chocolatey ya está instalado"
}

# ── 3. Instalar Python 3.11 ────────────────────────────────────────────────
Write-Step "Instalando Python 3.11"
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    choco install python311 -y --no-progress
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    Write-OK "Python instalado"
} else {
    $pyver = python --version 2>&1
    Write-OK "Python ya disponible: $pyver"
}

# ── 4. Instalar Git ────────────────────────────────────────────────────────
Write-Step "Instalando Git"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    choco install git -y --no-progress
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
    Write-OK "Git instalado"
} else {
    Write-OK "Git ya disponible"
}

# ── 5. Descargar Nginx para Windows ───────────────────────────────────────
Write-Step "Instalando Nginx para Windows"
$nginxVer = "1.26.2"
$nginxZip = "$env:TEMP\nginx.zip"
if (-not (Test-Path "$NginxDir\nginx.exe")) {
    Invoke-WebRequest "https://nginx.org/download/nginx-$nginxVer.zip" -OutFile $nginxZip
    Expand-Archive $nginxZip -DestinationPath "C:\" -Force
    Rename-Item "C:\nginx-$nginxVer" $NginxDir -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force "$NginxDir\ssl" | Out-Null
    New-Item -ItemType Directory -Force "$NginxDir\ssl\$Domain" | Out-Null
    Write-OK "Nginx $nginxVer instalado en $NginxDir"
} else {
    Write-OK "Nginx ya instalado"
}

# ── 6. Instalar NSSM (gestor de servicios Windows) ────────────────────────
Write-Step "Instalando NSSM"
$nssmZip = "$env:TEMP\nssm.zip"
if (-not (Test-Path "$NssDir\nssm.exe")) {
    Invoke-WebRequest "https://nssm.cc/release/nssm-2.24.zip" -OutFile $nssmZip
    Expand-Archive $nssmZip -DestinationPath $env:TEMP -Force
    New-Item -ItemType Directory -Force $NssDir | Out-Null
    Copy-Item "$env:TEMP\nssm-2.24\win64\nssm.exe" "$NssDir\nssm.exe" -Force
    $envPath = [System.Environment]::GetEnvironmentVariable("Path","Machine")
    if ($envPath -notlike "*$NssDir*") {
        [System.Environment]::SetEnvironmentVariable("Path", "$envPath;$NssDir", "Machine")
    }
    Write-OK "NSSM instalado"
} else {
    Write-OK "NSSM ya disponible"
}

# ── 7. Clonar / actualizar el repositorio del bot ─────────────────────────
Write-Step "Configurando Bot-Tradeo en $InstallDir"
if (-not (Test-Path "$InstallDir\.git")) {
    Write-Warn "Coloca el código del bot en $InstallDir manualmente (git clone o copia directa)"
    New-Item -ItemType Directory -Force $InstallDir | Out-Null
} else {
    Write-OK "Repositorio ya presente"
}
New-Item -ItemType Directory -Force "$InstallDir\logs" | Out-Null

# ── 8. Instalar dependencias Python ───────────────────────────────────────
Write-Step "Instalando dependencias Python"
Set-Location $InstallDir
python -m pip install --upgrade pip --quiet
python -m pip install -r requirements.txt --quiet
Write-OK "Dependencias instaladas"

# ── 9. Copiar y personalizar nginx.conf ───────────────────────────────────
Write-Step "Configurando Nginx"
$nginxConf = Get-Content "$InstallDir\deploy\nginx.conf" -Raw
$nginxConf = $nginxConf -replace "TUDOMINIO\.COM", $Domain
$nginxConf = $nginxConf -replace "C:/Bot-Tradeo", ($InstallDir -replace "\\", "/")
$nginxConf | Set-Content "$NginxDir\conf\nginx.conf" -Encoding UTF8
Write-OK "nginx.conf copiado y configurado para $Domain"

# ── 10. Configurar variables de entorno (.env) ────────────────────────────
Write-Step "Verificando .env"
$envFile = "$InstallDir\.env"
if (-not (Test-Path $envFile)) {
    Copy-Item "$InstallDir\.env.example" $envFile
    # Poner dominio y HTTPS en .env automáticamente
    (Get-Content $envFile) `
        -replace "^DOMAIN=.*",    "DOMAIN=$Domain" `
        -replace "^USE_HTTPS=.*", "USE_HTTPS=true" `
        -replace "^APP_PORT=.*",  "APP_PORT=$AppPort" |
    Set-Content $envFile
    Write-Warn "Edita $envFile con tus claves de API antes de iniciar el bot"
} else {
    Write-OK ".env ya existe"
}

# ── 11. Registrar servicios Windows con NSSM ──────────────────────────────
Write-Step "Registrando servicios Windows"

# Servicio: Bot-Tradeo (waitress)
$pyPath  = (Get-Command python).Source
$svcName = "BotTradeo"
$existing = & nssm status $svcName 2>&1
if ($existing -match "SERVICE_STOPPED|SERVICE_RUNNING|No such service" -and $existing -notmatch "No such service") {
    & nssm stop  $svcName 2>&1 | Out-Null
    & nssm remove $svcName confirm 2>&1 | Out-Null
}
& nssm install $svcName $pyPath
& nssm set $svcName AppDirectory    $InstallDir
& nssm set $svcName AppParameters   "wsgi.py"
& nssm set $svcName DisplayName     "Bot-Tradeo (Waitress)"
& nssm set $svcName Description     "Bot de trading automatizado"
& nssm set $svcName Start           SERVICE_AUTO_START
& nssm set $svcName AppStdout       "$InstallDir\logs\stdout.log"
& nssm set $svcName AppStderr       "$InstallDir\logs\stderr.log"
& nssm set $svcName AppRotateFiles  1
& nssm set $svcName AppRotateBytes  10485760
& nssm set $svcName AppEnvironmentExtra "PYTHONUNBUFFERED=1"
Write-OK "Servicio $svcName registrado"

# Servicio: Nginx
$nginxSvc = "NginxBotTradeo"
$existingNginx = & nssm status $nginxSvc 2>&1
if ($existingNginx -notmatch "No such service") {
    & nssm stop   $nginxSvc 2>&1 | Out-Null
    & nssm remove $nginxSvc confirm 2>&1 | Out-Null
}
& nssm install $nginxSvc "$NginxDir\nginx.exe"
& nssm set $nginxSvc AppDirectory    $NginxDir
& nssm set $nginxSvc AppParameters   "-c conf\nginx.conf"
& nssm set $nginxSvc DisplayName     "Nginx (Bot-Tradeo Proxy)"
& nssm set $nginxSvc Start           SERVICE_AUTO_START
Write-OK "Servicio Nginx registrado"

# ── 12. Firewall — solo abrir puertos si NO se usa Cloudflare Tunnel ─────────
Write-Step "Configurando Firewall"
$useTunnel = $env:CLOUDFLARE_TUNNEL -eq "true"

if (-not $useTunnel) {
    # Modo Nginx+SSL directo: necesita puertos 80 y 443 abiertos
    foreach ($port in @(80, 443)) {
        $ruleName = "BotTradeo-Port-$port"
        if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
            New-NetFirewallRule -DisplayName $ruleName `
                -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow | Out-Null
            Write-OK "Puerto $port abierto (modo Nginx directo)"
        } else {
            Write-OK "Puerto $port ya abierto"
        }
    }
} else {
    Write-OK "Modo Cloudflare Tunnel — puertos 80/443 NO se abren (más seguro)"
    Write-OK "El tunnel usa solo conexiones SALIENTES al puerto 443 de Cloudflare"
}

# ── Resumen final ──────────────────────────────────────────────────────────
Write-Host ""
Write-Host "╔══════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║          Instalación completada correctamente        ║" -ForegroundColor Green
Write-Host "╚══════════════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  PRÓXIMOS PASOS:" -ForegroundColor Yellow
Write-Host "  1. Edita $InstallDir\.env con tus API keys reales"
Write-Host ""
Write-Host "  OPCIÓN A — Cloudflare Tunnel (recomendado, más seguro):" -ForegroundColor Cyan
Write-Host "    · Tu dominio debe usar los nameservers de Cloudflare"
Write-Host "    · Ejecuta: .\cloudflare-tunnel.ps1 -Domain $Domain"
Write-Host "    · Luego:   .\3-start.ps1"
Write-Host ""
Write-Host "  OPCIÓN B — Nginx + SSL directo (sin Cloudflare):" -ForegroundColor DarkYellow
Write-Host "    · Apunta el DNS de '$Domain' a la IP de este servidor"
Write-Host "    · Ejecuta: .\2-ssl.ps1 -Domain $Domain"
Write-Host "    · Luego:   .\3-start.ps1"
Write-Host ""
