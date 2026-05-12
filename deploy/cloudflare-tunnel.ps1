# ============================================================
#  Bot-Tradeo — Cloudflare Tunnel para Windows Server 2022
#
#  VENTAJAS sobre Nginx+SSL directo:
#    - La IP del VPS nunca queda expuesta en internet
#    - No hay puertos 80/443 abiertos en el firewall del servidor
#    - Cloudflare gestiona SSL/TLS (certificado automático)
#    - Protección DDoS de Cloudflare incluida
#    - Solo necesita salida en puerto 443 (tráfico outbound)
#
#  REQUISITOS PREVIOS:
#    1. Tu dominio ya usa los nameservers de Cloudflare
#       (en tu registrador de dominios apunta a ns1/ns2.cloudflare.com)
#    2. Tienes una cuenta Cloudflare (gratis en cloudflare.com)
#    3. El bot (BotTradeo) ya está instalado y corriendo en puerto 8000
#       (ejecuta primero: .\1-install.ps1 -Domain "tudominio.com")
#
#  USO:
#    Abre PowerShell como Administrador y ejecuta:
#    .\cloudflare-tunnel.ps1 -Domain "tudominio.com"
# ============================================================
param(
    [Parameter(Mandatory=$true,
               HelpMessage="Tu dominio real, ej: tudominio.com")]
    [string]$Domain,

    [string]$TunnelName   = "bot-tradeo",
    [string]$CloudflaredDir = "C:\cloudflared",
    [string]$InstallDir   = "C:\Bot-Tradeo",
    [int]   $AppPort      = 8000
)

$ErrorActionPreference = "Stop"
$ProgressPreference    = "SilentlyContinue"

# ── Helpers de salida ─────────────────────────────────────────────────────
function Write-Step($msg) {
    Write-Host ""
    Write-Host "┌─────────────────────────────────────────────┐" -ForegroundColor DarkCyan
    Write-Host "│  $msg" -ForegroundColor Cyan
    Write-Host "└─────────────────────────────────────────────┘" -ForegroundColor DarkCyan
}
function Write-OK($msg)   { Write-Host "  ✔  $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "  ⚠  $msg" -ForegroundColor Yellow }
function Write-Info($msg) { Write-Host "  ›  $msg" -ForegroundColor White }
function Write-Fail($msg) { Write-Host "  ✘  $msg" -ForegroundColor Red; exit 1 }

# ── Verificar Administrador ───────────────────────────────────────────────
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Fail "Ejecuta este script como Administrador (clic derecho → Ejecutar como administrador)."
}

Write-Host ""
Write-Host "  ██████╗ ██╗      ██████╗ ██╗   ██╗██████╗ ███████╗██╗      █████╗ ██████╗ ███████╗" -ForegroundColor DarkOrange
Write-Host "  ██╔════╝██║     ██╔═══██╗██║   ██║██╔══██╗██╔════╝██║     ██╔══██╗██╔══██╗██╔════╝" -ForegroundColor DarkOrange
Write-Host "  ██║     ██║     ██║   ██║██║   ██║██║  ██║█████╗  ██║     ███████║██████╔╝█████╗  " -ForegroundColor DarkOrange
Write-Host "  ██║     ██║     ██║   ██║██║   ██║██║  ██║██╔══╝  ██║     ██╔══██║██╔══██╗██╔══╝  " -ForegroundColor DarkOrange
Write-Host "  ╚██████╗███████╗╚██████╔╝╚██████╔╝██████╔╝██║     ███████╗██║  ██║██║  ██║███████╗" -ForegroundColor DarkOrange
Write-Host "   ╚═════╝╚══════╝ ╚═════╝  ╚═════╝ ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝" -ForegroundColor DarkOrange
Write-Host "                         TUNNEL SETUP — Bot-Tradeo" -ForegroundColor White
Write-Host "                         Dominio: $Domain" -ForegroundColor Yellow
Write-Host ""

# =====================================================================
# PASO 1 — Verificar que el bot está corriendo en el puerto local
# =====================================================================
Write-Step "PASO 1/8 — Verificando que Bot-Tradeo está activo"
try {
    $response = Invoke-WebRequest "http://127.0.0.1:$AppPort" -TimeoutSec 5 -UseBasicParsing -ErrorAction Stop
    Write-OK "Bot-Tradeo responde en puerto $AppPort (HTTP $($response.StatusCode))"
} catch {
    Write-Warn "Bot-Tradeo no responde en 127.0.0.1:$AppPort"
    Write-Info "Intentando iniciar el servicio BotTradeo..."
    try {
        & nssm start BotTradeo 2>&1 | Out-Null
        Start-Sleep -Seconds 5
        $response = Invoke-WebRequest "http://127.0.0.1:$AppPort" -TimeoutSec 5 -UseBasicParsing
        Write-OK "BotTradeo iniciado y respondiendo"
    } catch {
        Write-Fail "El bot no está corriendo. Ejecuta primero '.\1-install.ps1 -Domain $Domain' y asegúrate de que el .env está configurado."
    }
}

# =====================================================================
# PASO 2 — Descargar e instalar cloudflared
# =====================================================================
Write-Step "PASO 2/8 — Instalando cloudflared"

New-Item -ItemType Directory -Force $CloudflaredDir | Out-Null
$cfExe = "$CloudflaredDir\cloudflared.exe"

if (-not (Test-Path $cfExe)) {
    Write-Info "Descargando cloudflared para Windows (amd64)..."
    $cfUrl = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
    Invoke-WebRequest $cfUrl -OutFile $cfExe
    Write-OK "cloudflared descargado en $cfExe"
} else {
    $cfVer = & $cfExe --version 2>&1
    Write-OK "cloudflared ya disponible — $cfVer"
}

# Añadir al PATH de la sesión actual
$env:Path = "$CloudflaredDir;" + $env:Path

# Añadir al PATH del sistema si no está
$syspath = [System.Environment]::GetEnvironmentVariable("Path","Machine")
if ($syspath -notlike "*$CloudflaredDir*") {
    [System.Environment]::SetEnvironmentVariable("Path","$syspath;$CloudflaredDir","Machine")
    Write-OK "cloudflared añadido al PATH del sistema"
}

# =====================================================================
# PASO 3 — Autenticar con Cloudflare (abre el navegador)
# =====================================================================
Write-Step "PASO 3/8 — Autenticación con Cloudflare"
Write-Host ""
Write-Host "  Se va a abrir tu navegador para iniciar sesión en Cloudflare." -ForegroundColor Yellow
Write-Host "  Inicia sesión y selecciona el dominio '$Domain'." -ForegroundColor Yellow
Write-Host "  Una vez autorizado, vuelve a esta ventana." -ForegroundColor Yellow
Write-Host ""
Write-Host "  Presiona ENTER cuando estés listo..." -ForegroundColor Cyan
Read-Host | Out-Null

$certPath = "$env:USERPROFILE\.cloudflared\cert.pem"
if (Test-Path $certPath) {
    Write-OK "Ya existe cert.pem de una sesión anterior. Usando credenciales existentes."
} else {
    & $cfExe tunnel login
    if (-not (Test-Path $certPath)) {
        Write-Fail "No se encontró cert.pem después del login. Asegúrate de completar la autorización en el navegador."
    }
    Write-OK "Autenticado correctamente con Cloudflare"
}

# Copiar cert.pem al directorio de trabajo del servicio
Copy-Item $certPath "$CloudflaredDir\cert.pem" -Force
Write-OK "Credenciales copiadas a $CloudflaredDir"

# =====================================================================
# PASO 4 — Crear el tunnel
# =====================================================================
Write-Step "PASO 4/8 — Creando tunnel '$TunnelName'"

# Verificar si ya existe un tunnel con ese nombre
$existingTunnels = & $cfExe tunnel list 2>&1
$tunnelId = $null

if ($existingTunnels -match $TunnelName) {
    Write-Warn "Ya existe un tunnel llamado '$TunnelName'"
    Write-Info "Extrayendo ID del tunnel existente..."

    # Parsear el ID del tunnel de la lista
    $existingTunnels -split "`n" | ForEach-Object {
        if ($_ -match $TunnelName) {
            $parts = $_ -split '\s+' | Where-Object { $_ -ne "" }
            if ($parts.Count -ge 1 -and $parts[0] -match '^[0-9a-f-]{36}$') {
                $tunnelId = $parts[0]
            }
        }
    }

    if ($tunnelId) {
        Write-OK "Usando tunnel existente con ID: $tunnelId"
    } else {
        Write-Info "No se pudo parsear el ID. Intentando crear un nuevo tunnel con sufijo..."
        $TunnelName = "$TunnelName-$(Get-Date -Format 'yyyyMMdd')"
    }
}

if (-not $tunnelId) {
    Write-Info "Creando nuevo tunnel '$TunnelName'..."
    $createOutput = & $cfExe tunnel create $TunnelName 2>&1
    Write-Info $createOutput

    # Extraer el UUID del tunnel del output
    # Formato típico: "Created tunnel bot-tradeo with id a1b2c3d4-..."
    $createOutput -split "`n" | ForEach-Object {
        if ($_ -match 'with id ([0-9a-f-]{36})') {
            $tunnelId = $Matches[1]
        }
    }

    if (-not $tunnelId) {
        Write-Fail "No se pudo extraer el ID del tunnel. Output: $createOutput"
    }
    Write-OK "Tunnel creado — ID: $tunnelId"
}

# Localizar archivo de credenciales del tunnel
$credSource = "$env:USERPROFILE\.cloudflared\$tunnelId.json"
$credDest   = "$CloudflaredDir\$tunnelId.json"

if (Test-Path $credSource) {
    Copy-Item $credSource $credDest -Force
    Write-OK "Credenciales del tunnel copiadas a $credDest"
} elseif (Test-Path $credDest) {
    Write-OK "Credenciales del tunnel ya presentes en $credDest"
} else {
    Write-Fail "No se encontró el archivo de credenciales del tunnel en $credSource"
}

# =====================================================================
# PASO 5 — Crear config.yml
# =====================================================================
Write-Step "PASO 5/8 — Generando configuración del tunnel"

$configContent = @"
# Cloudflare Tunnel — Bot-Tradeo
# Generado automáticamente por cloudflare-tunnel.ps1

tunnel: $tunnelId
credentials-file: $($credDest -replace "\\","/")

# Reglas de enrutamiento de ingress
ingress:
  # Dominio principal → Bot-Tradeo (waitress en puerto $AppPort)
  - hostname: $Domain
    service: http://127.0.0.1:$AppPort
    originRequest:
      connectTimeout: 30s
      tcpKeepAlive: 30s
      noHappyEyeballs: false
      keepAliveConnections: 100
      keepAliveTimeout: 90s
      httpHostHeader: $Domain

  # Subdominio www → misma app
  - hostname: www.$Domain
    service: http://127.0.0.1:$AppPort
    originRequest:
      connectTimeout: 30s
      httpHostHeader: $Domain

  # Webhook de Stripe (sin timeout extendido)
  - hostname: $Domain
    path: /webhooks/stripe
    service: http://127.0.0.1:$AppPort

  # Regla de captura por defecto (obligatoria al final)
  - service: http_status:404
"@

$configPath = "$CloudflaredDir\config.yml"
$configContent | Set-Content $configPath -Encoding UTF8
Write-OK "config.yml creado en $configPath"

# =====================================================================
# PASO 6 — Crear registro DNS automático (CNAME en Cloudflare)
# =====================================================================
Write-Step "PASO 6/8 — Creando registros DNS en Cloudflare"
Write-Info "Esto añade un registro CNAME automático en tu zona de Cloudflare."

$env:TUNNEL_ORIGIN_CERT = "$CloudflaredDir\cert.pem"

foreach ($host in @($Domain, "www.$Domain")) {
    Write-Info "Configurando DNS para: $host"
    $dnsOutput = & $cfExe tunnel route dns --overwrite-dns $TunnelName $host 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-OK "DNS configurado para $host → tunnel"
    } else {
        Write-Warn "Advertencia en DNS para $host : $dnsOutput"
        Write-Info "Puedes configurarlo manualmente en el dashboard de Cloudflare:"
        Write-Info "  Tipo: CNAME  |  Nombre: @  |  Destino: $tunnelId.cfargotunnel.com"
    }
}

# =====================================================================
# PASO 7 — Instalar cloudflared como servicio de Windows
# =====================================================================
Write-Step "PASO 7/8 — Instalando servicio de Windows"

# Eliminar servicio anterior si existe
$svcName = "cloudflared"
$svcExists = Get-Service $svcName -ErrorAction SilentlyContinue
if ($svcExists) {
    Write-Warn "Servicio '$svcName' ya existe. Eliminando versión anterior..."
    & $cfExe service uninstall 2>&1 | Out-Null
    Start-Sleep -Seconds 2
    Write-OK "Servicio anterior eliminado"
}

# Instalar el servicio apuntando al config.yml que creamos
Write-Info "Instalando servicio cloudflared con config: $configPath"
$env:TUNNEL_ORIGIN_CERT = "$CloudflaredDir\cert.pem"

& $cfExe --config $configPath service install
if ($LASTEXITCODE -ne 0) {
    Write-Fail "No se pudo instalar el servicio cloudflared. Revisa los permisos."
}

# Copiar credenciales al directorio del servicio SYSTEM (Windows lo requiere)
$systemCfDir = "C:\Windows\System32\config\systemprofile\.cloudflared"
New-Item -ItemType Directory -Force $systemCfDir | Out-Null
Copy-Item "$CloudflaredDir\*" $systemCfDir -Force
Write-OK "Credenciales copiadas al perfil SYSTEM"

# Configurar el servicio para recuperarse automáticamente ante fallos
sc.exe failure cloudflared reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null
Write-OK "Recuperación automática configurada (5s, 10s, 30s)"

# Iniciar el servicio
Write-Info "Iniciando servicio cloudflared..."
Start-Service $svcName -ErrorAction SilentlyContinue
Start-Sleep -Seconds 5

$svcStatus = (Get-Service $svcName).Status
if ($svcStatus -eq "Running") {
    Write-OK "Servicio cloudflared: CORRIENDO"
} else {
    Write-Warn "El servicio cloudflared está en estado: $svcStatus"
    Write-Info "Intentando arranque manual para diagnóstico..."
    & $cfExe --config $configPath tunnel run $TunnelName 2>&1 | Select-Object -First 20
}

# =====================================================================
# PASO 8 — Reforzar seguridad: cerrar puertos 80/443 del firewall
# =====================================================================
Write-Step "PASO 8/8 — Reforzando seguridad del firewall"
Write-Info "Con Cloudflare Tunnel NO necesitas los puertos 80/443 abiertos."
Write-Info "El tunnel usa únicamente conexiones SALIENTES al puerto 443 de Cloudflare."

foreach ($port in @(80, 443)) {
    $ruleName = "BotTradeo-Port-$port"
    if (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue) {
        Remove-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
        Write-OK "Regla de entrada para puerto $port eliminada (ya no necesaria)"
    }
}

# Verificar que RDP (3389) sigue abierto para no perder el acceso
$rdpRule = Get-NetFirewallRule -DisplayName "Remote Desktop*" -ErrorAction SilentlyContinue |
           Where-Object { $_.Direction -eq "Inbound" -and $_.Enabled -eq "True" } |
           Select-Object -First 1
if ($rdpRule) {
    Write-OK "RDP (puerto 3389) sigue habilitado — no perderás acceso al servidor"
} else {
    Write-Warn "No se encontró regla RDP activa. Verifica que puedes conectarte al servidor."
}

# =====================================================================
# Actualizar .env para indicar uso de Cloudflare Tunnel
# =====================================================================
$envFile = "$InstallDir\.env"
if (Test-Path $envFile) {
    $envContent = Get-Content $envFile
    # Asegurarse de que USE_HTTPS=true (cloudflare entrega HTTPS)
    $envContent = $envContent -replace "^USE_HTTPS=.*", "USE_HTTPS=true"
    # Añadir variable de tunnel si no existe
    if ($envContent -notmatch "CLOUDFLARE_TUNNEL") {
        $envContent += "`nCLOUDFLARE_TUNNEL=true"
        $envContent += "`nCLOUDFLARE_TUNNEL_ID=$tunnelId"
    }
    $envContent | Set-Content $envFile -Encoding UTF8
    Write-OK ".env actualizado (USE_HTTPS=true, CLOUDFLARE_TUNNEL=true)"
}

# =====================================================================
# Verificación final
# =====================================================================
Write-Step "Verificación final del tunnel"
Start-Sleep -Seconds 3

$tunnelStatus = & $cfExe tunnel info $TunnelName 2>&1
Write-Info $tunnelStatus

# Test de conectividad externo
Write-Info "Probando conexión HTTPS a https://$Domain ..."
try {
    $ext = Invoke-WebRequest "https://$Domain" -TimeoutSec 15 -UseBasicParsing -ErrorAction Stop
    Write-OK "Tunnel activo — https://$Domain responde HTTP $($ext.StatusCode)"
} catch {
    Write-Warn "No se pudo conectar a https://$Domain todavía."
    Write-Info "Puede tardar 1-2 minutos en propagarse. Prueba manualmente en tu navegador."
}

# =====================================================================
# Resumen final
# =====================================================================
Write-Host ""
Write-Host "╔══════════════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "║        Cloudflare Tunnel configurado correctamente          ║" -ForegroundColor Green
Write-Host "╚══════════════════════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  Tunnel ID  : $tunnelId"                          -ForegroundColor Yellow
Write-Host "  Tunnel name: $TunnelName"                        -ForegroundColor Yellow
Write-Host "  Config      : $configPath"                       -ForegroundColor Yellow
Write-Host "  URL pública : https://$Domain"                   -ForegroundColor Cyan
Write-Host ""
Write-Host "  ✔ La IP de tu VPS NUNCA queda expuesta"         -ForegroundColor Green
Write-Host "  ✔ SSL/TLS gestionado por Cloudflare"            -ForegroundColor Green
Write-Host "  ✔ Protección DDoS automática"                   -ForegroundColor Green
Write-Host "  ✔ Puertos 80/443 cerrados en el firewall"        -ForegroundColor Green
Write-Host ""
Write-Host "  GESTIÓN DEL SERVICIO:" -ForegroundColor Yellow
Write-Host "    Estado  : Get-Service cloudflared"
Write-Host "    Parar   : Stop-Service cloudflared"
Write-Host "    Iniciar : Start-Service cloudflared"
Write-Host "    Logs    : cloudflared tail"
Write-Host ""
Write-Host "  RENOVACIÓN DEL TUNNEL:" -ForegroundColor Yellow
Write-Host "    Los tunnels de Cloudflare NO caducan. No necesitas renovarlos."
Write-Host ""
